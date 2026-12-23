import { motion } from "framer-motion";
import { Target, TrendingDown, TrendingUp } from "lucide-react";
import { useState } from "react";
import { Chart } from "@/components/charts/Chart";
import { PreviewBanner } from "@/components/PreviewBanner";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { KPIS, KPI_WEEKS, OEE_BREAKDOWN, type Kpi as K } from "@/mock/data";

// KPI — 카탈로그 · 값·목표 · 추이 · 분해(설계안 3절). 목표 편집은 관리 › 데이터 표준화(P4), 분석 보고서는 P6. 시안
const ok = (k: K) => (k.better === "up" ? k.value >= k.target : k.value <= k.target);

export function Kpi() {
  const [sel, setSel] = useState("oee");
  const k = KPIS.find((x) => x.id === sel)!;
  return (
    <div className="flex flex-col gap-4">
      <PreviewBanner note="값은 KPI 원장 대조(kpi-check)를 통과한 계산식으로 MCP kpi 도구가 냅니다." />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {KPIS.map((x, i) => {
          const good = ok(x);
          const gap = x.value - x.target;
          return (
            <motion.button key={x.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.04 }} onClick={() => setSel(x.id)} className="text-left">
              <Card className={cn("p-4 transition-all hover:-translate-y-0.5", sel === x.id && "ring-2 ring-brand-500/50")}>
                <div className="flex items-start justify-between">
                  <div className="text-sm text-muted-fg">{x.name}</div>
                  <Badge tone={good ? "ok" : "bad"}>{good ? "목표 달성" : "미달"}</Badge>
                </div>
                <div className="mt-2 flex items-end justify-between gap-2">
                  <div>
                    <span className="text-3xl font-bold tabular-nums">{x.value}</span>
                    <span className="ml-1 text-sm text-muted-fg">{x.unit}</span>
                    <div className={cn("mt-1 flex items-center gap-1 text-xs", good ? "text-emerald-500" : "text-rose-500")}>
                      {(x.better === "up") === gap >= 0 ? <TrendingUp className="size-3.5" /> : <TrendingDown className="size-3.5" />}
                      목표 {x.target}
                      {x.unit} 대비 {gap > 0 ? "+" : ""}
                      {Math.round(gap * 10) / 10}
                    </div>
                  </div>
                  <Spark data={x.trend} good={good} />
                </div>
              </Card>
            </motion.button>
          );
        })}
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{k.name} 추이</CardTitle>
            <CardDescription>주간 · 목표선 표시</CardDescription>
          </CardHeader>
          <CardContent>
            <Chart
              option={{
                xAxis: { type: "category", data: KPI_WEEKS, boundaryGap: false, axisTick: { show: false } },
                yAxis: { type: "value", scale: true, splitLine: { lineStyle: { color: "rgba(148,163,184,0.15)" } } },
                series: [
                  {
                    type: "line",
                    data: k.trend,
                    smooth: true,
                    symbolSize: 7,
                    lineStyle: { width: 3, color: "#6366f1" },
                    itemStyle: { color: "#6366f1" },
                    areaStyle: { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: "rgba(99,102,241,0.35)" }, { offset: 1, color: "rgba(99,102,241,0)" }] } },
                    markLine: { symbol: "none", data: [{ yAxis: k.target, name: "목표" }], lineStyle: { color: "#10b981", type: "dashed", width: 2 }, label: { formatter: "목표 {c}", color: "#10b981", position: "insideEndTop" } },
                  },
                ],
              }}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>OEE 분해 · 설비별</CardTitle>
            <CardDescription>가용률 · 성능률 · 품질률 (%) — 막대를 누르면 정지·불량 근거로</CardDescription>
          </CardHeader>
          <CardContent>
            <Chart
              option={{
                legend: { top: 0, right: 0, textStyle: { color: "#8b95ad" }, itemWidth: 10, itemHeight: 10 },
                xAxis: { type: "category", data: OEE_BREAKDOWN.map((r) => r.name), axisTick: { show: false } },
                yAxis: { type: "value", min: 50, max: 100, splitLine: { lineStyle: { color: "rgba(148,163,184,0.15)" } } },
                series: [
                  { name: "가용률", type: "bar", data: OEE_BREAKDOWN.map((r) => r.avail), itemStyle: { color: "#6366f1", borderRadius: 4 }, barGap: "15%" },
                  { name: "성능률", type: "bar", data: OEE_BREAKDOWN.map((r) => r.perf), itemStyle: { color: "#06b6d4", borderRadius: 4 } },
                  { name: "품질률", type: "bar", data: OEE_BREAKDOWN.map((r) => r.qual), itemStyle: { color: "#10b981", borderRadius: 4 } },
                ],
              }}
            />
            <div className="mt-2 flex items-center gap-2 rounded-xl bg-rose-500/8 px-3 py-2 text-xs">
              <Target className="size-4 text-rose-500" />
              <span>
                <b className="font-mono">EQ-M03</b> 가용률 64% — 금형 온도 이탈 사건 2건과 연결됨 · <span className="text-brand-500">AI 에이전트에게 원인 묻기 →</span>
              </span>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function Spark({ data, good }: { data: number[]; good: boolean }) {
  const w = 96,
    h = 36,
    min = Math.min(...data),
    max = Math.max(...data);
  const pts = data.map((v, i) => `${(i / (data.length - 1)) * w},${h - ((v - min) / (max - min || 1)) * (h - 4) - 2}`).join(" ");
  const c = good ? "#10b981" : "#f43f5e";
  return (
    <svg width={w} height={h} className="shrink-0 overflow-visible">
      <polyline points={pts} fill="none" stroke={c} strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round" />
      <circle cx={w} cy={pts.split(" ").pop()!.split(",")[1]} r={3} fill={c} />
    </svg>
  );
}
