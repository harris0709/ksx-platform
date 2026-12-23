import { motion } from "framer-motion";
import { AlertTriangle, ArrowDown, ArrowUp, Loader2, RefreshCw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Chart } from "@/components/charts/Chart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { callTool } from "@/lib/tools";
import { cn } from "@/lib/utils";

// 추론 사건 — ontology.find_inferred_events(S7 규칙 추론 결과, 결정 #69·#103). 종류·일자별 · 목록 · 판단 값·근거 · 원인 사슬
// 사건마다 속성이 다르다(LOT·설비·수주…) — 화면은 속성 이름을 고정하지 않고 받은 그대로 보여 준다(원칙 G1).
type Ev = Record<string, unknown> & { rule_id: string; event: string };
const PALETTE = ["#f43f5e", "#f59e0b", "#6366f1", "#06b6d4", "#10b981", "#8b5cf6", "#ec4899", "#64748b"];
const SUBJECT_KEYS = ["equipment", "lot", "parameter", "production_order", "sales_order_line", "item", "operation", "warehouse", "transaction", "production_performance"];
const LINK_KEYS = ["upstream", "downstream", "outcome"];
const DATE_RE = /^(\d{4}-\d{2}-\d{2})/;

const fmt = (v: unknown): string => (v === null || v === undefined ? "" : Array.isArray(v) ? v.map(fmt).join(", ") : typeof v === "object" ? JSON.stringify(v) : String(v));
const subjectOf = (e: Ev) => fmt(SUBJECT_KEYS.map((k) => e[k]).find((v) => v !== undefined && v !== ""));
const dateOf = (e: Ev) => {
  for (const [k, v] of Object.entries(e)) {
    if (LINK_KEYS.includes(k)) continue;
    const m = typeof v === "string" ? v.match(DATE_RE) : null;
    if (m) return m[1];
  }
  return "";
};

export function Events() {
  const [rows, setRows] = useState<Ev[] | null>(null);
  const [err, setErr] = useState<string>();
  const [kind, setKind] = useState<string>("");
  const [sel, setSel] = useState<number>(0);
  const [truncated, setTruncated] = useState(false);

  const load = () => {
    setRows(null);
    setErr(undefined);
    callTool<Ev>("ksx-ontology", "find_inferred_events", { limit: 500 })
      .then((r) => {
        setRows(r.rows ?? []);
        setTruncated(!!r.truncated);
      })
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  };
  useEffect(() => {
    load();
  }, []);

  const kinds = useMemo(() => {
    const m = new Map<string, number>();
    (rows ?? []).forEach((r) => m.set(r.event, (m.get(r.event) ?? 0) + 1));
    return [...m.entries()].sort((a, b) => b[1] - a[1]).map(([label, count], i) => ({ label, count, color: PALETTE[i % PALETTE.length] }));
  }, [rows]);
  const color = (k: string) => kinds.find((x) => x.label === k)?.color ?? "#64748b";
  const list = useMemo(() => (rows ?? []).filter((r) => !kind || r.event === kind).sort((a, b) => dateOf(b).localeCompare(dateOf(a))), [rows, kind]);
  const days = useMemo(() => [...new Set((rows ?? []).map(dateOf).filter(Boolean))].sort().slice(-31), [rows]);
  const ev = list[sel];

  if (err)
    return (
      <Card className="flex items-start gap-3 p-6 text-sm">
        <AlertTriangle className="size-5 shrink-0 text-rose-500" />
        <div className="flex-1">
          <div className="font-semibold">추론 사건을 불러오지 못했습니다</div>
          <div className="mt-1 text-muted-fg">{err}</div>
        </div>
        <Button variant="secondary" size="sm" onClick={load}>
          <RefreshCw /> 다시
        </Button>
      </Card>
    );
  if (!rows)
    return (
      <Card className="flex items-center gap-2 p-6 text-sm text-muted-fg">
        <Loader2 className="size-4 animate-spin" /> 추론 사건을 불러오는 중… (지식 그래프 조회)
      </Card>
    );

  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {kinds.slice(0, 8).map((k, i) => (
          <motion.button key={k.label} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.04 }} onClick={() => (setKind(kind === k.label ? "" : k.label), setSel(0))} className="text-left">
            <Card className={cn("relative overflow-hidden p-4 transition-all hover:-translate-y-0.5", kind === k.label && "ring-2 ring-brand-500/50")}>
              <span className="absolute inset-y-0 left-0 w-1" style={{ background: k.color }} />
              <div className="truncate text-xs text-muted-fg">{k.label}</div>
              <div className="mt-1 text-2xl font-bold tabular-nums">
                {k.count}
                <span className="ml-1 text-xs font-normal text-muted-fg">건</span>
              </div>
            </Card>
          </motion.button>
        ))}
        {kinds.length === 0 && <Card className="p-4 text-sm text-muted-fg sm:col-span-4">내 범위에 추론 사건이 없습니다.</Card>}
      </div>

      {days.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>일자별 사건</CardTitle>
            <CardDescription>
              최근 {days.length}일(사건이 있는 날) · {kind || "전체 종류"}
              {truncated && " · 일부만 조회됨"}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Chart
              height={220}
              option={{
                legend: { top: 0, right: 0, textStyle: { color: "#8b95ad" }, itemWidth: 10, itemHeight: 10, type: "scroll" },
                xAxis: { type: "category", data: days.map((d) => d.slice(5)), axisTick: { show: false } },
                yAxis: { type: "value", minInterval: 1, splitLine: { lineStyle: { color: "rgba(148,163,184,0.15)" } } },
                series: kinds
                  .filter((k) => !kind || k.label === kind)
                  .map((k) => ({ name: k.label, type: "bar", stack: "a", barMaxWidth: 22, data: days.map((d) => rows.filter((r) => r.event === k.label && dateOf(r) === d).length), itemStyle: { color: k.color, borderRadius: 3 } })),
              }}
            />
          </CardContent>
        </Card>
      )}

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Card className="min-w-0">
          <CardHeader className="flex-row items-center justify-between">
            <CardTitle>사건 목록 · {list.length}건</CardTitle>
            <Button variant="ghost" size="sm" onClick={load}>
              <RefreshCw /> 새로고침
            </Button>
          </CardHeader>
          <CardContent className="max-h-[560px] overflow-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-fg">
                  <th className="sticky top-0 bg-card pb-2 font-medium">일자</th>
                  <th className="sticky top-0 bg-card pb-2 font-medium">종류</th>
                  <th className="sticky top-0 bg-card pb-2 font-medium">대상</th>
                  <th className="sticky top-0 bg-card pb-2 font-medium">규칙</th>
                  <th className="sticky top-0 bg-card pb-2 font-medium">연결</th>
                </tr>
              </thead>
              <tbody>
                {list.map((e, i) => (
                  <tr key={i} onClick={() => setSel(i)} className={cn("cursor-pointer border-b border-border/60 transition-colors", sel === i ? "bg-brand-500/8" : "hover:bg-muted/60")}>
                    <td className="py-2.5 pr-2 tabular-nums text-muted-fg">{dateOf(e)}</td>
                    <td className="py-2.5 pr-2">
                      <span className="mr-1.5 inline-block size-2 rounded-full" style={{ background: color(e.event) }} />
                      {e.event}
                    </td>
                    <td className="max-w-44 truncate py-2.5 pr-2 font-mono text-xs">
                      {subjectOf(e) && (
                        <Link to={`/explore?q=${encodeURIComponent(String(e.lot ?? subjectOf(e)))}`} onClick={(ev) => ev.stopPropagation()} className="hover:text-brand-500 hover:underline" title="지식 탐색에서 보기">
                          {subjectOf(e)}
                        </Link>
                      )}
                    </td>
                    <td className="py-2.5 pr-2 font-mono text-xs text-muted-fg">{e.rule_id}</td>
                    <td className="py-2.5 text-xs text-muted-fg">{LINK_KEYS.some((k) => e[k]) ? "●" : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>

        {ev && (
          <motion.div key={`${kind}-${sel}`} initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }}>
            <Card>
              <CardHeader>
                <div className="flex items-center gap-2">
                  <Badge className="text-white" style={{ background: color(ev.event) }}>
                    {ev.event}
                  </Badge>
                  <span className="font-mono text-xs text-muted-fg">{ev.rule_id}</span>
                </div>
                <CardTitle className="mt-1 break-all font-mono">{subjectOf(ev) || "—"}</CardTitle>
                <CardDescription>{dateOf(ev)}</CardDescription>
              </CardHeader>
              <CardContent className="flex flex-col gap-4">
                <dl className="divide-y divide-border rounded-xl bg-muted/50 px-3 text-sm">
                  {Object.entries(ev)
                    .filter(([k]) => !["rule_id", "event", ...LINK_KEYS, "causes", "recorded_defects"].includes(k))
                    .map(([k, v]) => (
                      <div key={k} className="flex justify-between gap-3 py-2">
                        <dt className="shrink-0 text-muted-fg">{k}</dt>
                        <dd className="break-all text-right font-medium">{fmt(v)}</dd>
                      </div>
                    ))}
                </dl>
                {Array.isArray(ev.causes) && ev.causes.length > 0 && <Block title="원인 근거(규칙이 이은 값)" items={(ev.causes as unknown[]).map(fmt)} />}
                {Array.isArray(ev.recorded_defects) && ev.recorded_defects.length > 0 && <Block title="기록된 불량" items={(ev.recorded_defects as unknown[]).map(fmt)} />}
                {LINK_KEYS.some((k) => ev[k]) && (
                  <div>
                    <div className="mb-2 text-xs font-semibold text-muted-fg">사건 연결 — 원인 후보(확정 원인 아님)와 결과</div>
                    {(["upstream", "outcome", "downstream"] as const).map((k) =>
                      ev[k] ? (
                        <div key={k} className="mb-2">
                          <div className="mb-1 flex items-center gap-1 text-[11px] text-muted-fg">
                            {k === "upstream" ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />}
                            {k === "upstream" ? "원인 쪽" : k === "outcome" ? "실제 결과" : "결과 쪽"}
                          </div>
                          {(ev[k] as unknown[]).map((x, i) => (
                            <div key={i} className="mb-1 rounded-lg border border-border px-3 py-1.5 text-xs">
                              {fmt(x)}
                            </div>
                          ))}
                        </div>
                      ) : null,
                    )}
                  </div>
                )}
              </CardContent>
            </Card>
          </motion.div>
        )}
      </div>
    </div>
  );
}

function Block({ title, items }: { title: string; items: string[] }) {
  return (
    <div>
      <div className="mb-1 text-xs font-semibold text-muted-fg">{title}</div>
      {items.slice(0, 10).map((x, i) => (
        <div key={i} className="mb-1 break-all rounded-lg bg-muted/50 px-3 py-1.5 font-mono text-[11px]">
          {x}
        </div>
      ))}
    </div>
  );
}
