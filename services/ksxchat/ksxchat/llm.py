"""LLM 연결 — OpenAI 호환 /v1/chat/completions (vLLM · LiteLLM · 시험용 모의 서버 모두 같은 형식).

표준 라이브러리만 쓴다(urllib). 스트리밍은 SSE 줄을 읽어 조각(delta)을 내보낸다 — 첫 토큰 시각을 재려고.
모델 교체는 설정(chat.llm.model)만 바꾼다(D-2 측정).
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field


class LLMError(RuntimeError):
    pass


@dataclass
class LLM:
    url: str                      # 예: http://host.docker.internal:8000/v1
    model: str
    api_key: str = ""
    temperature: float = 0.0
    max_tokens: int = 1500
    timeout: int = 120
    # 결정 #89 ⑧: 호출 한 번의 전체 시간 제한(초, 0이면 timeout과 같게). urllib의 timeout은 '읽기 한 번'의 대기라 조각이 드문드문
    # 계속 오면 끝나지 않는다 — 2026-12-17 Claude 측정에서 D-SC02-16·D-SC03-21이 21~25분 멈춤(평소 한 문항 ≤ 75초)
    total_timeout: int = 0
    extra: dict = field(default_factory=dict)     # 모델별 추가 인자(예: chat_template_kwargs)
    # 결정 #80(상용 API 상한 측정): 공급사마다 받지 않는 인자가 있다 — Claude 4.7 이후는 temperature<1이면 400,
    # OpenAI 추론 모델은 max_tokens 대신 max_completion_tokens. 모델 표(chat.llm.models)의 omit·token_param으로 정한다.
    omit: tuple = ()
    token_param: str = "max_tokens"

    def _req(self, body: dict) -> urllib.request.Request:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return urllib.request.Request(self.url.rstrip("/") + "/chat/completions", method="POST",
                                      data=json.dumps(body, ensure_ascii=False).encode(), headers=h)

    def _body(self, messages, tools=None, stream=False, **kw) -> dict:
        b = {"model": self.model, "messages": messages, "temperature": self.temperature,
             self.token_param: kw.get("max_tokens", self.max_tokens), "stream": stream, **self.extra}
        for k in self.omit:
            b.pop(k, None)
        if tools:
            b["tools"] = tools
            b["tool_choice"] = kw.get("tool_choice", "auto")
        if stream:
            b["stream_options"] = {"include_usage": True}
        return b

    def _deadline(self, t0: float):
        lim = self.total_timeout or self.timeout
        if lim and time.time() - t0 > lim:
            raise LLMError(f"LLM 전체 시간 제한 {lim}초 초과({self.url}) — 응답이 끝나지 않음")

    def complete(self, messages: list[dict], tools: list[dict] | None = None, **kw) -> dict:
        """한 번에 받기 → {message, usage, ms}. 도구 호출 단계에 쓴다."""
        t0 = time.time()
        try:
            with urllib.request.urlopen(self._req(self._body(messages, tools, **kw)), timeout=self.timeout) as r:
                buf = bytearray()
                while True:
                    part = r.read(65536)
                    if not part:
                        break
                    buf += part
                    self._deadline(t0)
                js = json.loads(bytes(buf))
        except urllib.error.HTTPError as e:
            raise LLMError(f"LLM {e.code}: {e.read().decode(errors='replace')[:400]}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise LLMError(f"LLM 접속 실패({self.url}): {e}") from e
        msg = js["choices"][0]["message"]
        return {"message": msg, "usage": js.get("usage") or {}, "ms": int((time.time() - t0) * 1000),
                "finish": js["choices"][0].get("finish_reason")}

    def stream_turn(self, messages: list[dict], tools: list[dict] | None = None, **kw):
        """한 턴을 스트리밍으로: ("delta", 글 조각) … ("message", {content, tool_calls}, {usage, ttft_ms, ms, finish}).
        도구 호출 조각(delta.tool_calls)은 모아서 마지막 message에 넣는다. 추론(reasoning_content)은 버린다."""
        t0 = time.time()
        ttft, usage, finish = None, {}, None
        content, calls, reasoning = [], {}, 0
        try:
            r = urllib.request.urlopen(self._req(self._body(messages, tools, stream=True, **kw)), timeout=self.timeout)
        except urllib.error.HTTPError as e:
            raise LLMError(f"LLM {e.code}: {e.read().decode(errors='replace')[:400]}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise LLMError(f"LLM 접속 실패({self.url}): {e}") from e
        with r:
            for raw in r:
                self._deadline(t0)                     # 결정 #89 ⑧: 조각이 드문드문 와도 전체 시간에서 끊는다
                line = raw.decode("utf-8", errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                js = json.loads(data)
                if js.get("usage"):
                    usage = js["usage"]
                for ch in js.get("choices") or []:
                    d = ch.get("delta") or {}
                    finish = ch.get("finish_reason") or finish
                    reasoning += len(d.get("reasoning_content") or d.get("reasoning") or "")   # 길이만 센다(G-2b)
                    piece = d.get("content") or ""
                    if piece:
                        if ttft is None:
                            ttft = int((time.time() - t0) * 1000)
                        content.append(piece)
                        yield "delta", piece
                    for tc in d.get("tool_calls") or []:
                        i = tc.get("index", 0)
                        c = calls.setdefault(i, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                        if tc.get("id"):
                            c["id"] = tc["id"]
                        f = tc.get("function") or {}
                        if f.get("name"):
                            c["function"]["name"] += f["name"]
                        if f.get("arguments"):
                            c["function"]["arguments"] += f["arguments"]
        msg = {"role": "assistant", "content": "".join(content)}
        if calls:
            msg["tool_calls"] = [calls[i] for i in sorted(calls)]
            for n, c in enumerate(msg["tool_calls"]):
                c["id"] = c["id"] or f"call_{n}"
        yield "message", msg, {"usage": usage, "ttft_ms": ttft, "ms": int((time.time() - t0) * 1000), "finish": finish,
                         "reasoning_chars": reasoning}


def probe(llm: LLM) -> dict:
    """도구 호출이 되는지 한 번 찔러 본다(결정 #80) — 상용 API 모델이 Chat Completions에서 도구를 부르는지 측정 전에 확인.
    날씨 같은 바깥 지식 없이 반드시 도구를 불러야 답할 수 있는 질문 하나와 도구 하나."""
    tool = {"type": "function", "function": {"name": "lookup_equipment", "description": "설비 ID로 설비 이름을 찾는다",
                                             "parameters": {"type": "object", "properties": {"equipment_id": {"type": "string"}},
                                                            "required": ["equipment_id"]}}}
    msgs = [{"role": "system", "content": "설비 정보는 반드시 도구로 조회한다."},
            {"role": "user", "content": "설비 LKT-01의 이름은?"}]
    try:
        r = llm.complete(msgs, [tool], max_tokens=max(llm.max_tokens, 1024))
    except LLMError as e:
        return {"ok": False, "error": str(e)[:400]}
    calls = r["message"].get("tool_calls") or []
    args = calls[0]["function"].get("arguments") if calls else None
    return {"ok": bool(calls) and "LKT-01" in (args or ""), "tool_calls": len(calls), "arguments": args,
            "finish": r.get("finish"), "ms": r["ms"], "text": (r["message"].get("content") or "")[:200]}
