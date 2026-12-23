import { motion } from "framer-motion";
import { AlertTriangle, Loader2, RefreshCw, Sigma } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Chart } from "@/components/charts/Chart";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { callTool } from "@/lib/tools";
import { cn } from "@/lib/utils";

// KPI — kpi.get_kpi(산식은 S1 KPI 정의서, 데이터는 원장 + 내 범위). 카탈로그는 /api/kpis.
// 목표값 편집은 관리 › 데이터 표준화(P4), 분석 보고서는 P6.
type Row = { period: string; dim: string; value: number | null; num?: number | null; den?: number | null; note?: string };
type Prov = { name?: string; unit?: string; formula?: string; definition?: string; as_of?: string; columns?: Record<string, string> };
type K = { id: string; name: string; rows?: Row[]; prov?: Prov; err?: string };
const TOTALS = ["전체", "합계", "5 합계", "실패비용 합계"];

const totals = (rows: Row[] = []) => {
  const by = new Map<string, number | null>();
  for (const r of rows) if (TOTALS.includes(r.dim) || !r.dim) by.set(String(r.period), r.value);
  if (!by.size) for (const r of rows) if (!by.has(String(r.period))) by.set(String(r.period), r.value); // 전체 행이 없는 KPI는 첫 행
  return [...by.entries()].sort((a, b) => a[0].localeCompare(b[0]));
};
const num = (v: number | null | undefined) =>
  v === null || v === undefined ? "—" : Math.abs(v) >= 1000 ? v.toLocaleString("ko-KR", { maximumFractionDigits: 0 }) : String(Math.round(v * 100) / 100);

export function Kpi() {
  const [list, setList] = useState<K[] | null>(null);
  const [err, setErr] = useState<string>();
  const [sel, setSel] = useState<string>("");

  const load = async () => {
    setList(null);
    setErr(undefined);
    try {
      const cat = (await api<{ kpis: { id: string; name: string }[] }>("/api/kpis")).kpis;
      const items: K[] = cat.map((k) => ({ ...k }));
      setList([...items]);
      setSel((s) => s || items[0]?.id || "");
      let i = 0;
      const worker = async () => {
        while (i < items.length) {
          const at = i++;
          const k = items[at];
          try {
            const r = await callTool<Row>("ksx-kpi", "get_kpi", { kpi: k.id });
            items[at] = { ...k, rows: r.rows ?? [], prov: r.provenance as Prov };   // 새 객체 — 화면이 바뀐 값을 알아채게
          } catch (e) {
            items[at] = { ...k, err: e instanceof Error ? e.message : String(e) };
          }
          setList([...items]);
        }
      };
      await Promise.all([worker(), worker(), worker()]);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };
  useEffect(() => {
    load();
  }, []);

  const k = list?.find((x) => x.id === sel);
  const series = useMemo(() => totals(k?.rows), [k]);
  const latest = series[series.length - 1]?.[0];
  const parts = useMemo(() => (k?.rows ?? []).filter((r) => String(r.period) === latest && r.dim && !TOTALS.includes(r.dim)), [k, latest]);

  if (err)
    return (
      <Card className="flex items-start gap-3 p-6 text-sm">
        <AlertTriangle className="size-5 shrink-0 text-rose-500" />
        <div className="flex-1">
          <div className="font-semibold">KPI를 불러오지 못했습니다</div>
          <div className="mt-1 text-muted-fg">{err}</div>
        </div>
        <Button variant="secondary" size="sm" onClick={load}>
          <RefreshCw /> 다시
        </Button>
      </Card>
    );
  if (!list)
    return (
      <Card className="flex items-center gap-2 p-6 text-sm text-muted-fg">
        <Loader2 className="size-4 animate-spin" /> KPI 카탈로그를 불러오는 중…
      </Card>
    );

  if (!list.length)
    return <Card className="p-6 text-sm text-muted-fg">KPI 카탈로그가 비어 있습니다 — S1 KPI 정의서(kpi_catalog)를 확인하세요.</Card>;

  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {list.map((x, i) => {
          const t = totals(x.rows);
          const last = t[t.length - 1];
          const prev = t[t.length - 2];
          const delta = last && prev && last[1] !== null && prev[1] !== null ? last[1] - prev[1] : null;
          return (
            <motion.button key={x.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(i, 12) * 0.03 }} onClick={() => setSel(x.id)} className="text-left">
              <Card className={cn("h-full p-4 transition-all hover:-translate-y-0.5", sel === x.id && "ring-2 ring-brand-500/50")}>
                <div className="flex items-start justify-between gap-2">
                  <div className="line-clamp-2 text-sm text-muted-fg">{x.name}</div>
                  <span className="shrink-0 font-mono text-[10px] text-muted-fg/70">{x.id}</span>
                </div>
                {x.err ? (
                  <div className="mt-2 line-clamp-2 text-xs text-rose-500">{x.err}</div>
                ) : !x.rows ? (
                  <Loader2 className="mt-3 size-4 animate-spin text-muted-fg" />
                ) : (
                  <div className="mt-2 flex items-end justify-between gap-2">
                    <div>
                      <span className="text-2xl font-bold tabular-nums">{num(last?.[1])}</span>
                      <span className="ml-1 text-xs text-muted-fg">{x.prov?.unit}</span>
                      <div className="mt-0.5 text-[11px] text-muted-fg">
                        {last?.[0]}
                        {delta !== null && (
                          <span className="ml-1.5">
                            직전 대비 {delta > 0 ? "+" : ""}
                            {num(delta)}
                          </span>
                        )}
                      </div>
                    </div>
                    <Spark data={t.map((p) => p[1] ?? NaN)} />
                  </div>
                )}
              </Card>
            </motion.button>
          );
        })}
      </div>

      {k && k.rows && (
        <div className="grid gap-4 xl:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>{k.name} 추이</CardTitle>
              <CardDescription>
                기간별 전체 값{k.prov?.unit ? ` (${k.prov.unit})` : ""} · 기준 {k.prov?.as_of ?? ""}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Chart
                option={{
                  xAxis: { type: "category", data: series.map((p) => p[0]), boundaryGap: false, axisTick: { show: false } },
                  yAxis: { type: "value", scale: true, splitLine: { lineStyle: { color: "rgba(148,163,184,0.15)" } } },
                  series: [
                    {
                      type: "line",
                      data: series.map((p) => p[1]),
                      smooth: true,
                      symbolSize: 7,
                      lineStyle: { width: 3, color: "#6366f1" },
                      itemStyle: { color: "#6366f1" },
                      areaStyle: { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: "rgba(99,102,241,0.35)" }, { offset: 1, color: "rgba(99,102,241,0)" }] } },
                    },
                  ],
                }}
              />
              <div className="mt-2 flex gap-2 rounded-xl bg-muted/60 p-3 text-xs text-muted-fg">
                <Sigma className="size-4 shrink-0 text-brand-500" />
                <div>
                  <span className="font-medium text-fg">산식</span> {k.prov?.formula}
                  {k.prov?.definition && <div className="mt-0.5">{k.prov.definition}</div>}
                </div>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>
                {latest} · {k.prov?.columns?.dim ?? "구분"}별
              </CardTitle>
              <CardDescription>산식이 정한 분석 차원 · 목표값은 KPI 편집(P4)에서</CardDescription>
            </CardHeader>
            <CardContent>
              {parts.length ? (
                <Chart
                  height={Math.max(220, parts.length * 26)}
                  option={{
                    grid: { left: 110, right: 24, top: 8, bottom: 24 },
                    tooltip: { trigger: "axis" },
                    xAxis: { type: "value", splitLine: { lineStyle: { color: "rgba(148,163,184,0.15)" } } },
                    yAxis: { type: "category", data: parts.map((r) => r.dim), axisTick: { show: false }, axisLabel: { width: 100, overflow: "truncate" } },
                    series: [{ type: "bar", data: parts.map((r) => r.value), barMaxWidth: 16, itemStyle: { color: "#06b6d4", borderRadius: 4 } }],
                  }}
                />
              ) : (
                <div className="py-10 text-center text-sm text-muted-fg">이 KPI는 구분별 값이 없습니다(전체 값만).</div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}

function Spark({ data }: { data: number[] }) {
  const d = data.filter((v) => !Number.isNaN(v));
  if (d.length < 2) return null;
  const w = 84,
    h = 32,
    min = Math.min(...d),
    max = Math.max(...d);
  const pts = d.map((v, i) => `${(i / (d.length - 1)) * w},${h - ((v - min) / (max - min || 1)) * (h - 4) - 2}`).join(" ");
  return (
    <svg width={w} height={h} className="shrink-0 overflow-visible">
      <polyline points={pts} fill="none" stroke="#6366f1" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
