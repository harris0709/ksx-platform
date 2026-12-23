"""모의 LLM — OpenAI 호환 /v1/chat/completions(스트리밍·일반). 실제 모델 API를 쓰지 않고 대화 배관·화면을 시험한다(결정 #122).

  python -m ksxchat mockllm [--port 8000]       → KSX_LLM_URL=http://localhost:8000/v1

규칙(정해진 대본):
  · 사용자 질문 턴 + 도구 목록이 있으면 → 도구 하나를 부른다
      SOP·조항·문서·절차 → docs.search_docs(query=질문) · 그 밖 → ontology.find_inferred_events(limit=5)
  · 도구 결과가 이미 있는 턴(대화 서버가 도구 결과 뒤에 '이제 답하라'는 사용자 메시지를 붙여도) → 숫자 없이 근거 번호만 붙인 짧은 답
답에 숫자를 만들지 않는다 — 대화 서버의 점검(숫자 근거)이 모의 답 때문에 다시 묻지 않게.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DOC_WORDS = ("SOP", "조항", "문서", "절차", "표준")


def _pick(tools: list[dict], question: str) -> tuple[str, dict] | None:
    names = {t.get("function", {}).get("name", "") for t in tools or []}
    want = [("ksx_docs__search_docs", {"query": question[:200], "k": 3})] if any(w in question for w in DOC_WORDS) else []
    want.append(("ksx_ontology__find_inferred_events", {"limit": 5}))
    for name, args in want:
        if name in names:
            return name, args
    return None


def reply(body: dict) -> dict:
    """요청 → assistant 메시지(content 또는 tool_calls)."""
    msgs = body.get("messages") or []
    n = sum(1 for m in msgs if m.get("role") == "tool")
    if n:
        refs = "".join(f"[R{i}]" for i in range(1, n + 1))
        cut = any('"truncated": true' in str(m.get("content")) for m in msgs if m.get("role") == "tool")
        part = " 조회 결과의 일부만 확인했습니다(행이 더 있음)." if cut else ""    # 잘린 결과를 인용하면 일부임을 밝힌다(점검 규칙)
        return {"role": "assistant", "content": f"도구 결과를 확인했습니다 {refs}.{part} 자세한 값은 오른쪽 근거에서 펼쳐 볼 수 있습니다. "
                                                 "(모의 LLM 답 — 실제 모델이 아닙니다)"}
    q = ""
    for m in reversed(msgs):
        if m.get("role") == "user":
            q = m.get("content") if isinstance(m.get("content"), str) else json.dumps(m.get("content"), ensure_ascii=False)
            break
    pick = _pick(body.get("tools") or [], q)
    if pick:
        return {"role": "assistant", "content": "", "tool_calls": [{"id": f"call_{uuid.uuid4().hex[:8]}", "type": "function",
                                                                   "function": {"name": pick[0], "arguments": json.dumps(pick[1], ensure_ascii=False)}}]}
    return {"role": "assistant", "content": "모의 LLM입니다. 도구 없이 답할 수 있는 질문이 아닙니다."}


class _H(BaseHTTPRequestHandler):
    def log_message(self, *a):  # 조용히
        return

    def do_GET(self):
        if self.path.rstrip("/").endswith("/models"):
            self._json({"object": "list", "data": [{"id": "mock", "object": "model"}]})
        else:
            self._json({"ok": True, "mock": True})

    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if not self.path.rstrip("/").endswith("/chat/completions"):
            return self._json({"error": {"message": "모의 LLM은 /v1/chat/completions만"}}, 404)
        msg = reply(body)
        finish = "tool_calls" if msg.get("tool_calls") else "stop"
        usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
        if not body.get("stream"):
            return self._json({"id": "mock", "object": "chat.completion", "model": body.get("model", "mock"),
                               "choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": usage})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()

        def send(delta: dict, fin=None):
            chunk = {"id": "mock", "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": delta, "finish_reason": fin}]}
            self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode())
            self.wfile.flush()
        if msg.get("tool_calls"):
            tc = msg["tool_calls"][0]
            send({"tool_calls": [{"index": 0, "id": tc["id"], "type": "function", "function": {"name": tc["function"]["name"], "arguments": ""}}]})
            send({"tool_calls": [{"index": 0, "function": {"arguments": tc["function"]["arguments"]}}]})
        else:
            for i in range(0, len(msg["content"]), 12):           # 글자가 흘러나오는 모양(스트리밍 화면 시험)
                send({"content": msg["content"][i:i + 12]})
                time.sleep(0.03)
        send({}, finish)
        self.wfile.write(f"data: {json.dumps({'choices': [], 'usage': usage})}\n\ndata: [DONE]\n\n".encode())
        self.wfile.flush()

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def serve(host: str = "127.0.0.1", port: int = 8000, background: bool = False) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), _H)
    if background:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    else:
        print(f"모의 LLM: http://{host}:{port}/v1 (KSX_LLM_URL에 넣기)", flush=True)
        srv.serve_forever()
    return srv
