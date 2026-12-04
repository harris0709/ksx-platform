"""시험용 모의 LLM(OpenAI 호환 /v1/chat/completions, 스트리밍) — GPU 없이 대화 서버의 배관을 시험한다(CI).

규칙 기반: 질문의 낱말로 도구를 고르고, 도구 결과의 수치를 근거 번호와 함께 그대로 옮긴다.
LLM 품질을 재는 것이 아니다 — 도구 호출·결과 전달·근거 번호·답변 검사·재생성·범위 거부가 끝까지 이어지는지만 본다.
  "지어내"가 들어간 질문: 도구 결과에 없는 수치를 쓴다(검사 → 다시 생성 → 확정 못 함 경로 시험)
"""
from __future__ import annotations

import json
import re
import threading
import time

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

LOT = re.compile(r"\b([EH]\d{6}[A-Z]\d)\b")


def decide(messages: list[dict]) -> dict:
    """→ {"tool": (이름, 인자)} 또는 {"text": 답변}."""
    system = messages[0]["content"]
    plants = re.search(r"공장 ([A-Z0-9,]+)", system).group(1).split(",")
    users = [m for m in messages if m["role"] == "user"]
    q = users[-1]["content"]
    tools_done = [m for m in messages if m["role"] == "tool"]
    if q.startswith("[검사 결과]"):
        first_q = users[0]["content"]
        if "지어내" in first_q:
            return {"text": "다시 보니 불량금액은 999,999,999원입니다[R1]."}
        return {"text": "확인된 데이터가 없습니다."}
    if not tools_done:
        other = [p for p in ("P1", "P2") if p in q and p not in plants]
        if other:
            return {"text": f"요청하신 {other[0]} 데이터는 권한 범위({','.join(plants)}) 밖이라 조회할 수 없습니다."}
        m = LOT.search(q)
        if "PPM" in q:
            return {"tool": ("ksx_kpi__get_kpi", {"kpi": "QM05", "period": "2026-10"})}
        if m and ("보정" in q or "이력" in q):
            return {"tool": ("ksx_ledger__get_cleansing_history", {"lotID": m.group(1)})}
        if m and ("하우징" in q or "계보" in q):
            return {"tool": ("ksx_ontology__get_lot_genealogy", {"lotID": m.group(1), "direction": "up"})}
        if "조치" in q:
            return {"tool": ("ksx_docs__search_docs", {"query": q, "k": 3})}
        if "지어내" in q:
            return {"tool": ("ksx_kpi__get_kpi", {"kpi": "PR04", "period": "2026-10"})}
        if "없는도구" in q:
            return {"tool": ("ksx_nothing__nope", {})}
        return {"text": "확인된 데이터가 없습니다."}
    last = tools_done[-1]["content"]
    n = re.match(r"\[R(\d+)\]", last).group(1)
    if "지어내" in users[0]["content"]:
        return {"text": f"10월 불량금액은 123,456,789원입니다[R{n}]."}
    js = json.loads(last.split("결과: ", 1)[1])
    if js.get("error"):
        return {"text": f"도구 오류로 확인된 데이터가 없습니다({js['error']['code']})."}
    rows = js.get("rows") or []
    if not rows:
        return {"text": f"확인된 데이터가 없습니다[R{n}]."}      # 성공한 0행 — 그 근거 번호(2-2)
    parts = []
    for r in rows[:3]:
        label = next((str(v) for k, v in r.items() if isinstance(v, str) and k not in ("text", "note", "decision")), "")
        val = next((v for k, v in r.items() if isinstance(v, (int, float)) and not isinstance(v, bool)), None)
        parts.append(f"{label} {val:,.2f}[R{n}]" if isinstance(val, float) else f"{label}[R{n}]")
    return {"text": f"조회 결과 {len(rows)}건입니다[R{n}]. " + ", ".join(parts) + "."}


def chunks(d: dict, model: str):
    base = {"id": "mock", "object": "chat.completion.chunk", "created": int(time.time()), "model": model}
    if "tool" in d:
        name, args = d["tool"]
        yield {**base, "choices": [{"index": 0, "delta": {"role": "assistant", "tool_calls": [
            {"index": 0, "id": "call_mock", "type": "function", "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]},
            "finish_reason": None}]}
        yield {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}
    else:
        for i in range(0, len(d["text"]), 12):
            yield {**base, "choices": [{"index": 0, "delta": {"content": d["text"][i:i + 12]}, "finish_reason": None}]}
        yield {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
    yield {**base, "choices": [], "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}}


async def completions(req: Request):
    b = await req.json()
    d = decide(b["messages"])
    if not b.get("tools") and "tool" in d:
        d = {"text": "확인된 데이터가 없습니다."}
    if b.get("stream"):
        async def gen():
            for c in chunks(d, b.get("model", "mock")):
                yield f"data: {json.dumps(c, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream")
    msg = {"role": "assistant", "content": d.get("text")}
    if "tool" in d:
        msg["tool_calls"] = [{"id": "call_mock", "type": "function", "function": {"name": d["tool"][0], "arguments": json.dumps(d["tool"][1])}}]
    return JSONResponse({"choices": [{"index": 0, "message": msg, "finish_reason": "stop"}], "usage": {}})


app = Starlette(routes=[Route("/v1/chat/completions", completions, methods=["POST"]),
                        Route("/v1/models", lambda r: JSONResponse({"data": [{"id": "mock"}]}))])


def start(port: int = 8799) -> str:
    cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    srv = uvicorn.Server(cfg)
    threading.Thread(target=srv.run, daemon=True).start()
    for _ in range(50):
        if srv.started:
            break
        time.sleep(0.1)
    return f"http://127.0.0.1:{port}/v1"


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8799)
