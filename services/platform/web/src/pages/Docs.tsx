import { motion } from "framer-motion";
import { AlertTriangle, BookOpen, ChevronRight, FileText, Loader2, RefreshCw, Search, Sparkles } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { callTool } from "@/lib/tools";
import { cn } from "@/lib/utils";

// 문서 — SOP·규정의 현행 판. 목록·절은 /api/docs(대화 서버 /docs_catalog, Qdrant documents 같은 필터),
// 조항 본문은 docs.get_clause, 의미 검색은 docs.search_docs(임베딩 서비스 필요). 범위: 허용 사업장 문서만.
type Doc = { doc_id: string; version: string; status: string; title: string; chunks: number; sections: string[] };
type Hit = { doc_id: string; version: string; title: string; section: string; score: number; text: string; iris: string[] };
type Clause = { doc_id: string; version: string; title: string; clause: string; text: string };

// 검색 조각(500~800자)은 여러 절에 걸칠 수 있다 — 조각 머리의 절은 '시작 절'일 뿐. 조각을 [절] 표시로 나눠
// 질문 낱말이 가장 많이 들어 있는 절을 '관련 절'로 고른다(화면 표시용 — 검색 순위는 도구 그대로).
function bestSection(h: Hit, query: string): { sec: string; all: string[] } {
  const lines = h.text.split("\n").slice(1);
  const segs: { sec: string; text: string }[] = [{ sec: h.section, text: "" }];
  for (const ln of lines) {
    const m = ln.trim().match(/^\[(\d.+)\]$/);
    if (m) segs.push({ sec: m[1], text: "" });
    else segs[segs.length - 1].text += ` ${ln}`;
  }
  const words = query.split(/[\s,.?!·]+/).flatMap((w) => (w.length >= 4 ? [w.slice(0, 2), w.slice(2, 4), w] : w.length >= 2 ? [w] : []));
  const score = (s: { sec: string; text: string }) => words.reduce((n, w) => n + (s.text.includes(w) ? 1 : 0) + (s.sec.includes(w) ? 2 : 0), 0);
  const best = segs.reduce((a, b) => (score(b) > score(a) ? b : a), segs[0]);
  return { sec: best.sec, all: [...new Set(segs.map((s) => s.sec).filter(Boolean))] };
}

const clauseNo = (sec: string) => (sec.match(/^(\d+(?:\.\d+)*)/) ?? [])[1] ?? "";
const family = (id: string) => id.split("-").slice(0, 2).join("-");

export function Docs() {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [err, setErr] = useState<string>();
  const [filter, setFilter] = useState("");
  const [sel, setSel] = useState<{ doc: string; sec: string } | null>(null);
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchErr, setSearchErr] = useState<string>();

  const load = () => {
    setDocs(null);
    setErr(undefined);
    api<{ documents: Doc[] }>("/api/docs")
      .then((r) => {
        setDocs(r.documents);
        if (r.documents[0]) setSel({ doc: r.documents[0].doc_id, sec: r.documents[0].sections[0] ?? "" });
      })
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  };
  useEffect(() => {
    load();
  }, []);

  async function search() {
    if (q.trim().length < 2) return;
    setSearching(true);
    setSearchErr(undefined);
    try {
      const r = await callTool<Hit>("ksx-docs", "search_docs", { query: q.trim(), k: 10 });
      setHits(r.rows ?? []);
    } catch (e) {
      const m = e instanceof Error ? e.message : String(e);
      setSearchErr(/unavailable|embed|연결|Connection/i.test(m) ? `의미 검색에는 임베딩 서비스가 필요합니다 — docker compose --profile ai up -d embed (${m.slice(0, 120)})` : m);
      setHits(null);
    } finally {
      setSearching(false);
    }
  }

  const shown = useMemo(() => {
    const f = filter.trim().toLowerCase();
    return (docs ?? []).filter((d) => !f || d.doc_id.toLowerCase().includes(f) || (d.title ?? "").toLowerCase().includes(f));
  }, [docs, filter]);
  const groups = useMemo(() => [...new Set(shown.map((d) => family(d.doc_id)))], [shown]);
  const doc = docs?.find((d) => d.doc_id === sel?.doc);

  if (err)
    return (
      <Card className="flex items-start gap-3 p-6 text-sm">
        <AlertTriangle className="size-5 shrink-0 text-rose-500" />
        <div className="flex-1">
          <div className="font-semibold">문서 목록을 불러오지 못했습니다</div>
          <div className="mt-1 text-muted-fg">{err}</div>
        </div>
        <Button variant="secondary" size="sm" onClick={load}>
          <RefreshCw /> 다시
        </Button>
      </Card>
    );
  if (!docs)
    return (
      <Card className="flex items-center gap-2 p-6 text-sm text-muted-fg">
        <Loader2 className="size-4 animate-spin" /> 문서 목록을 불러오는 중…
      </Card>
    );

  return (
    <div className="flex flex-col gap-4">
      {/* 의미 검색 */}
      <Card className="p-3">
        <form
          className="flex items-center gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            search();
          }}
        >
          <Sparkles className="ml-2 size-5 text-brand-500" />
          <input value={q} onChange={(e) => setQ(e.target.value)} className="flex-1 bg-transparent text-[15px] outline-none" placeholder="무엇을 찾나요? 말로 검색 (예: 금형 온도가 높을 때 조치, 고객 클레임 처리 기한)" />
          <Button type="submit" size="sm" disabled={searching || q.trim().length < 2}>
            {searching ? <Loader2 className="animate-spin" /> : <Search />} 의미 검색
          </Button>
        </form>
        {searchErr && <div className="mt-2 rounded-lg bg-amber-500/10 px-3 py-2 text-xs text-amber-700 dark:text-amber-300">{searchErr}</div>}
        {hits && (
          <div className="mt-3 grid gap-2 md:grid-cols-2">
            {hits.length === 0 && <div className="text-sm text-muted-fg">맞는 조항이 없습니다.</div>}
            {hits.map((h, i) => {
              const b = bestSection(h, q);
              return (
                <motion.div
                  key={`${h.doc_id}-${h.section}-${i}`}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: i * 0.03 }}
                  onClick={() => setSel({ doc: h.doc_id, sec: b.sec })}
                  className="cursor-pointer rounded-xl border border-border p-3 text-left transition-colors hover:border-brand-500/40 hover:bg-brand-500/5"
                >
                  <div className="flex items-center gap-2 text-xs">
                    <span className="font-mono font-semibold">{h.doc_id}</span>
                    <span className="text-muted-fg">v{h.version}</span>
                    <span className="truncate text-muted-fg">{h.title}</span>
                    <span className="ml-auto tabular-nums text-muted-fg/70">{h.score.toFixed(2)}</span>
                  </div>
                  <div className="mt-1 text-sm font-medium">
                    <span className="text-brand-500">관련 절</span> {b.sec}
                  </div>
                  <div className="mt-1 line-clamp-2 text-xs text-muted-fg">{h.text.split("\n").slice(1).join(" ")}</div>
                  {b.all.length > 1 && (
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {b.all.map((s) => (
                        <button
                          key={s}
                          onClick={(e) => {
                            e.stopPropagation();
                            setSel({ doc: h.doc_id, sec: s });
                          }}
                          className={cn("rounded-md border px-1.5 py-0.5 text-[10px]", s === b.sec ? "border-brand-500/50 text-brand-600 dark:text-brand-400" : "border-border text-muted-fg hover:text-fg")}
                        >
                          {s}
                        </button>
                      ))}
                    </div>
                  )}
                </motion.div>
              );
            })}
          </div>
        )}
      </Card>

      <div className="grid gap-4 xl:grid-cols-[300px_minmax(0,1fr)]">
        {/* 문서 목록 */}
        <Card className="h-fit max-h-[calc(100vh-240px)] overflow-auto p-3">
          <div className="mb-2 flex items-center gap-2 rounded-lg border border-border px-2.5 py-1.5">
            <Search className="size-3.5 text-muted-fg" />
            <input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="번호·제목으로 거르기" className="flex-1 bg-transparent text-sm outline-none" />
          </div>
          <div className="mb-2 px-1 text-[11px] text-muted-fg">현행 판 {docs.length}건 · 허용 사업장</div>
          {groups.map((gname) => (
            <div key={gname} className="mb-2">
              <div className="px-1 pb-1 font-mono text-[10px] font-semibold uppercase tracking-wider text-muted-fg/70">{gname}</div>
              {shown
                .filter((d) => family(d.doc_id) === gname)
                .map((d) => (
                  <button key={d.doc_id} onClick={() => setSel({ doc: d.doc_id, sec: d.sections[0] ?? "" })} className={cn("mb-0.5 w-full rounded-lg px-2.5 py-1.5 text-left", sel?.doc === d.doc_id ? "bg-brand-500/12" : "hover:bg-muted")}>
                    <div className="flex items-center gap-1.5 text-xs">
                      <span className="font-mono">{d.doc_id}</span>
                      <span className="text-muted-fg">v{d.version}</span>
                    </div>
                    <div className="truncate text-sm">{d.title}</div>
                  </button>
                ))}
            </div>
          ))}
        </Card>

        {/* 문서·조항 */}
        {doc ? <DocView doc={doc} sec={sel?.sec ?? ""} onSec={(sec) => setSel({ doc: doc.doc_id, sec })} /> : <Card className="p-6 text-sm text-muted-fg">왼쪽에서 문서를 고르세요.</Card>}
      </div>
    </div>
  );
}

function DocView({ doc, sec, onSec }: { doc: Doc; sec: string; onSec: (s: string) => void }) {
  const [c, setC] = useState<Clause | null>(null);
  const [err, setErr] = useState<string>();
  const no = clauseNo(sec);
  useEffect(() => {
    setC(null);
    setErr(undefined);
    if (!no) return;
    callTool<Clause>("ksx-docs", "get_clause", { doc_id: doc.doc_id, clause: no })
      .then((r) => setC(r.rows?.[0] ?? null))
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, [doc.doc_id, no]);
  return (
    <div className="grid gap-4 lg:grid-cols-[240px_minmax(0,1fr)]">
      <Card className="h-fit">
        <CardHeader>
          <div className="flex items-center gap-2">
            <BookOpen className="size-4 text-brand-500" />
            <span className="font-mono text-sm font-semibold">{doc.doc_id}</span>
            <Badge tone="ok">현행 v{doc.version}</Badge>
          </div>
          <CardTitle className="mt-1">{doc.title}</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="mb-1 text-xs font-semibold text-muted-fg">절 {doc.sections.length}개</div>
          {doc.sections.map((s) => (
            <button key={s} onClick={() => onSec(s)} className={cn("flex w-full items-start gap-1 rounded-lg px-2 py-1.5 text-left text-sm", clauseNo(s) === no ? "bg-brand-500/12 text-fg" : "text-muted-fg hover:bg-muted hover:text-fg")}>
              <ChevronRight className="mt-0.5 size-3.5 shrink-0" />
              <span>{s}</span>
            </button>
          ))}
        </CardContent>
      </Card>
      <motion.div key={`${doc.doc_id}-${no}`} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
        <Card>
          <CardHeader>
            <CardDescription className="flex items-center gap-1.5">
              <FileText className="size-3.5" />
              {doc.doc_id} v{doc.version} · {doc.title}
            </CardDescription>
            <CardTitle className="text-lg">{c?.clause ?? sec}</CardTitle>
          </CardHeader>
          <CardContent>
            {err && <div className="text-sm text-rose-500">{err}</div>}
            {!c && !err && no && <Loader2 className="size-4 animate-spin text-muted-fg" />}
            {!no && <div className="text-sm text-muted-fg">왼쪽에서 절을 고르세요.</div>}
            {c && (
              <>
                <div className="space-y-2 text-[15px] leading-7">
                  {c.text.split("\n").map((ln, i) =>
                    /^\s*[-*] /.test(ln) ? (
                      <div key={i} className="flex gap-2 pl-1">
                        <span className="mt-[11px] size-1.5 shrink-0 rounded-full bg-brand-500" />
                        <span>{ln.replace(/^\s*[-*] /, "")}</span>
                      </div>
                    ) : /^\|/.test(ln) ? (
                      <div key={i} className="overflow-x-auto font-mono text-xs text-muted-fg">
                        {ln}
                      </div>
                    ) : ln.trim() ? (
                      <p key={i}>{ln}</p>
                    ) : null,
                  )}
                </div>
                <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-border pt-3 text-xs text-muted-fg">
                  출처 {c.doc_id} v{c.version} {c.clause}
                  <Link to={`/explore?q=${encodeURIComponent(c.doc_id)}`} className="ml-auto text-brand-500 hover:underline" title="문서 제목으로 질문 연결 — 연결표(sop_links)가 가리키는 개체">
                    지식 탐색에서 연결된 개체 보기 →
                  </Link>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </motion.div>
    </div>
  );
}

