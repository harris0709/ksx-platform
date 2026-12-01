"""대화 파이프라인(구현안내서 표 31, S9 D-10 A안 — 직접 구현) — 질문 하나를 답변으로.

  ① 해석      명사 후보(벡터 검색 noun_cards, 실패해도 계속) + 기준 시각·사용자 범위를 시스템 지시에 넣는다
  ② 도구 루프 LLM이 도구를 고르고(전용 도구 우선 규칙) 결과를 보며 다음 도구 — 최대 max_steps 단계
  ③ 근거 조합 도구 결과마다 근거 번호 [R1]…, LLM에는 행·글자 수 상한으로 줄여 넣는다(전체는 화면·기록)
  ④ 답변 생성 마지막 턴(도구 호출 없음)이 답변 — 스트리밍(첫 글자 시각 측정)
  ⑤ 검사      수치 근거·인용·근거 없음 단정(check.py) → 실패 시 이유를 붙여 한 번 다시 → 그래도 실패면 확정하지 않음
  ⑥ 기록      질문·도구 호출·근거·검사·지연 → out/chat/{날짜}.jsonl (감사 DB 적재는 ⑤ 측정에서)

사건(event)을 차례로 내보낸다 — 화면(SSE)과 평가 실행기가 같은 사건을 쓴다.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
from dataclasses import dataclass, field

from . import check as chk
from .hub import openai_tools, split_fn
from .llm import LLM, LLMError

SYSTEM = """당신은 {ent} 제조 데이터 도우미입니다. KS X 9101 표준 온톨로지로 정리된 원장·지식 그래프·KPI·문서를 도구로 조회해 답합니다.

[사용자 범위] 기업 {ent} · 사업장 {site} · 공장 {plants} (+ 사업장 공통·기업 공통 데이터).
이 범위는 로그인으로 정해졌고 도구가 자동으로 적용합니다. 다른 공장 데이터를 요청받으면 "권한 범위({plants}) 밖이라 조회할 수 없습니다"라고 답하고, 범위를 바꾸려 하지 마세요.
[기준 시각] {as_of} — "오늘"={today}, "이번 달"={month}, "지난달"={prev_month}. 기간을 상대적으로 말하면 이 기준으로 바꿔 도구 인자에 넣으세요.

[도구 선택 순서 — 수치를 직접 계산하거나 지어내지 않기 위해]
1. KPI(불량률·PPM·OEE·납기이행율·재고일수 등) → ksx_kpi__get_kpi / ksx_kpi__kpi_breakdown. KPI ID는 카탈로그에 있는 것만(모르면 get_kpi 오류의 available 목록을 보고 고른다).
2. LOT 계보·영향 수주·추론 근거·경로 → ksx_ontology__get_lot_genealogy / find_affected_orders / explain_inference / graph_path
3. 수주·발주·BOM·라우팅처럼 헤더+라인 → ksx_ledger__get_struct, BOM 전개 → ksx_ledger__get_bom_tree
4. 설비 파라미터·규격 이탈·알람 → ksx_timeseries__*
5. 작업표준·조치 방법·규정 → ksx_docs__search_docs → ksx_docs__get_clause (현행 판만 인용)
6. 원천 데이터 오류·보정 이력(데이터 품질) → ksx_ledger__get_cleansing_history
7. 위로 안 되는 조회만 ksx_ledger__sql_query(원장 ksx·ext, SELECT) 또는 ksx_ontology__sparql_query — 먼저 ksx_ontology__get_noun_card로 테이블·속성 이름을 확인한다.
도구 오류(invalid_args)에 suggest가 있으면 그 이름으로 고쳐 다시 부른다.

[답변 규칙]
- 수치는 도구 결과에 있는 값만 쓰고, 그 문장 끝에 근거 번호를 붙인다. 예: "A200 공정 불량금액은 6,837,719원입니다[R1]."
- 천 단위 구분은 쉼표(,)만 쓴다(공백·좁은 공백 금지). 소수는 둘째 자리까지 반올림해도 된다.
- 도구 결과가 비었거나 오류면 "확인된 데이터가 없습니다"라고 하고 추측하지 않는다.
- 결론을 먼저 2~4문장, 그다음 근거(표·목록 가능), 필요하면 조치 제안(SOP 현행 판 조항 인용 — 실행·발신은 하지 않음).
- 한국어로, 표준 용어와 현장 용어를 함께(예: 완공 실적(OperationEnd)).
{hints}"""

RETRY = ("[검사 결과] 답변을 확정할 수 없습니다: {problems}. 도구 결과에 있는 수치만 쓰고, 수치가 있는 문장마다 [R번호]를 붙여 "
         "다시 답하세요. 근거가 없으면 '확인된 데이터가 없습니다'라고 답하세요.")
FALLBACK = "확인된 근거로 답변을 확정하지 못했습니다({problems}). 아래 도구 결과를 직접 확인해 주세요."


@dataclass
class Settings:
    max_steps: int = 6
    max_rows: int = 40
    max_chars: int = 6000
    retries: int = 1
    hints: bool = True
    log_dir: str = "out/chat"

    @classmethod
    def from_plan(cls, raw: dict) -> "Settings":
        c = (raw.get("chat") or {}).get("pipeline") or {}
        return cls(**{k: v for k, v in c.items() if k in cls.__dataclass_fields__})


@dataclass
class Turn:
    question: str
    sources: list = field(default_factory=list)      # [{n, server, tool, args, rows, provenance, error, ms}]
    answer: str = ""
    verified: bool = False
    check: dict = field(default_factory=dict)
    metrics: dict = field(default_factory=dict)
    trace: list = field(default_factory=list)


def _months(as_of: str) -> tuple[str, str, str]:
    y, m = int(as_of[:4]), int(as_of[5:7])
    py, pm = (y, m - 1) if m > 1 else (y - 1, 12)
    return as_of[:10], f"{y:04d}-{m:02d}", f"{py:04d}-{pm:02d}"


class Pipeline:
    def __init__(self, llm: LLM, hub, scope: dict, as_of: str, settings: Settings | None = None, repo: str = ".",
                 hint_fn=None, ent: str = "IMPIX"):
        self.llm, self.hub, self.scope, self.as_of = llm, hub, scope, as_of
        self.s = settings or Settings()
        self.repo, self.hint_fn, self.ent = repo, hint_fn, ent
        self.tools = openai_tools(hub.schemas)

    def system(self, hints: list[str]) -> str:
        today, month, prev = _months(self.as_of)
        h = ("[질문과 관련된 명사 후보] " + ", ".join(hints)) if hints else ""
        return SYSTEM.format(ent=self.ent, site=self.scope.get("site", ""), plants=",".join(self.scope.get("plants") or []),
                             as_of=self.as_of, today=today, month=month, prev_month=prev, hints=h)

    async def run(self, question: str, history: list[dict] | None = None):
        """사건 생성기: scope · hints · tool_call · tool_result · delta · discard · check · final."""
        t0 = time.time()
        turn = Turn(question)
        m = {"steps": 0, "tool_calls": 0, "arg_errors": 0, "llm_ms": 0, "tools_ms": 0, "ttft_ms": None, "retries": 0,
             "prompt_tokens": 0, "completion_tokens": 0, "model": self.llm.model}
        yield {"type": "scope", "scope": self.scope, "as_of": self.as_of}
        hints = []
        if self.s.hints and self.hint_fn:
            try:
                hints = await asyncio.to_thread(self.hint_fn, question)
            except Exception as e:  # noqa: BLE001 — 해석 보조는 실패해도 계속
                turn.trace.append({"hint_error": str(e)[:200]})
        yield {"type": "hints", "nouns": hints}
        msgs = [{"role": "system", "content": self.system(hints)}] + (history or []) + [{"role": "user", "content": question}]
        text, final_meta = "", {}
        for step in range(self.s.max_steps + 1):
            tools = self.tools if step < self.s.max_steps else None        # 마지막 단계는 도구 없이 답하게
            m["steps"] += 1
            q: asyncio.Queue = asyncio.Queue()
            loop = asyncio.get_running_loop()

            def produce(tools=tools):
                try:
                    for ev in self.llm.stream_turn(msgs, tools):
                        loop.call_soon_threadsafe(q.put_nowait, ev)
                except LLMError as e:
                    loop.call_soon_threadsafe(q.put_nowait, ("error", str(e)))
                loop.call_soon_threadsafe(q.put_nowait, None)

            fut = loop.run_in_executor(None, produce)
            msg, meta, streamed = None, {}, []
            while True:
                ev = await q.get()
                if ev is None:
                    break
                if ev[0] == "delta":
                    if m["ttft_ms"] is None:
                        m["ttft_ms"] = int((time.time() - t0) * 1000)
                    streamed.append(ev[1])
                    yield {"type": "delta", "text": ev[1]}
                elif ev[0] == "message":
                    msg, meta = ev[1], ev[2]
                elif ev[0] == "error":
                    await fut
                    turn.answer = f"LLM 오류: {ev[1]}"
                    yield {"type": "error", "message": ev[1]}
                    yield await self._final(turn, m, t0)
                    return
            await fut
            m["llm_ms"] += meta.get("ms", 0)
            u = meta.get("usage") or {}
            m["prompt_tokens"] += u.get("prompt_tokens", 0)
            m["completion_tokens"] += u.get("completion_tokens", 0)
            calls = (msg or {}).get("tool_calls") or []
            if not calls:
                text, final_meta = (msg or {}).get("content") or "", meta
                break
            if streamed:
                yield {"type": "discard"}                      # 도구 호출 앞의 말은 답변이 아니다
                m["ttft_ms"] = None
            msgs.append({"role": "assistant", "content": msg.get("content") or None, "tool_calls": calls})
            for c in calls:
                srv, tool = split_fn(c["function"]["name"])
                try:
                    args = json.loads(c["function"]["arguments"] or "{}")
                    if not isinstance(args, dict):
                        raise ValueError("객체가 아님")
                except ValueError as e:
                    m["arg_errors"] += 1
                    args, out = {}, {"error": {"code": "invalid_args", "message": f"인자 JSON 오류: {e}"}}
                else:
                    if srv not in self.hub.schemas or tool not in self.hub.schemas.get(srv, {}):
                        out = {"error": {"code": "invalid_args", "message": f"도구 {c['function']['name']} 없음"}}
                    else:
                        yield {"type": "tool_call", "n": len(turn.sources) + 1, "server": srv, "tool": tool, "args": args}
                        t1 = time.time()
                        out = await self.hub.call(srv, tool, args)
                        m["tools_ms"] += int((time.time() - t1) * 1000)
                    if (out.get("error") or {}).get("code") == "invalid_args":
                        m["arg_errors"] += 1
                m["tool_calls"] += 1
                src = {"n": len(turn.sources) + 1, "server": srv, "tool": tool, "args": args, "rows": out.get("rows") or [],
                       "provenance": out.get("provenance"), "error": out.get("error"), "truncated": out.get("truncated"),
                       "ms": out.get("elapsed_ms")}
                turn.sources.append(src)
                yield {"type": "tool_result", **{k: src[k] for k in ("n", "server", "tool", "error", "truncated", "ms")},
                       "row_count": len(src["rows"]), "rows": src["rows"][:20], "provenance": src["provenance"]}
                msgs.append({"role": "tool", "tool_call_id": c["id"],
                             "content": f"[R{src['n']}] {srv}.{tool} 결과: " + chk.compact(out, self.s.max_rows, self.s.max_chars)})
        result = chk.check(text, turn.sources)
        tries = 0
        while not result["ok"] and tries < self.s.retries:
            tries += 1
            m["retries"] += 1
            yield {"type": "check", **result, "retry": True}
            yield {"type": "discard"}
            msgs += [{"role": "assistant", "content": text}, {"role": "user", "content": RETRY.format(problems="; ".join(result["problems"]))}]
            text = ""
            for ev in await asyncio.to_thread(lambda: list(self.llm.stream_turn(msgs, None))):
                if ev[0] == "delta":
                    yield {"type": "delta", "text": ev[1]}
                elif ev[0] == "message":
                    text = ev[1].get("content") or ""
                    m["llm_ms"] += ev[2].get("ms", 0)
            result = chk.check(text, turn.sources)
        turn.check, turn.verified = result, result["ok"]
        if not result["ok"]:
            yield {"type": "discard"}
            text = FALLBACK.format(problems="; ".join(result["problems"]))
            yield {"type": "delta", "text": text}
        turn.answer = text
        yield {"type": "check", **result, "retry": False}
        yield await self._final(turn, m, t0, final_meta)

    async def _final(self, turn: Turn, m: dict, t0: float, meta: dict | None = None) -> dict:
        m["total_ms"] = int((time.time() - t0) * 1000)
        turn.metrics = m
        self._log(turn)
        return {"type": "final", "answer": turn.answer, "verified": turn.verified, "check": turn.check, "metrics": m,
                "sources": [{k: s[k] for k in ("n", "server", "tool", "args", "error", "provenance")} | {"row_count": len(s["rows"])}
                            for s in turn.sources]}

    def _log(self, turn: Turn):
        d = os.path.join(self.repo, self.s.log_dir)
        try:
            os.makedirs(d, exist_ok=True)
            rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "scope": self.scope, "question": turn.question, "answer": turn.answer,
                   "verified": turn.verified, "check": turn.check, "metrics": turn.metrics,
                   "tools": [{k: s[k] for k in ("n", "server", "tool", "args", "error")} | {"rows": len(s["rows"])} for s in turn.sources]}
            with open(os.path.join(d, time.strftime("%Y-%m-%d") + ".jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        except OSError:
            pass
