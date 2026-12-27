"""같은 질문 답 저장(결정 #148, S9 ⑧) — 대화 서버(/chat)의 반복 질문을 1초 안팎으로.

열쇠 = 질문(공백 정리) + 권한 범위(기업·사업장·공장) + 데이터 기준(마지막 성공 적재·물질화·추론·동기화) + 지시문 판(설정·모델·도구 목록).
- 대화의 첫 질문만(이어지는 질문은 앞 대화에 따라 뜻이 달라진다), 검사를 통과하고 오류가 없는 답만 저장한다.
- 범위가 열쇠에 들어 있어 다른 공장 사용자의 답이 섞이지 않는다(도구는 사용자 이름이 아니라 범위로만 거른다).
- 데이터 기준을 읽지 못하면 저장·재사용하지 않는다(닫힌 쪽). 적재 등으로 기준이 바뀌면 이전 답은 다시 쓰이지 않는다.
- 평가 실행기(evalrun)는 이 저장을 쓰지 않는다 — 응답 목표(D-6)는 처음 묻는 질문으로 잰다.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import OrderedDict
from dataclasses import asdict

DV_SQL = "select to_char(changed_at, 'YYYY-MM-DD HH24:MI:SS') as changed_at, runs from audit.data_version"
DV_TTL = 30.0                       # 데이터 기준은 30초마다 다시 읽는다(적재는 드물다)
KEEP = ("tool_call", "tool_result", "check")


def norm(q: str) -> str:
    return " ".join((q or "").split())


class AnswerCache:
    def __init__(self, max_items: int = 500):
        self.max_items = max_items
        self.items: OrderedDict[str, dict] = OrderedDict()
        self.lock = threading.Lock()
        self.stats = {"hits": 0, "misses": 0, "stores": 0, "bypass": 0}
        self._dv: tuple[float, str | None] = (0.0, None)

    @staticmethod
    def key(question: str, scope: dict, data_version: str, prompt_version: str) -> str:
        sc = {"enterprise": scope.get("enterprise"), "site": scope.get("site"), "plants": sorted(scope.get("plants") or [])}
        raw = json.dumps([norm(question), sc, data_version, prompt_version], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()

    def get(self, key: str) -> dict | None:
        with self.lock:
            e = self.items.get(key)
            if e is None:
                self.stats["misses"] += 1
                return None
            self.items.move_to_end(key)
            self.stats["hits"] += 1
            return e

    def put(self, key: str, entry: dict) -> None:
        with self.lock:
            self.items[key] = entry
            self.items.move_to_end(key)
            while len(self.items) > self.max_items:
                self.items.popitem(last=False)
            self.stats["stores"] += 1

    def summary(self) -> dict:
        with self.lock:
            n = self.stats["hits"] + self.stats["misses"]
            return {**self.stats, "size": len(self.items), "hit_rate": round(self.stats["hits"] / n, 3) if n else None,
                    "data_version": self._dv[1]}

    def data_version(self, read) -> str | None:
        """read() → 데이터 기준 문자열(또는 None). 30초 동안 다시 쓰고, 실패하면 None(저장·재사용 안 함)."""
        now = time.time()
        if now - self._dv[0] < DV_TTL and self._dv[1]:
            return self._dv[1]
        try:
            v = read()
        except Exception:  # noqa: BLE001 — 기준을 모르면 저장하지 않는다
            v = None
        self._dv = (now, v)
        return v


def read_data_version(cc, claims: dict) -> str | None:
    """조회 계정(사용자 범위)으로 audit.data_version 뷰를 읽는다 — 뷰가 없으면(ksxload ddl 전) None."""
    from ksxmcp import core
    ctx = core.load(cc.plan, cc.repo, claims)
    rows = core.ledger_rows(ctx, DV_SQL)
    if not rows or not rows[0].get("changed_at"):
        return None
    return f"{rows[0]['changed_at']}#{rows[0].get('runs')}"


def prompt_version(cc, schemas: dict) -> str:
    """지시문 판 — 설정(답 모양·묶음 도구 …)·모델·기준 시각·지시문 틀·도구 목록이 바뀌면 바뀐다."""
    from . import pipeline as P
    try:
        st = asdict(cc.settings)
    except TypeError:
        st = dict(vars(cc.settings))
    st.pop("answer_cache", None)
    raw = json.dumps([st, getattr(cc.llm, "model", ""), getattr(cc, "as_of", ""), P.SYSTEM, P.CONCISE_STYLE, P.BATCH_LINE,
                      P.ORDER_LINE, P.COMPOSITE_LINE, schemas], ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def keep_event(ev: dict) -> bool:
    return ev.get("type") in KEEP and not (ev.get("type") == "check" and ev.get("retry"))


def replay(entry: dict, scope_ev: dict, t0: float):
    """저장된 답을 같은 사건 흐름으로 — 화면은 처음 답과 같게 그리고, final에 cached를 붙인다."""
    yield scope_ev
    for ev in entry["events"]:
        yield ev
    yield {"type": "delta", "text": entry["answer"]}
    ms = int((time.time() - t0) * 1000)
    fin = dict(entry["final"])
    fin["metrics"] = {"cached": True, "total_ms": ms, "first_visible_ms": ms, "hub_ms": 0,
                      "original_total_ms": (entry["final"].get("metrics") or {}).get("total_ms")}
    fin["cached"] = {"at": entry["at"], "data_version": entry["data_version"].split("#", 1)[0]}
    yield fin
