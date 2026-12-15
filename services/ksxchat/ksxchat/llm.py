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
    extra: dict = field(default_factory=dict)     # 모델별 추가 인자(예: chat_template_kwargs)

    def _req(self, body: dict) -> urllib.request.Request:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
        return urllib.request.Request(self.url.rstrip("/") + "/chat/completions", method="POST",
                                      data=json.dumps(body, ensure_ascii=False).encode(), headers=h)

    def _body(self, messages, tools=None, stream=False, **kw) -> dict:
        b = {"model": self.model, "messages": messages, "temperature": self.temperature,
             "max_tokens": kw.get("max_tokens", self.max_tokens), "stream": stream, **self.extra}
        if tools:
            b["tools"] = tools
            b["tool_choice"] = kw.get("tool_choice", "auto")
        if stream:
            b["stream_options"] = {"include_usage": True}
        return b

    def complete(self, messages: list[dict], tools: list[dict] | None = None, **kw) -> dict:
        """한 번에 받기 → {message, usage, ms}. 도구 호출 단계에 쓴다."""
        t0 = time.time()
        try:
            with urllib.request.urlopen(self._req(self._body(messages, tools, **kw)), timeout=self.timeout) as r:
                js = json.load(r)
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
