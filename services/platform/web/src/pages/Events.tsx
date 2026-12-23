import { motion } from "framer-motion";
import { ArrowDown, BookOpen, Filter, Scale } from "lucide-react";
import { useState } from "react";
import { Chart } from "@/components/charts/Chart";
import { PreviewBanner } from "@/components/PreviewBanner";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { CHAIN, EVENTS, EVENT_DAYS, EVENT_KINDS, EVENT_SERIES } from "@/mock/data";

// 추론 사건 — 종류·기간별 목록 · 판단 값 · 근거 SOP 조항 · 원인 사슬(설계안 3절). 시안
export function Events() {
  const [sel, setSel] = useState(EVENTS[0].id);
  const ev = EVENTS.find((e) => e.id === sel)!;
  return (
    <div className="flex flex-col gap-4">
      <PreviewBanner note="사건은 규칙 추론(S7) 결과이며, 원인 사슬은 규칙과 근거 조항으로 이은 '원인 후보'입니다." />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {EVENT_KINDS.map((k, i) => (
          <motion.div key={k.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.05 }}>
            <Card className="relative overflow-hidden p-4">
              <span className="absolute inset-y-0 left-0 w-1" style={{ background: k.color }} />
              <div className="text-xs text-muted-fg">{k.label}</div>
              <div className="mt-1 flex items-end gap-2">
                <span className="text-2xl font-bold tabular-nums">{k.count}</span>
                <span className="pb-1 text-xs text-muted-fg">건 · 최근 7일</span>
              </div>
            </Card>
          </motion.div>
        ))}
      </div>

      <Card>
        <CardHeader className="flex-row items-center justify-between">
          <div>
            <CardTitle>일자별 사건</CardTitle>
            <CardDescription>P1 · 2026-12-14 ~ 12-20</CardDescription>
          </div>
          <div className="flex gap-2 text-xs">
            <span className="flex items-center gap-1 rounded-lg border border-border px-2.5 py-1.5 text-muted-fg">
              <Filter className="size-3.5" /> 전체 종류
            </span>
            <span className="rounded-lg border border-border px-2.5 py-1.5 text-muted-fg">최근 7일</span>
          </div>
        </CardHeader>
        <CardContent>
          <Chart
            height={220}
            option={{
              legend: { top: 0, right: 0, textStyle: { color: "#8b95ad" }, itemWidth: 10, itemHeight: 10 },
              xAxis: { type: "category", data: EVENT_DAYS, axisTick: { show: false } },
              yAxis: { type: "value", minInterval: 1, splitLine: { lineStyle: { color: "rgba(148,163,184,0.15)" } } },
              series: EVENT_KINDS.map((k) => ({ name: k.label, type: "bar", stack: "a", barWidth: 22, data: EVENT_SERIES[k.id], itemStyle: { color: k.color, borderRadius: 3 } })),
            }}
          />
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Card className="min-w-0">
          <CardHeader>
            <CardTitle>사건 목록</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-fg">
                  <th className="pb-2 font-medium">시각</th>
                  <th className="pb-2 font-medium">종류</th>
                  <th className="pb-2 font-medium">대상</th>
                  <th className="pb-2 font-medium">규칙</th>
                  <th className="pb-2 font-medium">심각도</th>
                </tr>
              </thead>
              <tbody>
                {EVENTS.map((e) => (
                  <tr key={e.id} onClick={() => setSel(e.id)} className={cn("cursor-pointer border-b border-border/60 transition-colors", sel === e.id ? "bg-brand-500/8" : "hover:bg-muted/60")}>
                    <td className="py-2.5 tabular-nums text-muted-fg">{e.when}</td>
                    <td className="py-2.5">{e.kind}</td>
                    <td className="py-2.5 font-mono text-xs">{e.subject}</td>
                    <td className="py-2.5 font-mono text-xs text-muted-fg">{e.rule}</td>
                    <td className="py-2.5">
                      <Badge tone={e.severity === "높음" ? "bad" : e.severity === "보통" ? "warn" : "neutral"}>{e.severity}</Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>

        <motion.div key={sel} initial={{ opacity: 0, x: 10 }} animate={{ opacity: 1, x: 0 }}>
          <Card>
            <CardHeader>
              <div className="flex items-center gap-2">
                <Badge tone="bad">{ev.kind}</Badge>
                <span className="font-mono text-xs text-muted-fg">{ev.id}</span>
              </div>
              <CardTitle className="mt-1 font-mono">{ev.subject}</CardTitle>
            </CardHeader>
            <CardContent className="flex flex-col gap-4">
              <div className="flex gap-3 rounded-xl bg-muted/70 p-3">
                <Scale className="mt-0.5 size-4 shrink-0 text-brand-500" />
                <div className="text-sm">
                  <div className="text-xs text-muted-fg">판단 값 · 규칙 {ev.rule}</div>
                  <div className="font-medium">{ev.value}</div>
                </div>
              </div>
              <div className="flex gap-3 rounded-xl bg-muted/70 p-3">
                <BookOpen className="mt-0.5 size-4 shrink-0 text-amber-500" />
                <div className="text-sm">
                  <div className="text-xs text-muted-fg">근거 조항 · {ev.clause}</div>
                  <div>“금형 온도는 작업표준의 설정값 ±5℃ 안에서 유지한다. 벗어나면 즉시 생산을 멈추고 원인을 확인한다.”</div>
                </div>
              </div>
              <div>
                <div className="mb-2 text-xs font-semibold text-muted-fg">원인 사슬(원인 후보 → 결과)</div>
                <div className="flex flex-col items-stretch">
                  {CHAIN.map((c, i) => (
                    <div key={c.id}>
                      <div className={cn("rounded-xl border p-3", i === 0 ? "border-rose-500/40 bg-rose-500/5" : "border-border")}>
                        <div className="flex items-center justify-between text-sm font-medium">
                          {c.label}
                          <span className="font-mono text-[11px] text-muted-fg">{c.rule}</span>
                        </div>
                        <div className="text-xs text-muted-fg">{c.note}</div>
                      </div>
                      {i < CHAIN.length - 1 && <ArrowDown className="mx-auto my-1 size-4 text-muted-fg" />}
                    </div>
                  ))}
                </div>
              </div>
            </CardContent>
          </Card>
        </motion.div>
      </div>
    </div>
  );
}
