import { api } from "./api";
import { currentUser } from "./auth";

// 콘솔 데이터 — 대화 서버(도구 허브)의 전용 도구를 사용자 토큰으로 부른다. 범위는 도구가 토큰에서 정한다.
export type ToolResult<R = Record<string, unknown>> = {
  rows?: R[];
  provenance?: Record<string, unknown>;
  scope?: Record<string, unknown>;
  truncated?: boolean;
  error?: { code: string; message: string; [k: string]: unknown };
};

export async function callTool<R = Record<string, unknown>>(server: string, tool: string, args: Record<string, unknown> = {}) {
  const r = await api<{ ms: number; result: ToolResult<R> }>("/api/tool", { method: "POST", body: JSON.stringify({ server, tool, args }) });
  if (r.result?.error) throw new Error(r.result.error.message || r.result.error.code);
  return { ...r.result, ms: r.ms };
}

// AI 에이전트 — 대화 서버 /chat 사건 흐름(SSE)을 그대로 받는다
export type ChatEvent = { type: string; [k: string]: unknown };

export async function chatStream(question: string, history: { role: string; content: string }[], onEvent: (e: ChatEvent) => void, signal?: AbortSignal, fresh = false) {
  const u = await currentUser();
  const r = await fetch("/api/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(u ? { Authorization: `Bearer ${u.access_token}` } : {}) },
    body: JSON.stringify({ question, history, ...(fresh ? { fresh: true } : {}) }),   // fresh: 저장된 답 대신 다시 조회(결정 #148)
    signal,
  });
  if (!r.ok || !r.body) throw new Error(`${r.status} ${await r.text()}`);
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i + 2);
      for (const line of block.split("\n")) {
        if (line.startsWith("data:")) {
          try {
            onEvent(JSON.parse(line.slice(5).trim()));
          } catch {
            /* 깨진 조각은 건너뜀 */
          }
        }
      }
    }
  }
}
