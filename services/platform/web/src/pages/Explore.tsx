import cytoscape from "cytoscape";
import { motion } from "framer-motion";
import { Boxes, ChevronRight, GitFork, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { PreviewBanner } from "@/components/PreviewBanner";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { ENTITY, GENEALOGY, GRAPH } from "@/mock/data";

// 지식 탐색 — 개체 검색 · 명사 카드 · 그래프 이웃 · LOT 계보(설계안 3절). 시안
const KIND = {
  equipment: { color: "#6366f1", label: "설비" },
  process: { color: "#06b6d4", label: "공정" },
  site: { color: "#64748b", label: "공장" },
  order: { color: "#8b5cf6", label: "작업지시" },
  lot: { color: "#10b981", label: "LOT" },
  event: { color: "#f43f5e", label: "추론 사건" },
  doc: { color: "#f59e0b", label: "SOP" },
} as const;

export function Explore() {
  const [tab, setTab] = useState<"graph" | "lot">("graph");
  return (
    <div className="flex flex-col gap-4">
      <PreviewBanner note="그래프는 지식 그래프(Fuseki)·원장에서 사용자 범위 안의 개체만 보입니다." />
      <Card className="flex items-center gap-3 p-3">
        <Search className="ml-2 size-5 text-muted-fg" />
        <input defaultValue="EQ-M03" className="flex-1 bg-transparent text-[15px] outline-none" placeholder="설비·LOT·품목·작업지시·SOP를 검색하세요" />
        <div className="hidden gap-1.5 md:flex">
          {["설비", "LOT", "품목", "작업지시", "SOP"].map((k, i) => (
            <span key={k} className={cn("rounded-full px-2.5 py-1 text-xs", i === 0 ? "bg-brand-500/12 text-brand-600 dark:text-brand-400" : "bg-muted text-muted-fg")}>
              {k}
            </span>
          ))}
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[320px_minmax(0,1fr)]">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-3">
              <span className="flex size-11 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-accent-500 text-white">
                <Boxes className="size-5" />
              </span>
              <div>
                <CardTitle className="font-mono">{ENTITY.id}</CardTitle>
                <CardDescription>{ENTITY.label}</CardDescription>
              </div>
            </div>
            <div className="mt-2 flex gap-1.5">
              <Badge tone="brand">{ENTITY.klassLabel}</Badge>
              <Badge className="font-mono">{ENTITY.klass}</Badge>
            </div>
          </CardHeader>
          <CardContent>
            <dl className="divide-y divide-border text-sm">
              {ENTITY.props.map(([k, v]) => (
                <div key={k} className="flex justify-between gap-3 py-2">
                  <dt className="text-muted-fg">{k}</dt>
                  <dd className="text-right font-medium">{v}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-4 rounded-xl bg-muted/70 p-3 text-xs text-muted-fg">
              <div className="mb-1 font-semibold text-fg">KS X 9101 명사</div>
              설비(Equipment) — 생산 활동에 쓰이는 기계·장치. 공정 단계(ProcessSegment)를 수행하고 작업지시에 배정된다.
            </div>
          </CardContent>
        </Card>

        <Card className="min-w-0">
          <CardHeader className="flex-row items-center justify-between">
            <div className="flex gap-1 rounded-xl bg-muted p-1">
              {[
                ["graph", "그래프 이웃"],
                ["lot", "LOT 계보"],
              ].map(([id, label]) => (
                <button key={id} onClick={() => setTab(id as "graph" | "lot")} className={cn("rounded-lg px-3 py-1.5 text-sm", tab === id ? "bg-card text-fg shadow-sm" : "text-muted-fg")}>
                  {label}
                </button>
              ))}
            </div>
            {tab === "graph" && (
              <div className="hidden flex-wrap gap-2 md:flex">
                {Object.values(KIND).map((k) => (
                  <span key={k.label} className="flex items-center gap-1 text-[11px] text-muted-fg">
                    <span className="size-2 rounded-full" style={{ background: k.color }} />
                    {k.label}
                  </span>
                ))}
              </div>
            )}
          </CardHeader>
          <CardContent>{tab === "graph" ? <Graph /> : <Genealogy />}</CardContent>
        </Card>
      </div>
    </div>
  );
}

function Graph() {
  const ref = useRef<HTMLDivElement>(null);
  const [sel, setSel] = useState<string>("EQ-M03");
  useEffect(() => {
    if (!ref.current) return;
    const dark = document.documentElement.classList.contains("dark");
    const cy = cytoscape({
      container: ref.current,
      elements: [
        ...GRAPH.nodes.map((n) => ({ data: { id: n.id, label: n.label, color: KIND[n.kind as keyof typeof KIND].color, center: n.center ? 1 : 0 } })),
        ...GRAPH.edges.map(([s, t, l], i) => ({ data: { id: `e${i}`, source: s, target: t, label: l } })),
      ],
      style: [
        {
          selector: "node",
          style: {
            "background-color": "data(color)",
            label: "data(label)",
            "text-wrap": "wrap",
            "font-size": 13,
            "font-family": "Pretendard Variable, sans-serif",
            color: dark ? "#e5e9f5" : "#0f172a",
            "text-valign": "bottom",
            "text-margin-y": 6,
            width: 30,
            height: 30,
            "border-width": 3,
            "border-color": dark ? "#070b16" : "#ffffff",
          },
        },
        { selector: "node[center = 1]", style: { width: 50, height: 50, "border-color": "#a5b4fc", "border-width": 4 } },
        {
          selector: "edge",
          style: {
            width: 1.4,
            "line-color": dark ? "rgba(148,163,184,0.35)" : "rgba(100,116,139,0.35)",
            "target-arrow-shape": "triangle",
            "target-arrow-color": dark ? "rgba(148,163,184,0.5)" : "rgba(100,116,139,0.5)",
            "curve-style": "bezier",
            label: "",
            "font-size": 11,
            color: dark ? "#8b95ad" : "#64748b",
            "text-background-color": dark ? "#0b1020" : "#ffffff",
            "text-background-opacity": 0.8,
            "text-background-padding": "2px",
          },
        },
        { selector: ":selected", style: { "border-color": "#22d3ee", "border-width": 4 } },
        { selector: "edge.near", style: { label: "data(label)", "line-color": "#818cf8", "target-arrow-color": "#818cf8", width: 2 } },
      ],
      layout: { name: "preset", padding: 30 },
      wheelSensitivity: 0.2,
    });
    // 가운데 개체 → 1단계 이웃(안쪽 원) → 2단계(바깥 원, 부모 방향으로)
    const root = cy.getElementById("EQ-M03");
    const w = ref.current.clientWidth, h = ref.current.clientHeight;
    const one = root.neighborhood("node");
    root.position({ x: w / 2, y: h / 2 });
    one.forEach((n, i) => {
      const a = (i / one.length) * Math.PI * 2 - Math.PI / 2;
      n.position({ x: w / 2 + Math.cos(a) * 150, y: h / 2 + Math.sin(a) * 130 });
      n.neighborhood("node").difference(one).difference(root).forEach((m, j) => {
        m.position({ x: w / 2 + Math.cos(a + j * 0.25) * 290, y: h / 2 + Math.sin(a + j * 0.25) * 195 });
      });
    });
    cy.fit(undefined, 30);
    if (cy.zoom() > 1.15) cy.zoom(1.15), cy.center(root);
    const near = (id: string) => {
      cy.edges().removeClass("near");
      cy.getElementById(id).connectedEdges().addClass("near");
    };
    near("EQ-M03");
    cy.on("tap", "node", (e) => {
      setSel(e.target.id());
      near(e.target.id());
    });
    return () => cy.destroy();
  }, []);
  const node = GRAPH.nodes.find((n) => n.id === sel);
  return (
    <div className="relative">
      <div ref={ref} className="grid-dots h-[460px] w-full rounded-xl border border-border" />
      {node && (
        <motion.div key={sel} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="glass absolute bottom-3 left-3 rounded-xl px-3 py-2 text-xs">
          <span className="font-mono font-semibold">{node.id}</span>
          <span className="ml-2 text-muted-fg">{KIND[node.kind as keyof typeof KIND].label} · 클릭하면 이 개체로 이동 · 2단계 이웃까지</span>
        </motion.div>
      )}
    </div>
  );
}

type GNode = { id: string; label: string; children?: GNode[] };
function Genealogy() {
  const Row = ({ n, depth }: { n: GNode; depth: number }) => (
    <div>
      <div className="flex items-center gap-2 py-1.5" style={{ paddingLeft: depth * 28 }}>
        {depth > 0 && <ChevronRight className="size-3.5 text-muted-fg" />}
        <span className={cn("rounded-lg border px-2.5 py-1 font-mono text-sm", depth === 0 ? "border-emerald-500/40 bg-emerald-500/10" : depth === 1 ? "border-brand-500/30 bg-brand-500/5" : "border-border")}>{n.id}</span>
        <span className="text-xs text-muted-fg">{n.label}</span>
      </div>
      {n.children?.map((c) => <Row key={c.id} n={c} depth={depth + 1} />)}
    </div>
  );
  return (
    <div>
      <div className="mb-3 flex items-center gap-2 text-sm text-muted-fg">
        <GitFork className="size-4" /> 역방향 계보(완제품 → 원자재) · 순방향(원자재 → 영향 LOT·수주)으로 바꿀 수 있음
      </div>
      <Row n={GENEALOGY} depth={0} />
    </div>
  );
}
