import { AnimatePresence, motion } from "framer-motion";
import { ArrowUp, Bot, ChevronDown, Database, FileText, Gauge, History, Mic, Network, Plus, Sparkles, Square, Timer, Wand2 } from "lucide-react";
import { Fragment, useEffect, useState, type ReactNode } from "react";
import { PreviewBanner } from "@/components/PreviewBanner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";
import { CODE_CANDIDATES, CONVERSATION, HISTORY, SAMPLE_QUESTIONS, type Source } from "@/mock/data";

// AI 에이전트 — 질문·스트리밍 답·근거 [R번호]·음성 입력(설계안 3·12절). 시안: 예시 대화
const SERVER_ICON: Record<string, typeof Database> = { kpi: Gauge, ledger: Database, timeseries: Timer, ontology: Network, docs: FileText };

export function Agent() {
  const s = useSession();
  const [open, setOpen] = useState<number | null>(1);
  const [mic, setMic] = useState<"idle" | "rec" | "done">("done");
  const [draft, setDraft] = useState("EQ-M03 금형 온도 이탈이 다음 주 납기에 주는 영향은?");
  if (s.state !== "ready") return null;

  return (
    <div className="flex flex-col gap-4">
      <PreviewBanner note="실제 답은 대화 서버(ksxchat)와 MCP 도구가 사용자 토큰의 범위 안에서 만듭니다." />
      <div className="grid gap-4 xl:grid-cols-[220px_minmax(0,1fr)_340px]">
        {/* 대화 기록 */}
        <Card className="hidden h-fit p-3 xl:block">
          <Button variant="secondary" size="sm" className="mb-3 w-full">
            <Plus /> 새 대화
          </Button>
          <div className="mb-2 flex items-center gap-1.5 px-1 text-[11px] font-semibold uppercase tracking-wider text-muted-fg">
            <History className="size-3.5" /> 최근 대화
          </div>
          {HISTORY.map((h, i) => (
            <button key={h.id} className={cn("mb-0.5 w-full rounded-lg px-2.5 py-2 text-left text-sm", i === 0 ? "bg-brand-500/10 text-fg" : "text-muted-fg hover:bg-muted")}>
              <div className="truncate">{h.title}</div>
              <div className="text-[11px] text-muted-fg">{h.when}</div>
            </button>
          ))}
        </Card>

        {/* 대화 */}
        <div className="flex min-w-0 flex-col gap-4">
          <Card className="p-5">
            <div className="flex justify-end">
              <div className="max-w-[80%] rounded-2xl rounded-br-md bg-gradient-to-br from-brand-600 to-brand-500 px-4 py-2.5 text-sm text-white shadow-md shadow-brand-500/20">
                {CONVERSATION.question}
              </div>
            </div>
            <div className="mt-5 flex gap-3">
              <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-accent-500 text-white">
                <Bot className="size-5" />
              </span>
              <div className="min-w-0 flex-1">
                <ToolTrail sources={CONVERSATION.sources} />
                <div className="mt-3 space-y-1.5 text-[14.5px] leading-7">
                  <Markdown text={CONVERSATION.answer} onRef={setOpen} active={open} />
                </div>
                <div className="mt-4 flex flex-wrap items-center gap-2 text-xs text-muted-fg">
                  <Badge tone="ok">점검 통과 · 숫자 근거 5/5</Badge>
                  <Badge>범위 P1</Badge>
                  <span>기준일 2026-12-20 · 응답 12.8초</span>
                </div>
              </div>
            </div>
          </Card>

          <Composer draft={draft} setDraft={setDraft} mic={mic} setMic={setMic} />

          <div className="flex flex-wrap gap-2">
            {SAMPLE_QUESTIONS.map((q) => (
              <button key={q} onClick={() => setDraft(q)} className="glass rounded-full px-3 py-1.5 text-xs text-muted-fg hover:text-fg">
                <Sparkles className="mr-1 inline size-3 text-brand-500" />
                {q}
              </button>
            ))}
          </div>
        </div>

        {/* 근거 */}
        <Card className="h-fit p-4">
          <div className="mb-3 flex items-center justify-between">
            <div className="text-sm font-semibold">근거</div>
            <span className="text-xs text-muted-fg">도구 호출 {CONVERSATION.sources.length}건</span>
          </div>
          <div className="flex flex-col gap-2">
            {CONVERSATION.sources.map((src) => (
              <SourceCard key={src.n} src={src} open={open === src.n} onToggle={() => setOpen(open === src.n ? null : src.n)} />
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}

function ToolTrail({ sources }: { sources: Source[] }) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {sources.map((s, i) => {
        const I = SERVER_ICON[s.server] ?? Database;
        return (
          <motion.span
            key={s.n}
            initial={{ opacity: 0, x: -6 }}
            animate={{ opacity: 1, x: 0 }}
            transition={{ delay: i * 0.08 }}
            className="inline-flex items-center gap-1 rounded-full border border-border bg-muted/60 px-2 py-0.5 text-[11px] text-muted-fg"
          >
            <I className="size-3 text-brand-500" />
            {s.server}.{s.tool}
            <span className="text-muted-fg/70">{s.ms}ms</span>
          </motion.span>
        );
      })}
    </div>
  );
}

// 간단한 마크다운(굵게·목록) + [R번호] 칩
function Markdown({ text, onRef, active }: { text: string; onRef: (n: number) => void; active: number | null }) {
  const inline = (line: string): ReactNode[] =>
    line.split(/(\*\*[^*]+\*\*|\[R\d+\])/g).map((part, i) => {
      if (/^\*\*/.test(part)) return <strong key={i}>{part.slice(2, -2)}</strong>;
      const m = part.match(/^\[R(\d+)\]$/);
      if (m) {
        const n = Number(m[1]);
        return (
          <button
            key={i}
            onClick={() => onRef(n)}
            className={cn(
              "mx-0.5 inline-flex h-5 items-center rounded-md px-1.5 align-[1px] text-[11px] font-semibold transition-colors",
              active === n ? "bg-brand-500 text-white" : "bg-brand-500/12 text-brand-600 hover:bg-brand-500/25 dark:text-brand-400",
            )}
          >
            R{n}
          </button>
        );
      }
      return <Fragment key={i}>{part}</Fragment>;
    });
  return (
    <>
      {text.split("\n").map((l, i) =>
        l.startsWith("- ") ? (
          <div key={i} className="flex gap-2 pl-1">
            <span className="mt-[11px] size-1.5 shrink-0 rounded-full bg-brand-500" />
            <span>{inline(l.slice(2))}</span>
          </div>
        ) : l ? (
          <p key={i}>{inline(l)}</p>
        ) : (
          <div key={i} className="h-1" />
        ),
      )}
    </>
  );
}

function SourceCard({ src, open, onToggle }: { src: Source; open: boolean; onToggle: () => void }) {
  const I = SERVER_ICON[src.server] ?? Database;
  return (
    <div className={cn("rounded-xl border transition-colors", open ? "border-brand-500/40 bg-brand-500/5" : "border-border")}>
      <button onClick={onToggle} className="flex w-full items-center gap-2.5 p-3 text-left">
        <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-brand-500/12 text-[11px] font-bold text-brand-600 dark:text-brand-400">R{src.n}</span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1 text-xs text-muted-fg">
            <I className="size-3" />
            {src.server}.{src.tool}
          </span>
          <span className="block truncate text-sm">{src.summary}</span>
        </span>
        <ChevronDown className={cn("size-4 text-muted-fg transition-transform", open && "rotate-180")} />
      </button>
      <AnimatePresence initial={false}>
        {open && src.rows && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <table className="mx-3 mb-3 w-[calc(100%-1.5rem)] text-xs">
              <thead>
                <tr className="text-left text-muted-fg">
                  {Object.keys(src.rows[0]).map((k) => (
                    <th key={k} className="border-b border-border pb-1 font-medium">
                      {k}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {src.rows.map((r, i) => (
                  <tr key={i}>
                    {Object.values(r).map((v, j) => (
                      <td key={j} className="border-b border-border/50 py-1 tabular-nums">
                        {v}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

// 질문창 + 음성 입력(받아쓰기 후 확인, 코드 후보 칩)
function Composer({ draft, setDraft, mic, setMic }: { draft: string; setDraft: (v: string) => void; mic: "idle" | "rec" | "done"; setMic: (m: "idle" | "rec" | "done") => void }) {
  const [sec, setSec] = useState(0);
  useEffect(() => {
    if (mic !== "rec") return;
    setSec(0);
    const t = setInterval(() => setSec((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, [mic]);
  return (
    <Card className="p-3">
      <AnimatePresence>
        {mic === "rec" && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
            <div className="mb-2 flex items-center gap-3 rounded-xl bg-rose-500/8 px-3 py-2">
              <span className="relative flex size-2.5">
                <span className="absolute inline-flex size-full animate-ping rounded-full bg-rose-500/60" />
                <span className="relative inline-flex size-2.5 rounded-full bg-rose-500" />
              </span>
              <Wave />
              <span className="text-xs tabular-nums text-muted-fg">0:{String(sec).padStart(2, "0")} / 1:00</span>
              <span className="ml-auto truncate text-xs italic text-muted-fg/80">“EQ 엠 공삼 금형 온도 이탈이 다음 주…”</span>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
      <textarea
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        rows={2}
        placeholder="질문을 입력하거나 마이크로 말하세요 (Ctrl+Shift+Space)"
        className="w-full resize-none bg-transparent px-2 py-1 text-[14.5px] outline-none placeholder:text-muted-fg/70"
      />
      {mic === "done" && (
        <div className="flex flex-wrap items-center gap-1.5 px-2 pb-2 text-xs">
          <Wand2 className="size-3.5 text-brand-500" />
          <span className="text-muted-fg">코드 후보</span>
          {CODE_CANDIDATES.map((c, i) => (
            <button key={c} className={cn("rounded-full border px-2 py-0.5 font-mono", i === 0 ? "border-brand-500/50 bg-brand-500/10 text-brand-600 dark:text-brand-400" : "border-border text-muted-fg hover:text-fg")}>
              {c}
            </button>
          ))}
          <span className="ml-auto text-muted-fg/80">음성 입력 · 서버 Whisper · 0.6초</span>
        </div>
      )}
      <div className="flex items-center gap-2 border-t border-border px-1 pt-2">
        <Badge>범위 P1</Badge>
        <span className="text-xs text-muted-fg">기준일 2026-12-20</span>
        <div className="ml-auto flex items-center gap-2">
          <Button variant={mic === "rec" ? "outline" : "ghost"} size="icon" aria-label="음성 입력" onClick={() => setMic(mic === "rec" ? "done" : "rec")} className={cn(mic === "rec" && "border-rose-500/50 text-rose-500")}>
            {mic === "rec" ? <Square /> : <Mic />}
          </Button>
          <Button size="icon" aria-label="보내기">
            <ArrowUp />
          </Button>
        </div>
      </div>
    </Card>
  );
}

function Wave() {
  const bars = [6, 12, 18, 10, 22, 14, 8, 16, 20, 9, 13, 7];
  return (
    <span className="flex h-6 items-center gap-[3px]">
      {bars.map((h, i) => (
        <motion.span key={i} className="w-[3px] rounded-full bg-rose-500/70" animate={{ height: [h * 0.4, h, h * 0.6] }} transition={{ repeat: Infinity, repeatType: "mirror", duration: 0.6 + (i % 4) * 0.12 }} />
      ))}
    </span>
  );
}
