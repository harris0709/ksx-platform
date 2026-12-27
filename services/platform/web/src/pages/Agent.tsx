import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, ArrowUp, Bot, ChevronDown, ChevronRight, Database, FileText, Gauge, History, Loader2, MessageSquare, Mic, Network, Plus, Sparkles, Square, Timer, Trash2 } from "lucide-react";
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useDictation, type SttConfig } from "@/lib/stt";
import { chatStream, type ChatEvent } from "@/lib/tools";
import { cn } from "@/lib/utils";

// AI 에이전트 — 대화 서버(/chat SSE)의 사건 흐름: scope·tool_call·tool_result·delta·discard·check·final·error(설계안 3절)
// 근거 [R번호]는 도구 결과 번호. 음성 입력(설계안 12절)은 받아쓰기 후 확인 — 질문창에 채우기만 한다.
const SERVER_ICON: Record<string, typeof Database> = { "ksx-kpi": Gauge, "ksx-ledger": Database, "ksx-timeseries": Timer, "ksx-ontology": Network, "ksx-docs": FileText };
const SAMPLES = ["이번 달 추론 사건 중 심각한 것은?", "품질 관련 SOP 조항을 찾아줘", "지난달 KPI 중 목표에 못 미친 것은?"];

type Source = { n: number; server: string; tool: string; args?: Record<string, unknown>; ms?: number; error?: { message?: string } | null; row_count?: number; rows?: Record<string, unknown>[]; done: boolean };
type Turn = { id: number; q: string; answer: string; sources: Source[]; status: "run" | "ok" | "warn" | "error"; check?: { ok: boolean; problems?: string[] }; ms?: number; first?: number; progress?: string[]; error?: string; cached?: { at: string; data_version: string } };

type Conv = { id: string; title: string; scope: string[]; updated_at: number; n: number };
type Saved = { question: string; answer: string; sources: Omit<Source, "done">[]; check?: Turn["check"]; ms?: number; status: "ok" | "warn" | "error" };

const short = (s: string) => s.replace(/^ksx-/, "");
const when = (t: number) => {
  const d = new Date(t * 1000);
  return d.toDateString() === new Date().toDateString() ? d.toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" }) : d.toLocaleDateString("ko-KR", { month: "short", day: "numeric" });
};

export function Agent() {
  const s = useSession();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [open, setOpen] = useState<{ t: number; n: number } | null>(null);
  const [convs, setConvs] = useState<Conv[]>([]);
  const [cid, setCid] = useState<string | null>(null);           // 지금 대화(저장된 대화 id) — 첫 질문 때 만든다(#136)
  const [saveErr, setSaveErr] = useState<string>();
  const loadList = () =>
    api<{ conversations: Conv[] }>("/api/conversations")
      .then((r) => setConvs(r.conversations))
      .catch(() => undefined);
  const [stt, setStt] = useState<SttConfig | null>(null);
  useEffect(() => {
    loadList();
    api<SttConfig>("/api/stt/config")
      .then(setStt)
      .catch(() => setStt(null));
  }, []);
  const abort = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);
  const busy = turns.some((t) => t.status === "run");
  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length]);
  if (s.state !== "ready") return null;
  const plants = s.me.scope.plants.join(", ");

  const update = (id: number, f: (t: Turn) => Turn) => setTurns((ts) => ts.map((t) => (t.id === id ? f(t) : t)));

  async function openConv(id: string) {
    if (busy) return;
    const c = await api<{ id: string; turns: Saved[] }>(`/api/conversations/${id}`).catch(() => null);
    if (!c) return loadList();
    setCid(c.id);
    setOpen(null);
    setTurns(c.turns.map((t, i) => ({ id: i + 1, q: t.question, answer: t.answer, sources: (t.sources ?? []).map((x) => ({ ...x, done: true })), status: t.status, check: t.check ?? undefined, ms: t.ms ?? undefined })));
  }

  async function removeConv(id: string) {
    if (!window.confirm("이 대화를 지울까요? 되돌릴 수 없습니다.")) return;
    await api(`/api/conversations/${id}`, { method: "DELETE" }).catch(() => undefined);
    if (id === cid) newConv();
    loadList();
  }

  function newConv() {
    setCid(null);
    setTurns([]);
    setOpen(null);
  }

  // replaceId: 저장된 답의 "다시 조회" — 같은 자리에서 새로 묻는다(그 앞까지의 대화만 이어 받음, 결정 #148)
  async function ask(q: string, replaceId?: number) {
    q = q.trim();
    if (!q || busy) return;
    const id = replaceId ?? Date.now();
    const rec: Saved = { question: q, answer: "", sources: [], status: "ok" };   // 저장용 — 화면 상태와 같은 사건을 받아 채운다
    const before = replaceId != null ? turns.slice(0, turns.findIndex((t) => t.id === replaceId)) : turns;
    const history = before.flatMap((t) => [{ role: "user", content: t.q }, { role: "assistant", content: t.answer }]).slice(-6);
    if (replaceId != null) update(id, (t) => ({ ...t, answer: "", sources: [], status: "run", check: undefined, ms: undefined, first: undefined, progress: undefined, error: undefined, cached: undefined }));
    else setTurns((ts) => [...ts, { id, q, answer: "", sources: [], status: "run" }]);
    setDraft("");
    abort.current = new AbortController();
    const on = (e: ChatEvent) => {
      if (e.type === "tool_call") rec.sources.push({ n: e.n as number, server: e.server as string, tool: e.tool as string, args: e.args as Record<string, unknown> });
      else if (e.type === "tool_result") rec.sources = rec.sources.map((x) => (x.n === e.n ? { ...x, ms: e.ms as number, error: e.error as Source["error"], row_count: e.row_count as number, rows: e.rows as Source["rows"] } : x));
      else if (e.type === "delta") rec.answer += e.text as string;
      else if (e.type === "discard") rec.answer = "";
      else if (e.type === "final") Object.assign(rec, { answer: (e.answer as string) || rec.answer, check: e.check, status: e.verified ? "ok" : "warn", ms: (e.metrics as { total_ms?: number })?.total_ms });
      else if (e.type === "error") Object.assign(rec, { status: "error", answer: rec.answer || `오류: ${e.message as string}` });
      if (e.type === "tool_call") update(id, (t) => ({ ...t, sources: [...t.sources, { n: e.n as number, server: e.server as string, tool: e.tool as string, args: e.args as Record<string, unknown>, done: false }] }));
      else if (e.type === "tool_result")
        update(id, (t) => ({
          ...t,
          sources: t.sources.map((x) => (x.n === e.n ? { ...x, ms: e.ms as number, error: e.error as Source["error"], row_count: e.row_count as number, rows: e.rows as Source["rows"], done: true } : x)),
        }));
      else if (e.type === "delta") update(id, (t) => ({ ...t, answer: t.answer + (e.text as string) }));
      else if (e.type === "discard")
        // 도구 앞의 말은 진행 문장으로 남긴다(결정 #142 — D-6 첫 토큰), 그 밖의 되돌림은 지운다
        update(id, (t) => ({ ...t, answer: "", progress: e.progress ? [...(t.progress ?? []), e.progress as string] : t.progress }));
      else if (e.type === "final") {
        const m = e.metrics as { total_ms?: number; first_visible_ms?: number; hub_ms?: number } | undefined;
        update(id, (t) => ({ ...t, answer: (e.answer as string) || t.answer, check: e.check as Turn["check"], status: e.verified ? "ok" : "warn", ms: m?.total_ms, first: m?.first_visible_ms != null ? m.first_visible_ms + (m.hub_ms ?? 0) : undefined, cached: (e.cached as Turn["cached"]) ?? undefined }));
      }
      else if (e.type === "error") update(id, (t) => ({ ...t, status: "error", error: e.message as string }));
    };
    let conv = cid;
    try {
      if (!conv) {
        const c = await api<Conv>("/api/conversations", { method: "POST", body: JSON.stringify({ title: q }) });
        conv = c.id;
        setCid(c.id);
      }
    } catch {
      conv = null;                                       // 저장이 안 돼도 대화는 한다
    }
    try {
      await chatStream(q, history, on, abort.current.signal, replaceId != null);
      update(id, (t) => (t.status === "run" ? { ...t, status: t.answer ? "ok" : "error", error: t.answer ? undefined : "응답이 끝나지 않았습니다" } : t));
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      update(id, (t) => ({ ...t, status: "error", error: msg.includes("abort") ? "중지했습니다" : msg }));
      Object.assign(rec, { status: "error", answer: rec.answer || (msg.includes("abort") ? "중지했습니다" : `오류: ${msg}`) });
    }
    if (conv && replaceId == null) {                     // 다시 조회는 같은 질문이라 대화 기록에 새 질문으로 더하지 않는다
      try {
        await api(`/api/conversations/${conv}/turns`, { method: "POST", body: JSON.stringify(rec) });
        setSaveErr(undefined);
      } catch (e) {
        setSaveErr(`대화를 저장하지 못했습니다: ${e instanceof Error ? e.message : String(e)}`);
      }
      loadList();
    }
  }

  const current = turns.find((t) => t.id === open?.t) ?? turns[turns.length - 1];

  return (
    <div className="grid gap-4 xl:grid-cols-[220px_minmax(0,1fr)_340px]">
      <Card className="hidden h-fit p-3 xl:sticky xl:top-0 xl:block xl:max-h-[calc(100vh-140px)] xl:overflow-auto">
        <Button variant="secondary" size="sm" className="mb-3 w-full" onClick={newConv} disabled={busy}>
          <Plus /> 새 대화
        </Button>
        <div className="mb-1 flex items-center gap-1.5 px-1 text-[11px] font-semibold uppercase tracking-wider text-muted-fg">
          <MessageSquare className="size-3.5" /> 지난 대화
        </div>
        <div className="mb-3 max-h-[40vh] overflow-auto">
          {convs.length === 0 && <div className="px-2 py-1 text-xs text-muted-fg">저장된 대화가 없습니다</div>}
          {convs.map((c) => (
            <div key={c.id} className={cn("group mb-0.5 flex items-center rounded-lg", cid === c.id ? "bg-brand-500/10" : "hover:bg-muted")}>
              <button onClick={() => openConv(c.id)} disabled={busy} className="min-w-0 flex-1 px-2.5 py-1.5 text-left">
                <div className={cn("truncate text-sm", cid === c.id ? "text-fg" : "text-muted-fg")}>{c.title}</div>
                <div className="text-[10px] text-muted-fg/80">
                  {when(c.updated_at)} · 질문 {c.n}
                </div>
              </button>
              <button onClick={() => removeConv(c.id)} className="mr-1 hidden rounded p-1 text-muted-fg hover:text-rose-500 group-hover:block" aria-label="대화 지우기" title="대화 지우기">
                <Trash2 className="size-3.5" />
              </button>
            </div>
          ))}
        </div>
        <div className="mb-2 flex items-center gap-1.5 px-1 text-[11px] font-semibold uppercase tracking-wider text-muted-fg">
          <History className="size-3.5" /> 이 대화의 질문
        </div>
        {turns.length === 0 && <div className="px-2 py-1 text-xs text-muted-fg">아직 질문이 없습니다</div>}
        {turns.map((t) => (
          <button key={t.id} onClick={() => {
              setOpen({ t: t.id, n: t.sources[0]?.n ?? 0 });
              document.getElementById(`turn-${t.id}`)?.scrollIntoView({ block: "start" });
            }} className={cn("mb-0.5 w-full truncate rounded-lg px-2.5 py-2 text-left text-sm", current?.id === t.id ? "bg-brand-500/10 text-fg" : "text-muted-fg hover:bg-muted")}>
            {t.q}
          </button>
        ))}
        <div className="mt-3 px-1 text-[11px] text-muted-fg/80">대화는 내 계정에만 저장됩니다(다른 사람은 볼 수 없음).</div>
        {saveErr && <div className="mt-2 px-1 text-[11px] text-rose-500">{saveErr}</div>}
      </Card>

      <div className="flex min-w-0 flex-col gap-4">
        {turns.length === 0 && (
          <Card className="relative overflow-hidden p-8 text-center">
            <div className="grid-dots absolute inset-0 opacity-50" />
            <div className="relative mx-auto flex max-w-md flex-col items-center gap-3">
              <span className="flex size-14 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500 to-accent-500 text-white shadow-lg shadow-brand-500/30">
                <Bot className="size-7" />
              </span>
              <div className="text-xl font-bold">무엇이든 물어보세요</div>
              <p className="text-sm text-muted-fg">답은 원장·지식 그래프·SOP 도구의 결과로 만들고, 숫자마다 근거 번호 [R]를 붙입니다. 보이는 데이터는 내 범위(공장 {plants})뿐입니다.</p>
            </div>
          </Card>
        )}
        {turns.map((t) => (
          <Card key={t.id} id={`turn-${t.id}`} className="scroll-mt-2 p-5">
            <div className="flex justify-end">
              <div className="max-w-[80%] rounded-2xl rounded-br-md bg-gradient-to-br from-brand-600 to-brand-500 px-4 py-2.5 text-sm text-white shadow-md shadow-brand-500/20">{t.q}</div>
            </div>
            <div className="mt-5 flex gap-3">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-accent-500 text-white">
                <Bot className="size-5" />
              </span>
              <div className="min-w-0 flex-1">
                <ToolTrail sources={t.sources} />
                {!!t.progress?.length && (
                  <div className="mt-2 space-y-0.5">
                    {t.progress.map((p, i) => (
                      <div key={i} className="flex items-start gap-1.5 text-[13px] leading-6 text-muted-fg">
                        <ChevronRight className="mt-1 size-3.5 shrink-0 text-brand-500" /> <span>{p}</span>
                      </div>
                    ))}
                  </div>
                )}
                {t.answer ? (
                  <div className="mt-3 space-y-1.5 text-[14.5px] leading-7">
                    <Markdown text={t.answer} active={open?.t === t.id ? open.n : null} onRef={(n) => setOpen({ t: t.id, n })} />
                  </div>
                ) : t.status === "run" ? (
                  <div className="mt-3 flex items-center gap-2 text-sm text-muted-fg">
                    <Loader2 className="size-4 animate-spin" /> {t.sources.length ? "근거를 모아 답을 쓰는 중…" : "질문을 해석하는 중…"}
                  </div>
                ) : null}
                {t.error && (
                  <div className="mt-3 flex items-start gap-2 rounded-xl bg-rose-500/10 px-3 py-2 text-sm text-rose-600 dark:text-rose-400">
                    <AlertTriangle className="mt-0.5 size-4 shrink-0" /> {t.error}
                  </div>
                )}
                {t.status !== "run" && !t.error && (
                  <div className="mt-4 flex flex-wrap items-center gap-2 text-xs text-muted-fg">
                    {t.check && <Badge tone={t.check.ok ? "ok" : "warn"}>{t.check.ok ? "점검 통과" : `점검: ${t.check.problems?.[0] ?? "확정 못함"}`}</Badge>}
                    <Badge>범위 {plants}</Badge>
                    {t.first != null && <span>첫 표시 {(t.first / 1000).toFixed(1)}초 ·</span>}
                    {t.ms && <span>응답 {(t.ms / 1000).toFixed(1)}초</span>}
                    {t.cached && (
                      <>
                        <Badge tone="brand">저장된 답 · 데이터 기준 {t.cached.data_version}</Badge>
                        <button type="button" disabled={busy} onClick={() => ask(t.q, t.id)} className="rounded-md px-1.5 py-0.5 text-brand-600 hover:bg-brand-500/10 disabled:opacity-50 dark:text-brand-400">
                          다시 조회
                        </button>
                      </>
                    )}
                  </div>
                )}
              </div>
            </div>
          </Card>
        ))}
        <div ref={end} />

        {/* 입력창은 스크롤해도 화면 아래에 붙어 있다(PC 확인: 긴 답 뒤에 입력창이 밀려 내려감) */}
        <div className="sticky bottom-0 z-20 -mx-2 -mb-4 bg-gradient-to-t from-[var(--bg)] from-70% to-transparent px-2 pb-4 pt-6 md:-mb-8 md:pb-8">
          <Composer stt={stt} draft={draft} setDraft={setDraft} busy={busy} plants={plants} onSend={() => ask(draft)} onStop={() => abort.current?.abort()} />
        </div>
        {turns.length === 0 && (
          <div className="flex flex-wrap gap-2">
            {SAMPLES.map((q) => (
              <button key={q} onClick={() => setDraft(q)} className="glass rounded-full px-3 py-1.5 text-xs text-muted-fg hover:text-fg">
                <Sparkles className="mr-1 inline size-3 text-brand-500" />
                {q}
              </button>
            ))}
          </div>
        )}
      </div>

      <Card className="h-fit p-4 xl:sticky xl:top-0 xl:max-h-[calc(100vh-140px)] xl:overflow-auto">
        <div className="mb-3 flex items-center justify-between">
          <div className="text-sm font-semibold">근거</div>
          <span className="text-xs text-muted-fg">도구 호출 {current?.sources.length ?? 0}건</span>
        </div>
        {!current?.sources.length && <div className="text-xs text-muted-fg">답에 쓰인 도구 결과가 여기에 보입니다.</div>}
        <div className="flex flex-col gap-2">
          {current?.sources.map((src) => (
            <SourceCard key={src.n} src={src} open={open?.t === current.id && open.n === src.n} onToggle={() => setOpen(open?.t === current.id && open.n === src.n ? null : { t: current.id, n: src.n })} />
          ))}
        </div>
      </Card>
    </div>
  );
}

function ToolTrail({ sources }: { sources: Source[] }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {sources.map((s) => {
        const I = SERVER_ICON[s.server] ?? Database;
        return (
          <motion.span key={s.n} initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }} className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px]", s.error ? "border-rose-500/40 text-rose-500" : "border-border bg-muted/60 text-muted-fg")}>
            {s.done ? <I className="size-3 text-brand-500" /> : <Loader2 className="size-3 animate-spin" />}
            {short(s.server)}.{s.tool}
            {s.ms !== undefined && <span className="text-muted-fg/70">{s.ms}ms</span>}
          </motion.span>
        );
      })}
    </div>
  );
}

function Markdown({ text, onRef, active }: { text: string; onRef: (n: number) => void; active: number | null }) {
  const inline = (line: string): ReactNode[] =>
    line.split(/(\*\*[^*]+\*\*|\[R\d+\])/g).map((part, i) => {
      if (/^\*\*/.test(part)) return <strong key={i}>{part.slice(2, -2)}</strong>;
      const m = part.match(/^\[R(\d+)\]$/);
      if (m) {
        const n = Number(m[1]);
        return (
          <button key={i} onClick={() => onRef(n)} className={cn("mx-0.5 inline-flex h-5 items-center rounded-md px-1.5 align-[1px] text-[11px] font-semibold transition-colors", active === n ? "bg-brand-500 text-white" : "bg-brand-500/12 text-brand-600 hover:bg-brand-500/25 dark:text-brand-400")}>
            R{n}
          </button>
        );
      }
      return <Fragment key={i}>{part}</Fragment>;
    });
  // 마크다운 표(| a | b | + |---|) — 실제 모델 답에 자주 나온다(PC 확인: 표가 글자 그대로 보임)
  const cells = (l: string) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
  const isSep = (l: string) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l);
  const blocks: ({ kind: "line"; l: string } | { kind: "table"; head: string[]; body: string[][] })[] = [];
  const lines = text.split("\n");
  for (let i = 0; i < lines.length; i++) {
    if (/^\s*\|.*\|\s*$/.test(lines[i]) && i + 1 < lines.length && isSep(lines[i + 1])) {
      const head = cells(lines[i]);
      const body: string[][] = [];
      i += 2;
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) body.push(cells(lines[i++]));
      i--;
      blocks.push({ kind: "table", head, body });
    } else blocks.push({ kind: "line", l: lines[i] });
  }
  return (
    <>
      {blocks.map((b, i) =>
        b.kind === "table" ? (
          <div key={i} className="my-2 overflow-x-auto rounded-xl border border-border">
            <table className="w-full text-[13px] leading-6">
              <thead className="bg-muted/60 text-left">
                <tr>
                  {b.head.map((h, j) => (
                    <th key={j} className="whitespace-nowrap px-3 py-1.5 font-semibold">
                      {inline(h)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.body.map((r, k) => (
                  <tr key={k} className="border-t border-border/60">
                    {b.head.map((_, j) => (
                      <td key={j} className="px-3 py-1.5 align-top tabular-nums">
                        {inline(r[j] ?? "")}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          line(b.l, i)
        ),
      )}
    </>
  );
  function line(l: string, i: number) {
    return /^\s*[-*] /.test(l) ? (
      <div key={i} className="flex gap-2 pl-1">
        <span className="mt-[11px] size-1.5 shrink-0 rounded-full bg-brand-500" />
        <span>{inline(l.replace(/^\s*[-*] /, ""))}</span>
      </div>
    ) : /^#+ /.test(l) ? (
      <p key={i} className="pt-1 font-semibold">
        {inline(l.replace(/^#+ /, ""))}
      </p>
    ) : l ? (
      <p key={i}>{inline(l)}</p>
    ) : (
      <div key={i} className="h-1" />
    );
  }
}

const fmt = (v: unknown) => (v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));

function SourceCard({ src, open, onToggle }: { src: Source; open: boolean; onToggle: () => void }) {
  const I = SERVER_ICON[src.server] ?? Database;
  const cols = src.rows?.length ? Object.keys(src.rows[0]).slice(0, 5) : [];
  const args = Object.entries(src.args ?? {})
    .map(([k, v]) => `${k}=${fmt(v)}`)
    .join(" · ");
  return (
    <div className={cn("rounded-xl border transition-colors", open ? "border-brand-500/40 bg-brand-500/5" : "border-border")}>
      <button onClick={onToggle} className="flex w-full items-center gap-2.5 p-3 text-left">
        <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-brand-500/12 text-[11px] font-bold text-brand-600 dark:text-brand-400">R{src.n}</span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1 text-xs text-muted-fg">
            <I className="size-3" />
            {short(src.server)}.{src.tool}
          </span>
          <span className="block truncate text-sm">{src.error ? `오류: ${src.error.message ?? ""}` : src.done ? `${src.row_count ?? 0}행 · ${args || "인자 없음"}` : "조회 중…"}</span>
        </span>
        <ChevronDown className={cn("size-4 text-muted-fg transition-transform", open && "rotate-180")} />
      </button>
      <AnimatePresence initial={false}>
        {open && cols.length > 0 && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <div className="mx-3 mb-3 max-h-72 overflow-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-left text-muted-fg">
                    {cols.map((k) => (
                      <th key={k} className="sticky top-0 border-b border-border bg-card pb-1 pr-2 font-medium">
                        {k}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {src.rows!.map((r, i) => (
                    <tr key={i}>
                      {cols.map((k) => (
                        <td key={k} className="max-w-40 truncate border-b border-border/50 py-1 pr-2 tabular-nums" title={fmt(r[k])}>
                          {fmt(r[k])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
              {(src.row_count ?? 0) > (src.rows?.length ?? 0) && <div className="pt-1 text-[11px] text-muted-fg">처음 {src.rows!.length}행만 표시 · 전체 {src.row_count}행</div>}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function Composer({ stt, draft, setDraft, busy, plants, onSend, onStop }: { stt: SttConfig | null; draft: string; setDraft: (v: string | ((d: string) => string)) => void; busy: boolean; plants: string; onSend: () => void; onStop: () => void }) {
  const box = useRef<HTMLTextAreaElement>(null);
  const d = useDictation(stt, (t) => {
    setDraft((v) => (v.trim() ? `${v.trimEnd()} ${t}` : t));
    setTimeout(() => box.current?.focus(), 0);
  });
  const mic = !!stt && stt.engine !== "off";
  useEffect(() => {
    if (!mic) return;
    const key = (e: KeyboardEvent) => {
      if (e.ctrlKey && e.shiftKey && e.code === "Space") {
        e.preventDefault();
        void d.toggle();
      }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  });
  return (
    <Card className="p-3">
      <textarea
        ref={box}
        value={draft}
        onChange={(e) => {
          setDraft(e.target.value);
          d.clearInfo();
          if (!e.target.value.trim()) d.clearCands();
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            d.clearCands();
            onSend();
          }
        }}
        rows={2}
        maxLength={2000}
        placeholder={mic ? "질문을 입력하거나 마이크로 말하세요 (Enter 보내기 · Shift+Enter 줄바꿈 · Ctrl+Shift+Space 음성)" : "질문을 입력하세요 (Enter 보내기 · Shift+Enter 줄바꿈)"}
        className="w-full resize-none bg-transparent px-2 py-1 text-[14.5px] outline-none placeholder:text-muted-fg/70"
      />
      <AnimatePresence initial={false}>
        {d.state !== "idle" && <Recording d={d} max={stt?.max_s ?? 60} />}
      </AnimatePresence>
      {(d.error || d.info) && d.state === "idle" && <div className={cn("px-2 pb-1 text-xs", d.error ? "text-rose-500" : "text-muted-fg")}>{d.error ?? d.info}</div>}
      {d.cands.length > 0 && d.state === "idle" && (
        // 코드 후보(설계안 12.4-3) — 받아쓴 코드가 기업 코드 목록에 없으면 비슷한 코드를 보여 주고, 눌러야 바꾼다(자동 치환 없음)
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-2 pb-2 text-xs">
          <span className="text-muted-fg">코드 확인:</span>
          {d.cands.map((c) => (
            <span key={c.text} className="inline-flex items-center gap-1">
              <span className="rounded-md bg-amber-500/12 px-1.5 py-0.5 font-medium text-amber-700 line-through decoration-amber-500/60 dark:text-amber-400">{c.text}</span>
              <span className="text-muted-fg">→</span>
              {c.options.map((o) => (
                <button
                  key={o}
                  onClick={() => {
                    setDraft((v) => v.replace(c.text, o));
                    d.dropCand(c.text);
                    box.current?.focus();
                  }}
                  className="rounded-md border border-brand-500/40 bg-brand-500/8 px-1.5 py-0.5 font-medium text-brand-700 hover:bg-brand-500/20 dark:text-brand-300"
                >
                  {o}
                </button>
              ))}
              <button onClick={() => d.dropCand(c.text)} className="px-1 text-muted-fg hover:text-fg" aria-label="그대로 두기" title="그대로 두기">
                ✕
              </button>
            </span>
          ))}
        </div>
      )}
      <div className="flex items-center gap-2 border-t border-border px-1 pt-2">
        <Badge>범위 {plants}</Badge>
        {stt?.engine === "browser" && <span className="text-[11px] text-muted-fg">음성 인식: 브라우저(외부 전송)</span>}
        <div className="ml-auto flex items-center gap-2">
          {mic && (
            <Button
              variant={d.state === "rec" ? "primary" : "ghost"}
              size="icon"
              aria-label={d.state === "rec" ? "녹음 끝" : "음성 입력"}
              title={d.state === "rec" ? "다시 누르면 끝 (Ctrl+Shift+Space)" : "음성 입력 — 누르고 말한 뒤 다시 누르세요 (Ctrl+Shift+Space)"}
              onClick={() => void d.toggle()}
              disabled={d.state === "busy"}
              className={cn(d.state === "rec" && "bg-rose-500 text-white shadow-lg shadow-rose-500/40 hover:bg-rose-600")}
            >
              {d.state === "busy" ? <Loader2 className="animate-spin" /> : d.state === "rec" ? <Square className="fill-current" /> : <Mic />}
            </Button>
          )}
          {busy ? (
            <Button size="icon" variant="outline" aria-label="중지" onClick={onStop}>
              <Square />
            </Button>
          ) : (
            <Button size="icon" aria-label="보내기" onClick={() => (d.clearCands(), onSend())} disabled={!draft.trim() || d.state !== "idle"}>
              <ArrowUp />
            </Button>
          )}
        </div>
      </div>
    </Card>
  );
}

function Recording({ d, max }: { d: ReturnType<typeof useDictation>; max: number }) {
  const mmss = (x: number) => `${Math.floor(x / 60)}:${String(Math.floor(x % 60)).padStart(2, "0")}`;
  return (
    <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
      <div className="mx-1 mb-2 flex items-center gap-3 rounded-xl bg-rose-500/8 px-3 py-2">
        {d.state === "rec" ? (
          <>
            <span className="relative flex size-2.5">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-rose-500/60" />
              <span className="relative inline-flex size-2.5 rounded-full bg-rose-500" />
            </span>
            <span className="w-20 shrink-0 text-xs tabular-nums text-rose-600 dark:text-rose-400">
              {mmss(d.elapsed)} / {mmss(max)}
            </span>
            {d.interim ? (
              <span className="min-w-0 flex-1 truncate text-sm italic text-muted-fg">{d.interim}</span>
            ) : (
              <span className="flex h-7 min-w-0 flex-1 items-center gap-[3px]">
                {d.levels.map((v, i) => (
                  <span key={i} className="w-1 flex-1 rounded-full bg-gradient-to-t from-rose-500 to-brand-500 transition-[height] duration-75" style={{ height: `${Math.max(8, v * 100)}%`, opacity: 0.35 + v * 0.65 }} />
                ))}
              </span>
            )}
            <span className="hidden shrink-0 text-[11px] text-muted-fg sm:inline">다시 누르면 끝</span>
          </>
        ) : (
          <span className="flex items-center gap-2 text-sm text-muted-fg">
            <Loader2 className="size-4 animate-spin" /> 받아쓰는 중…
          </span>
        )}
      </div>
    </motion.div>
  );
}
