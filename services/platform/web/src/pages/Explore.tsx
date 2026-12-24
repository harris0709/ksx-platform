import cytoscape from "cytoscape";
import { motion } from "framer-motion";
import { AlertTriangle, ArrowDown, ArrowUp, BookOpen, Boxes, FileText, GitFork, Loader2, Maximize2, Minimize2, Scan, Search, Sparkles, Wrench } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { callTool } from "@/lib/tools";
import { cn } from "@/lib/utils";

// 지식 탐색 — 검색어를 ontology.ground_question으로 원장 개체·KS X 9101 관계·SOP·추론 사건·정제 결정에 연결(부분 그래프),
// 고른 개체의 명사 카드(get_noun_card), LOT이면 계보(get_lot_genealogy)·영향 수주(find_affected_orders). 범위는 토큰에서(도구가 적용).
type Ent = { label: string; ko?: string; id: string; name?: string; via?: string; direct?: boolean };
type Rel = { from: string; rel: string; to: string };
type Ground = {
  entities: Ent[];
  relations: Rel[];
  records: { at: string; label: string; ko?: string; n: number }[];
  documents: { doc_id: string; version?: string; title: string; why?: string[] }[];
  inferred_events: { rule_id: string; event: string; events: number; why?: string; basis?: string[] }[];
  cleansing: { rule_id: string; noun: string; action: string; finding?: string; decision?: string }[];
  codes: { name: string; group: string; code: string }[];
};
type Card_ = { noun: string; ko: string; clause?: string; area?: string; definition?: string; identity?: string[]; attributes?: { en: string; ko: string; type?: string }[]; references?: { attr: string; target: string }[]; codes?: { attr: string; group: string }[] };
type Gen = { lotID: string; itemID?: string; direction: "up" | "down"; level: number; from: string };

const key = (e: Ent) => `${e.label}:${e.id}`;
const PALETTE = ["#6366f1", "#06b6d4", "#10b981", "#f59e0b", "#8b5cf6", "#ec4899", "#64748b", "#f43f5e", "#14b8a6", "#a855f7"];
const EXAMPLES = ["다이캐스팅 공정", "포장 SOP", "설비 고장", "LOT 계보"];

export function Explore() {
  const [params] = useSearchParams();
  const [q, setQ] = useState("");
  const [lotInput, setLotInput] = useState("");
  const [lot, setLot] = useState("");
  const [g, setG] = useState<Ground | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string>();
  const [sel, setSel] = useState<string>("");
  const [tab, setTab] = useState<"graph" | "lot">("graph");
  const [via, setVia] = useState<string>("");             // 문서 번호로 찾으면 그 문서 제목으로 바꿔 찾았다는 표시
  const [wide, setWide] = useState(false);                // 그래프 넓게 — 목록·카드를 아래로 내림

  async function search(text: string) {
    text = text.trim();
    if (!text) return;
    setQ(text);
    setBusy(true);
    setErr(undefined);
    try {
      // 문서 번호(SOP-DC-001)는 개체가 아니다 — 질문 연결은 문서를 제목 낱말로 고르고, 고른 문서가 가리키는 개체를 더한다(A3)
      let question = text;
      setVia("");
      if (/^[A-Z]{2,5}-[A-Z]{2,4}-\d{3}$/.test(text)) {
        const d = (await api<{ documents: { doc_id: string; title: string }[] }>("/api/docs").catch(() => ({ documents: [] }))).documents.find((x) => x.doc_id === text);
        if (d) {
          question = d.title;
          setVia(`문서 ${d.doc_id} 「${d.title}」의 제목으로 찾았습니다 — 그 문서가 연결표(sop_links)로 가리키는 개체가 함께 나옵니다`);
        }
      }
      const r = await callTool<Ground>("ksx-ontology", "ground_question", { question });
      const row = r.rows?.[0] ?? null;
      setG(row);
      const first = row?.entities.find((e) => e.direct) ?? row?.entities[0];
      setSel(first ? key(first) : "");
      const lotHit = row?.entities.find((e) => e.label === "Lot" && e.direct);
      setLot(lotHit?.id ?? "");
      setLotInput(lotHit?.id ?? "");
      setTab(lotHit ? "lot" : "graph");
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setG(null);
    } finally {
      setBusy(false);
    }
  }

  // 다른 화면(추론 사건 등)에서 /explore?q=개체 로 넘어오면 바로 찾는다
  useEffect(() => {
    const x = params.get("q");
    if (x) search(x);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  const ents = useMemo(() => [...(g?.entities ?? [])].sort((a, b) => Number(!!b.direct) - Number(!!a.direct)), [g]);
  const cur = ents.find((e) => key(e) === sel);
  const labels = useMemo(() => [...new Set(ents.map((e) => e.label))], [ents]);
  const color = (l: string) => PALETTE[labels.indexOf(l) % PALETTE.length];

  return (
    <div className="flex flex-col gap-4">
      <Card className="p-3">
        <form
          className="flex items-center gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            search(q);
          }}
        >
          <Search className="ml-2 size-5 text-muted-fg" />
          <input value={q} onChange={(e) => setQ(e.target.value)} className="flex-1 bg-transparent text-[15px] outline-none" placeholder="설비·LOT·품목·작업지시·공정 코드나 말로 검색 (예: 설비 코드, '다이캐스팅 공정')" />
          <Button type="submit" size="sm" disabled={busy || !q.trim()}>
            {busy ? <Loader2 className="animate-spin" /> : <Search />} 찾기
          </Button>
        </form>
        {!g && !busy && (
          <div className="mt-2 flex flex-wrap gap-1.5 pl-10">
            {EXAMPLES.map((x) => (
              <button key={x} onClick={() => search(x)} className="rounded-full bg-muted px-2.5 py-1 text-xs text-muted-fg hover:text-fg">
                {x}
              </button>
            ))}
          </div>
        )}
      </Card>

      {err && (
        <Card className="flex items-start gap-2 p-4 text-sm text-rose-600 dark:text-rose-400">
          <AlertTriangle className="mt-0.5 size-4" /> {err}
        </Card>
      )}
      {via && <div className="rounded-lg bg-brand-500/10 px-3 py-2 text-xs text-brand-600 dark:text-brand-400">{via}</div>}
      {g && !ents.length && (
        <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_360px]">
          <Card className="p-6 text-sm text-muted-fg">내 범위에서 연결된 개체가 없습니다. 설비·LOT·품목 코드나 업무 말(예: 다이캐스팅 공정)로 다시 찾아 보세요.</Card>
          <Linked g={g} />
        </div>
      )}

      {g && ents.length > 0 && (
        <div className={cn("grid gap-4", wide ? "xl:grid-cols-2" : "xl:grid-cols-[240px_minmax(0,1fr)_300px]")}>
          <Card className={cn("h-fit max-h-[calc(100vh-220px)] overflow-auto p-3", wide && "order-2")}>
            <div className="mb-2 px-1 text-xs font-semibold text-muted-fg">개체 {ents.length}개 · 검색어가 가리킨 것 먼저</div>
            {ents.map((e) => (
              <button
                key={key(e)}
                onClick={() => {
                  setSel(key(e));
                  if (e.label === "Lot") {
                    setLot(e.id);
                    setLotInput(e.id);
                  }
                }} className={cn("mb-0.5 flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm", sel === key(e) ? "bg-brand-500/12" : "hover:bg-muted")}>
                <span className="size-2 shrink-0 rounded-full" style={{ background: color(e.label) }} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-mono text-xs">{e.id}</span>
                  <span className="block truncate text-[11px] text-muted-fg">
                    {e.ko || e.label}
                    {e.name && ` · ${e.name}`}
                  </span>
                </span>
                {e.direct && (
                  <Badge tone="brand" className="text-[10px]">
                    검색
                  </Badge>
                )}
              </button>
            ))}
          </Card>

          <Card className={cn("min-w-0", wide && "order-1 xl:col-span-2")}>
            <CardHeader className="flex-row items-center justify-between gap-2">
              <div className="flex gap-1 rounded-xl bg-muted p-1">
                {(
                  [
                    ["graph", "관계 그래프"],
                    ["lot", "LOT 계보"],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    onClick={() => {
                      setTab(id);
                      if (id === "lot" && cur?.label === "Lot") {
                        setLot(cur.id);
                        setLotInput(cur.id);
                      }
                    }}
                    className={cn("rounded-lg px-3 py-1.5 text-sm disabled:opacity-40", tab === id ? "bg-card text-fg shadow-sm" : "text-muted-fg")}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <Button variant="ghost" size="sm" className="order-last shrink-0" onClick={() => setWide(!wide)} title={wide ? "원래 크기" : "그래프를 넓게"}>
                {wide ? <Minimize2 /> : <Maximize2 />} {wide ? "원래대로" : "넓게"}
              </Button>
              <div className="hidden max-w-[55%] flex-1 flex-wrap justify-end gap-2 md:flex">
                {labels.slice(0, 8).map((l) => (
                  <span key={l} className="flex items-center gap-1 text-[11px] text-muted-fg">
                    <span className="size-2 rounded-full" style={{ background: color(l) }} />
                    {ents.find((e) => e.label === l)?.ko || l}
                  </span>
                ))}
              </div>
            </CardHeader>
            <CardContent>
              {tab === "lot" ? (
                <div className="flex flex-col gap-4">
                  <form
                    className="flex items-center gap-2"
                    onSubmit={(e) => {
                      e.preventDefault();
                      setLot(lotInput.trim());
                    }}
                  >
                    <input value={lotInput} onChange={(e) => setLotInput(e.target.value)} placeholder="LOT ID를 넣으세요 (목록의 로트를 고르거나, 추론 사건 화면의 대상 LOT)" className="flex-1 rounded-lg border border-border bg-transparent px-3 py-1.5 font-mono text-sm outline-none focus:border-brand-500/50" />
                    <Button type="submit" size="sm" variant="secondary" disabled={!lotInput.trim()}>
                      <GitFork /> 계보 보기
                    </Button>
                  </form>
                  {lot ? <Genealogy lot={lot} /> : <div className="text-sm text-muted-fg">검색 결과에 로트가 있으면 목록에서 고르세요. 로트 ID를 모르면 추론 사건 화면에서 대상 LOT을 누르면 여기로 옵니다.</div>}
                </div>
              ) : (
                <Graph g={g} ents={ents} sel={sel} wide={wide} onSel={(k) => {
                  setSel(k);
                  if (k.startsWith("Lot:")) {
                    setLot(k.slice(4));
                    setLotInput(k.slice(4));
                  }
                }} color={color} />
              )}
            </CardContent>
          </Card>

          <div className={cn("flex min-w-0 flex-col gap-4", wide && "order-3")}>
            {cur && <NounCard ent={cur} />}
            <Linked g={g} />
          </div>
        </div>
      )}
    </div>
  );
}

function Graph({ g, ents, sel, wide, onSel, color }: { g: Ground; ents: Ent[]; sel: string; wide: boolean; onSel: (k: string) => void; color: (l: string) => string }) {
  const ref = useRef<HTMLDivElement>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);
  useEffect(() => {
    if (!ref.current) return;
    const dark = document.documentElement.classList.contains("dark");
    const shown = new Set(ents.slice(0, 80).map(key));
    const rels = g.relations.filter((r) => shown.has(r.from) && shown.has(r.to));
    const cy = cytoscape({
      container: ref.current,
      elements: [
        ...ents.slice(0, 80).map((e) => ({ data: { id: key(e), label: `${e.id}${e.name ? `\n${e.name}` : ""}`, color: color(e.label), direct: e.direct ? 1 : 0 } })),
        ...rels.map((r, i) => ({ data: { id: `e${i}`, source: r.from, target: r.to, label: r.rel } })),
      ],
      style: [
        {
          selector: "node",
          style: {
            "background-color": "data(color)",
            label: "data(label)",
            "text-wrap": "wrap",
            "text-max-width": "110px",
            "font-size": 11,
            "font-family": "Pretendard Variable, sans-serif",
            color: dark ? "#e5e9f5" : "#0f172a",
            "text-valign": "bottom",
            "text-margin-y": 5,
            width: 22,
            height: 22,
            "border-width": 3,
            "border-color": dark ? "#070b16" : "#ffffff",
          },
        },
        { selector: "node[direct = 1]", style: { width: 32, height: 32, "border-color": "#a5b4fc" } },
        {
          selector: "edge",
          style: {
            width: 1.3,
            "line-color": dark ? "rgba(148,163,184,0.3)" : "rgba(100,116,139,0.3)",
            "target-arrow-shape": "triangle",
            "target-arrow-color": dark ? "rgba(148,163,184,0.45)" : "rgba(100,116,139,0.45)",
            "curve-style": "bezier",
            "font-size": 10,
            color: dark ? "#c7d2fe" : "#4338ca",
            "text-background-color": dark ? "#0b1020" : "#ffffff",
            "text-background-opacity": 0.85,
            "text-background-padding": "2px",
          },
        },
        { selector: "edge.near", style: { label: "data(label)", "line-color": "#818cf8", "target-arrow-color": "#818cf8", width: 2 } },
        { selector: "node.sel", style: { "border-color": "#22d3ee", "border-width": 4, width: 38, height: 38 } },
      ],
      // 개체가 적으면 검색 개체를 위에 둔 나무 모양, 많으면 힘 배치(겹치지 않게)
      layout: (ents.length <= 12
        ? { name: "breadthfirst", roots: ents.filter((e) => e.direct).map((e) => `[id = "${key(e)}"]`).join(",") || undefined, directed: false, spacingFactor: 1.15, padding: 40, animate: false }
        : { name: "cose", animate: false, padding: 30, nodeRepulsion: () => 60000, idealEdgeLength: () => 90, nodeOverlap: 40, gravity: 0.4, numIter: 2000, randomize: true }) as cytoscape.LayoutOptions,
      wheelSensitivity: 0.2,
      maxZoom: 2.5,
    });
    if (cy.zoom() > 1) {
      cy.zoom(1);                                         // 개체가 적을 때 글자가 너무 커지지 않게
      cy.center();
    }
    cy.on("tap", "node", (e) => onSel(e.target.id()));
    cyRef.current = cy;
    const ro = new ResizeObserver(() => cy.resize());          // 넓게·창 크기 바뀌면 다시 맞춤
    ro.observe(ref.current);

    return () => {
      ro.disconnect();
      cy.destroy();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [g]);
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    const t = setTimeout(() => {
      cy.resize();
      cy.fit(undefined, 30);
      if (cy.zoom() > 1.2) (cy.zoom(1.2), cy.center());
    }, 60);
    return () => clearTimeout(t);
  }, [wide]);
  const fit = () => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.fit(undefined, 30);
    if (cy.zoom() > 1.2) (cy.zoom(1.2), cy.center());
  };
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.nodes().removeClass("sel");
    cy.edges().removeClass("near");
    const n = cy.getElementById(sel);
    n.addClass("sel");
    n.connectedEdges().addClass("near");
  }, [sel, g]);
  return (
    <div>
      <div className="relative">
        <div ref={ref} className={cn("grid-dots w-full rounded-xl border border-border", wide ? "h-[calc(100vh-200px)] min-h-[640px]" : "h-[calc(100vh-260px)] min-h-[600px]")} />
        <Button variant="secondary" size="sm" className="absolute right-3 top-3" onClick={fit} title="전체가 보이게 맞춤">
          <Scan /> 맞춤
        </Button>
      </div>
      <div className="mt-2 text-xs text-muted-fg">
        노드를 누르면 그 개체의 명사 카드와 연결 관계를 봅니다 · 휠로 확대·축소, 끌어서 이동 · 관계 {g.relations.length}개{ents.length > 80 && " · 개체가 많아 처음 80개만 그림"}
      </div>
    </div>
  );
}

const cardCache = new Map<string, Card_>();
function NounCard({ ent }: { ent: Ent }) {
  const [c, setC] = useState<Card_ | null>(cardCache.get(ent.label) ?? null);
  const [err, setErr] = useState<string>();
  useEffect(() => {
    setErr(undefined);
    const hit = cardCache.get(ent.label);
    if (hit) {
      setC(hit);
      return;
    }
    setC(null);
    callTool<Card_>("ksx-ontology", "get_noun_card", { noun: ent.label })
      .then((r) => {
        const x = r.rows?.[0];
        if (x) cardCache.set(ent.label, x);
        setC(x ?? null);
      })
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, [ent.label]);
  return (
    <motion.div key={key(ent)} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }}>
      <Card>
        <CardHeader>
          <div className="flex items-center gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-accent-500 text-white">
              <Boxes className="size-5" />
            </span>
            <div className="min-w-0">
              <CardTitle className="truncate font-mono">{ent.id}</CardTitle>
              <CardDescription className="truncate">{ent.name || ent.ko || ent.label}</CardDescription>
            </div>
          </div>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <Badge tone="brand">
              {ent.ko || ent.label} ({ent.label})
            </Badge>
            {c?.clause && <Badge>KS X 9101 {c.clause}</Badge>}
            {ent.via && <Badge>{ent.via}</Badge>}
          </div>
        </CardHeader>
        <CardContent className="text-sm">
          {err && <div className="text-xs text-rose-500">{err}</div>}
          {!c && !err && <Loader2 className="size-4 animate-spin text-muted-fg" />}
          {c && (
            <div className="flex flex-col gap-3">
              {c.definition && <p className="rounded-xl bg-muted/70 p-3 text-xs text-muted-fg">{c.definition}</p>}
              {!!c.attributes?.length && (
                <div>
                  <div className="mb-1 text-xs font-semibold text-muted-fg">속성 {c.attributes.length}개 (식별 속성 강조)</div>
                  <div className="flex flex-wrap gap-1">
                    {c.attributes.slice(0, 16).map((a) => (
                      <span key={a.en} title={`${a.en} · ${a.type ?? ""}`} className={cn("rounded-md border px-1.5 py-0.5 text-[11px]", c.identity?.includes(a.en) ? "border-brand-500/40 text-brand-600 dark:text-brand-400" : "border-border text-muted-fg")}>
                        {a.ko}
                      </span>
                    ))}
                    {c.attributes.length > 16 && <span className="text-[11px] text-muted-fg">외 {c.attributes.length - 16}</span>}
                  </div>
                </div>
              )}
              {!!c.references?.length && (
                <div>
                  <div className="mb-1 text-xs font-semibold text-muted-fg">참조 명사</div>
                  <div className="flex flex-wrap gap-1">
                    {[...new Set(c.references.map((r) => r.target))].map((t) => (
                      <Badge key={t} className="text-[11px]">
                        {t}
                      </Badge>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>
    </motion.div>
  );
}

function Linked({ g }: { g: Ground }) {
  const blocks = [
    { icon: Sparkles, title: "추론 사건", items: (g.inferred_events ?? []).map((e) => `${e.rule_id} ${e.event} · ${e.events}건${e.basis?.length ? ` · 근거 ${e.basis.slice(0, 2).join(", ")}` : ""}`) },
    { icon: BookOpen, title: "SOP", items: (g.documents ?? []).map((d) => `${d.doc_id}${d.version ? ` v${d.version}` : ""} 「${d.title}」`) },
    { icon: Wrench, title: "정제 결정(S3)", items: (g.cleansing ?? []).map((c) => `${c.rule_id} ${c.noun} · ${c.action}${c.decision ? ` → ${c.decision}` : ""}`) },
    { icon: FileText, title: "기록 건수", items: (g.records ?? []).slice(0, 10).map((r) => `${r.at} ← ${r.ko || r.label} ${Number(r.n).toLocaleString("ko-KR")}건`) },
  ].filter((b) => b.items.length);
  if (!blocks.length) return null;
  return (
    <Card>
      <CardContent className="flex flex-col gap-3 p-4">
        {blocks.map((b) => (
          <div key={b.title}>
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-muted-fg">
              <b.icon className="size-3.5 text-brand-500" /> {b.title}
            </div>
            {b.items.slice(0, 6).map((x, i) => (
              <div key={i} className="mb-1 rounded-lg bg-muted/50 px-2.5 py-1.5 text-xs">
                {x}
              </div>
            ))}
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

function Genealogy({ lot }: { lot: string }) {
  const [rows, setRows] = useState<Gen[] | null>(null);
  const [orders, setOrders] = useState<Record<string, unknown>[]>([]);
  const [err, setErr] = useState<string>();
  useEffect(() => {
    setRows(null);
    setErr(undefined);
    Promise.all([
      callTool<Gen>("ksx-ontology", "get_lot_genealogy", { lotID: lot, direction: "both", depth: 5 }),
      callTool("ksx-ontology", "find_affected_orders", { lotID: lot }).catch(() => ({ rows: [] as Record<string, unknown>[] })),
    ])
      .then(([g, o]) => {
        setRows(g.rows ?? []);
        setOrders((o.rows as Record<string, unknown>[]) ?? []);
      })
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, [lot]);
  if (err) return <div className="text-sm text-rose-500">{err}</div>;
  if (!rows) return <Loader2 className="size-4 animate-spin text-muted-fg" />;
  const tree = (dir: "up" | "down", parent: string, depth: number, seen: Set<string>): React.JSX.Element[] =>
    rows
      .filter((r) => r.direction === dir && r.from === parent && !seen.has(r.lotID))
      .map((r) => (
        <div key={`${dir}-${parent}-${r.lotID}`}>
          <div className="flex items-center gap-2 py-1" style={{ paddingLeft: depth * 24 }}>
            {dir === "up" ? <ArrowUp className="size-3.5 text-amber-500" /> : <ArrowDown className="size-3.5 text-emerald-500" />}
            <span className={cn("rounded-lg border px-2 py-0.5 font-mono text-sm", dir === "up" ? "border-amber-500/30 bg-amber-500/5" : "border-emerald-500/30 bg-emerald-500/5")}>{r.lotID}</span>
            {r.itemID && <span className="text-xs text-muted-fg">{r.itemID}</span>}
          </div>
          {depth < 8 && tree(dir, r.lotID, depth + 1, new Set([...seen, r.lotID]))}
        </div>
      ));
  const up = tree("up", lot, 1, new Set([lot]));
  const down = tree("down", lot, 1, new Set([lot]));
  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center gap-2 text-sm text-muted-fg">
        <GitFork className="size-4" /> 위 = 투입된 LOT(원자재 쪽) · 아래 = 이 LOT이 투입된 LOT(완제품 쪽) · 범위 밖 공장의 LOT은 보이지 않음
      </div>
      <div>
        <div className="mb-1 text-xs font-semibold text-muted-fg">투입 LOT(역방향)</div>
        {up.length ? up : <div className="text-xs text-muted-fg">없음</div>}
      </div>
      <div className="w-fit rounded-xl border border-brand-500/40 bg-brand-500/10 px-3 py-1.5 font-mono text-sm font-semibold">{lot}</div>
      <div>
        <div className="mb-1 text-xs font-semibold text-muted-fg">이 LOT이 쓰인 LOT(순방향)</div>
        {down.length ? down : <div className="text-xs text-muted-fg">없음</div>}
      </div>
      {orders.length > 0 && (
        <div>
          <div className="mb-1 text-xs font-semibold text-muted-fg">영향받는 수주(R-010) — 이 LOT의 생산실적이 이어진 수주 라인</div>
          <div className="flex flex-wrap gap-1.5">
            {Object.values(
              orders.reduce<Record<string, { so: string; cust: string; n: number }>>((m, o) => {
                const so = `${o.salesDocumentNumber ?? ""}${o.salesDocumentSequence != null ? `-${o.salesDocumentSequence}` : ""}`;
                (m[so] ??= { so, cust: String(o.customerID ?? ""), n: 0 }).n += 1;
                return m;
              }, {}),
            )
              .slice(0, 20)
              .map((x) => (
                <Badge key={x.so} className="font-mono" title={`생산실적 ${x.n}건이 이 수주 라인으로 이어짐`}>
                  수주 {x.so}
                  {x.cust && ` · 고객 ${x.cust}`} · 실적 {x.n}건
                </Badge>
              ))}
          </div>
        </div>
      )}
    </div>
  );
}
