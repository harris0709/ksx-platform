"""AI 에이전트 대화 기록(P2, 결정 #136) — 사용자마다 자기 대화만. SQLite 파일 하나(단일 서버, 볼륨 platform-data).

  conversation  id · owner(기업/사용자) · 제목 · 그때의 범위(공장) · 만든·고친 시각
  setting       관리 설정(키·값·바꾼 사람·시각) — 음성 입력 엔진 등
  stt_log       음성 입력 기록 — 엔진·경로·길이·처리 ms·성공만(음성·글·사용자는 남기지 않음, 설계안 12.5)
  turn          대화 id · 순번 · 질문 · 답 · 근거(도구 호출 요약, 결과 행은 근거마다 20행까지) · 점검 · 응답 ms · 상태

소유자 확인은 토큰에서(화면이 보낸 값이 아님). 다른 사용자의 대화는 있는지도 알려 주지 않는다(없음과 같이 404).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

SCHEMA = """
create table if not exists conversation (
  id text primary key, owner text not null, title text not null, scope text not null default '[]',
  created_at real not null, updated_at real not null
);
create index if not exists conversation_owner on conversation(owner, updated_at desc);
create table if not exists turn (
  conv_id text not null references conversation(id) on delete cascade, seq integer not null,
  question text not null, answer text not null, sources text not null default '[]', check_json text,
  ms integer, status text not null, created_at real not null,
  primary key (conv_id, seq)
);
create table if not exists setting (
  key text primary key, value text not null, updated_by text, updated_at real not null
);
create table if not exists stt_log (
  at real not null, engine text not null, via text, audio_s real, ms integer, ok integer not null
);
"""
MAX_ROWS = 20          # 근거마다 저장하는 결과 행(화면 펼치기용) — 전체는 다시 물으면 된다
MAX_TURNS = 200        # 대화 하나의 질문 수
MAX_CONVS = 500        # 사용자 하나의 대화 수(넘으면 오래된 것부터 지움)


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("pragma foreign_keys = on")
        self._db.execute("pragma journal_mode = wal") if self.path != ":memory:" else None
        self._db.executescript(SCHEMA)

    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock, self._db:
            return self._db.execute(sql, args).fetchall()

    def list(self, owner: str, limit: int = 100) -> list[dict]:
        rows = self._q("select c.id, c.title, c.scope, c.created_at, c.updated_at, (select count(*) from turn t where t.conv_id = c.id) as n "
                       "from conversation c where owner = ? order by updated_at desc limit ?", (owner, limit))
        return [{**dict(r), "scope": json.loads(r["scope"])} for r in rows]

    def create(self, owner: str, title: str, scope: list[str]) -> dict:
        now = time.time()
        cid = uuid.uuid4().hex
        self._q("insert into conversation(id, owner, title, scope, created_at, updated_at) values (?, ?, ?, ?, ?, ?)",
                (cid, owner, title.strip()[:120] or "새 대화", json.dumps(scope), now, now))
        old = self._q("select id from conversation where owner = ? order by updated_at desc limit -1 offset ?", (owner, MAX_CONVS))
        for r in old:
            self._q("delete from conversation where id = ?", (r["id"],))
        return {"id": cid, "title": title.strip()[:120] or "새 대화", "scope": scope, "created_at": now, "updated_at": now, "n": 0}

    def _own(self, owner: str, cid: str) -> sqlite3.Row | None:
        r = self._q("select * from conversation where id = ? and owner = ?", (cid, owner))
        return r[0] if r else None

    def get(self, owner: str, cid: str) -> dict | None:
        c = self._own(owner, cid)
        if not c:
            return None
        turns = self._q("select * from turn where conv_id = ? order by seq", (cid,))
        return {"id": c["id"], "title": c["title"], "scope": json.loads(c["scope"]), "created_at": c["created_at"], "updated_at": c["updated_at"],
                "turns": [{"seq": t["seq"], "question": t["question"], "answer": t["answer"], "sources": json.loads(t["sources"]),
                           "check": json.loads(t["check_json"]) if t["check_json"] else None, "ms": t["ms"], "status": t["status"],
                           "created_at": t["created_at"]} for t in turns]}

    def add_turn(self, owner: str, cid: str, turn: dict) -> dict | None:
        if not self._own(owner, cid):
            return None
        n = self._q("select coalesce(max(seq), 0) as m, count(*) as c from turn where conv_id = ?", (cid,))[0]
        if n["c"] >= MAX_TURNS:
            raise ValueError(f"대화 하나에 질문은 {MAX_TURNS}개까지 — 새 대화를 시작하세요")
        sources = []
        for s in (turn.get("sources") or [])[:30]:
            if isinstance(s, dict):
                sources.append({k: s.get(k) for k in ("n", "server", "tool", "args", "ms", "error", "row_count")} | {"rows": (s.get("rows") or [])[:MAX_ROWS]})
        status = turn.get("status") if turn.get("status") in ("ok", "warn", "error") else "ok"
        now = time.time()
        seq = n["m"] + 1
        self._q("insert into turn(conv_id, seq, question, answer, sources, check_json, ms, status, created_at) values (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (cid, seq, str(turn.get("question") or "")[:2000], str(turn.get("answer") or "")[:20000], json.dumps(sources, ensure_ascii=False, default=str),
                 json.dumps(turn.get("check"), ensure_ascii=False, default=str) if turn.get("check") is not None else None,
                 int(turn["ms"]) if isinstance(turn.get("ms"), (int, float)) else None, status, now))
        self._q("update conversation set updated_at = ? where id = ?", (now, cid))
        return {"seq": seq}

    def rename(self, owner: str, cid: str, title: str) -> bool:
        if not self._own(owner, cid):
            return False
        self._q("update conversation set title = ? where id = ?", (title.strip()[:120] or "새 대화", cid))
        return True

    def delete(self, owner: str, cid: str) -> bool:
        if not self._own(owner, cid):
            return False
        self._q("delete from conversation where id = ?", (cid,))
        return True

    # ---- 관리 설정·음성 입력 기록(설계안 12절)
    def setting(self, key: str) -> dict | None:
        r = self._q("select key, value, updated_by, updated_at from setting where key = ?", (key,))
        return dict(r[0]) if r else None

    def set_setting(self, key: str, value: str, by: str) -> dict:
        now = time.time()
        self._q("insert into setting(key, value, updated_by, updated_at) values (?, ?, ?, ?) "
                "on conflict(key) do update set value = excluded.value, updated_by = excluded.updated_by, updated_at = excluded.updated_at",
                (key, value, by, now))
        return {"key": key, "value": value, "updated_by": by, "updated_at": now}

    def stt_log(self, engine: str, via: str | None, audio_s: float | None, ms: int | None, ok: bool) -> None:
        self._q("insert into stt_log(at, engine, via, audio_s, ms, ok) values (?, ?, ?, ?, ?, ?)", (time.time(), engine, via, audio_s, ms, int(ok)))
        self._q("delete from stt_log where rowid in (select rowid from stt_log order by at desc limit -1 offset 5000)")

    def stt_stats(self, n: int = 200) -> dict:
        rows = self._q("select engine, via, audio_s, ms, ok from stt_log order by at desc limit ?", (n,))
        ms = sorted(r["ms"] for r in rows if r["ok"] and r["ms"] is not None)

        def pct(p: float):
            return ms[min(len(ms) - 1, int(round((len(ms) - 1) * p)))] if ms else None
        return {"n": len(rows), "fail": sum(1 for r in rows if not r["ok"]), "fallback": sum(1 for r in rows if r["via"] == "fallback"),
                "p50": pct(0.5), "p95": pct(0.95)}
