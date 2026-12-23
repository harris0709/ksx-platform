import { motion } from "framer-motion";
import { AlertTriangle, CalendarDays, Info, Loader2, RefreshCw, Sigma, Target } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Chart } from "@/components/charts/Chart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { callTool } from "@/lib/tools";
import { cn } from "@/lib/utils";

// KPI — 값은 kpi.get_kpi(S1 KPI 정의서 산식 × 원장 × 내 범위), 메타(주기·대표값·목표·방향)는 /api/kpis(대화 서버 /kpi_catalog).
// 화면은 값을 다시 계산하지 않는다 — 대표값은 정의서의 headline 행, 없으면 전체 행. 둘 다 없으면 '대표값 없음'(구분별로 본다).
type Row = { period: string; dim: string; value: number | null; num?: number | null; den?: number | null; note?: string };
type Prov = { unit?: string; formula?: string; definition?: string; as_of?: string; note?: string; columns?: Record<string, string> };
type Meta = { id: string; name: string; unit: string; period: string; direction?: string; target?: string; headline?: string | null; dims?: string[]; area?: string; daily?: boolean };
type Catalog = { as_of: string; months: string[]; period_note: string; kpis: Meta[] };
type K = Meta & { rows?: Row[]; prov?: Prov; err?: string };
const TOTALS = ["전체", "합계"];
const SNAPSHOT = /시점/;
const DAY = /^\d{4}-\d{2}-\d{2}/;

const num = (v: number | null | undefined) =>
  v === null || v === undefined || Number.isNaN(v) ? "—" : Math.abs(v) >= 1000 ? v.toLocaleString("ko-KR", { maximumFractionDigits: 0 }) : String(Math.round(v * 100) / 100);
const headDim = (k: K) => {
  const dims = new Set((k.rows ?? []).map((r) => r.dim));
  if (k.headline && dims.has(k.headline)) return k.headline;
  return TOTALS.find((t) => dims.has(t)) ?? null;
};
// 월 값: 기간이 그 월인 행(월 KPI). 시점 KPI는 그 월에 찍힌 시점 행.
const monthRows = (k: K, ym: string) => (k.rows ?? []).filter((r) => String(r.period) === ym || (SNAPSHOT.test(k.period) && String(r.period).startsWith(ym)));
const dayRows = (k: K, ym: string) => (k.rows ?? []).filter((r) => DAY.test(String(r.period)) && String(r.period).startsWith(ym));

export function Kpi() {
  const [cat, setCat] = useState<Catalog | null>(null);
  const [list, setList] = useState<K[]>([]);
  const [err, setErr] = useState<string>();
  const [sel, setSel] = useState("");
  const [ym, setYm] = useState("");
  const [area, setArea] = useState("");

  const load = async () => {
    setCat(null);
    setErr(undefined);
    try {
      const c = await api<Catalog>("/api/kpis");
      setCat(c);
      setYm((v) => v || c.months[c.months.length - 1] || "");
      const items: K[] = c.kpis.map((k) => ({ ...k }));
      setList([...items]);
      setSel((s) => s || items[0]?.id || "");
      let i = 0;
      const worker = async () => {
        while (i < items.length) {
          const at = i++;
          const k = items[at];
          try {
            const r = await callTool<Row>("ksx-kpi", "get_kpi", { kpi: k.id });
            items[at] = { ...k, rows: r.rows ?? [], prov: r.provenance as Prov };
          } catch (e) {
            items[at] = { ...k, err: e instanceof Error ? e.message : String(e) };
          }
          setList([...items]);
        }
      };
      await Promise.all([worker(), worker(), worker(), worker()]);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  };
  useEffect(() => {
    load();
  }, []);

  const areas = useMemo(() => [...new Set(list.map((k) => k.area || "기타"))], [list]);
  const shown = list.filter((k) => !area || (k.area || "기타") === area);
  const k = list.find((x) => x.id === sel);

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
  if (!cat)
    return (
      <Card className="flex items-center gap-2 p-6 text-sm text-muted-fg">
        <Loader2 className="size-4 animate-spin" /> KPI 카탈로그를 불러오는 중…
      </Card>
    );
  if (!list.length) return <Card className="p-6 text-sm text-muted-fg">KPI 카탈로그가 비어 있습니다 — S1 KPI 정의서(kpi_catalog)를 확인하세요.</Card>;
  const last = cat.months[cat.months.length - 1];

  return (
    <div className="flex flex-col gap-4">
      <Card className="flex flex-wrap items-center gap-3 p-3">
        <CalendarDays className="ml-1 size-4 text-brand-500" />
        <div className="flex gap-1 rounded-xl bg-muted p-1">
          {cat.months.map((m) => (
            <button key={m} onClick={() => setYm(m)} className={cn("rounded-lg px-3 py-1.5 text-sm tabular-nums", ym === m ? "bg-card text-fg shadow-sm" : "text-muted-fg")}>
              {m}
              {m === last && <span className="ml-1 text-[10px] text-amber-500">누계</span>}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap gap-1">
          {["", ...areas].map((a) => (
            <button key={a || "all"} onClick={() => setArea(a)} className={cn("rounded-full px-3 py-1 text-xs", area === a ? "bg-brand-500/15 text-brand-600 dark:text-brand-400" : "text-muted-fg hover:bg-muted")}>
              {a || "전체"}
            </button>
          ))}
        </div>
        <span className="ml-auto flex items-center gap-1 text-xs text-muted-fg" title={cat.period_note}>
          <Info className="size-3.5" /> 기준 {cat.as_of}
          {ym === last && " · 이번 달은 기준일까지 누계"}
        </span>
      </Card>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {shown.map((x, i) => {
          const hd = headDim(x);
          const snap = SNAPSHOT.test(x.period);
          const cur = monthRows(x, ym);
          const head = hd ? cur.find((r) => r.dim === hd) : undefined;
          const series = hd && !snap ? cat.months.map((m) => monthRows(x, m).find((r) => r.dim === hd)?.value ?? null) : [];
          const parts = cur.filter((r) => r.dim !== hd).length;
          return (
            <motion.button key={x.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: Math.min(i, 12) * 0.02 }} onClick={() => setSel(x.id)} className="text-left">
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
                    <div className="min-w-0">
                      {head ? (
                        <>
                          <span className="text-2xl font-bold tabular-nums">{num(head.value)}</span>
                          <span className="ml-1 text-xs text-muted-fg">{x.unit}</span>
                        </>
                      ) : (
                        <span className="text-sm text-muted-fg">{cur.length ? `${x.dims?.[0] ?? "구분"}별 ${parts}개 — 눌러서 보기` : snap ? "기준일 시점 값만 있음" : "이 기간 값 없음"}</span>
                      )}
                      <div className="mt-0.5 truncate text-[11px] text-muted-fg">
                        {snap ? `${String(cur[0]?.period ?? (x.rows[0]?.period ?? cat.as_of)).slice(0, 10)} 시점` : ym}
                        {hd && !TOTALS.includes(hd) && ` · ${hd}`}
                      </div>
                    </div>
                    {series.filter((v) => v !== null).length > 1 && <Spark data={series.map((v) => v ?? NaN)} />}
                  </div>
                )}
                {x.target && (
                  <div className="mt-2 flex items-center gap-1 truncate text-[11px] text-muted-fg" title={`목표 ${x.target}${x.direction ? ` · ${x.direction}` : ""}`}>
                    <Target className="size-3 shrink-0" /> {x.target}
                  </div>
                )}
              </Card>
            </motion.button>
          );
        })}
      </div>

      {k && k.rows && <Detail k={k} cat={cat} ym={ym} />}
    </div>
  );
}

function Detail({ k, cat, ym }: { k: K; cat: Catalog; ym: string }) {
  const hd = headDim(k);
  const snap = SNAPSHOT.test(k.period);
  const dimName = k.prov?.columns?.dim ?? k.dims?.[0] ?? "구분";
  const months = snap ? [] : cat.months;
  const dims = useMemo(() => {
    const s = [...new Set((k.rows ?? []).filter((r) => snap || !DAY.test(String(r.period))).map((r) => r.dim))];
    return s.sort((a, b) => (a === hd ? -1 : b === hd ? 1 : a.localeCompare(b)));
  }, [k, hd, snap]);
  const cell = (d: string, m: string) => monthRows(k, m).find((r) => r.dim === d);
  const days = k.daily ? dayRows(k, ym) : [];
  const dayKeys = [...new Set(days.map((r) => String(r.period).slice(0, 10)))].sort();
  const dayDims = [...new Set(days.map((r) => r.dim))].slice(0, 6);
  const snapAt = String(k.rows?.[0]?.period ?? cat.as_of).slice(0, 10);

  return (
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
      <Card className="min-w-0">
        <CardHeader>
          <div className="flex flex-wrap items-center gap-2">
            <CardTitle>{k.name}</CardTitle>
            <Badge>{k.period}</Badge>
            {k.direction && <Badge tone="brand">{k.direction}</Badge>}
          </div>
          <CardDescription>
            {snap ? `기준 시점 값(${snapAt})` : `월별 ${dimName}별 값`} · 단위 {k.unit}
            {hd && ` · 대표값 ${hd}`}
          </CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-fg">
                <th className="pb-2 pr-3 font-medium">{dimName}</th>
                {(snap ? [snapAt] : months).map((m) => (
                  <th key={m} className={cn("pb-2 pr-3 text-right font-medium tabular-nums", m === ym && "text-brand-500")}>
                    {m}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {dims.slice(0, 40).map((d) => (
                <tr key={d} className={cn("border-b border-border/50", d === hd && "bg-brand-500/8 font-semibold")}>
                  <td className="max-w-56 truncate py-1.5 pr-3" title={d}>
                    {d}
                  </td>
                  {snap ? (
                    <td className="py-1.5 pr-3 text-right tabular-nums" title={(k.rows ?? []).find((r) => r.dim === d)?.note ?? ""}>
                      {num((k.rows ?? []).find((r) => r.dim === d)?.value)}
                    </td>
                  ) : (
                    months.map((m) => {
                      const c = cell(d, m);
                      return (
                        <td key={m} className={cn("py-1.5 pr-3 text-right tabular-nums", !c && "text-muted-fg/50")} title={c?.note || (c?.num != null ? `분자 ${num(c.num)} · 분모 ${num(c.den)}` : "")}>
                          {num(c?.value)}
                        </td>
                      );
                    })
                  )}
                </tr>
              ))}
            </tbody>
          </table>
          {dims.length > 40 && <div className="pt-2 text-xs text-muted-fg">처음 40개 구분만 표시 · 전체 {dims.length}개</div>}
          {!dims.length && <div className="py-8 text-center text-sm text-muted-fg">내 범위에 이 KPI 값이 없습니다.</div>}
        </CardContent>
      </Card>

      <div className="flex min-w-0 flex-col gap-4">
        {!snap && hd && (
          <Card>
            <CardHeader>
              <CardTitle>대표값 월별</CardTitle>
              <CardDescription>
                {hd} · {k.unit}
                {k.target && ` · 목표 ${k.target}`}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Chart
                height={200}
                option={{
                  xAxis: { type: "category", data: months, axisTick: { show: false } },
                  yAxis: { type: "value", scale: true, splitLine: { lineStyle: { color: "rgba(148,163,184,0.15)" } } },
                  series: [{ type: "bar", data: months.map((m) => cell(hd, m)?.value ?? null), barMaxWidth: 36, itemStyle: { color: "#6366f1", borderRadius: 6 }, label: { show: true, position: "top", color: "#8b95ad" } }],
                }}
              />
            </CardContent>
          </Card>
        )}
        {k.daily && dayKeys.length > 1 && (
          <Card>
            <CardHeader>
              <CardTitle>{ym} 일별</CardTitle>
              <CardDescription>
                {dimName}별 · {k.unit}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Chart
                height={220}
                option={{
                  legend: { top: 0, right: 0, type: "scroll", textStyle: { color: "#8b95ad" }, itemWidth: 10, itemHeight: 10 },
                  xAxis: { type: "category", data: dayKeys.map((d) => d.slice(5)), axisTick: { show: false } },
                  yAxis: { type: "value", splitLine: { lineStyle: { color: "rgba(148,163,184,0.15)" } } },
                  series: dayDims.map((d) => ({ name: d, type: "line", smooth: true, showSymbol: false, data: dayKeys.map((day) => days.find((r) => r.dim === d && String(r.period).startsWith(day))?.value ?? null) })),
                }}
              />
            </CardContent>
          </Card>
        )}
        <Card>
          <CardContent className="flex flex-col gap-2 p-4 text-xs text-muted-fg">
            <div className="flex gap-2">
              <Sigma className="size-4 shrink-0 text-brand-500" />
              <div>
                <span className="font-medium text-fg">산식</span> {k.prov?.formula}
                {k.prov?.definition && <div className="mt-0.5">{k.prov.definition}</div>}
              </div>
            </div>
            {snap && (
              <div className="flex gap-2 rounded-lg bg-amber-500/10 p-2 text-amber-700 dark:text-amber-300">
                <Info className="size-4 shrink-0" />
                시점 KPI — 원천이 현재 상태만 보관해 기준일 값만 있습니다. 월별·일별 추이는 일별 스냅샷 적재(S3 이력)가 있어야 합니다.
              </div>
            )}
            {k.prov?.note && <div className="rounded-lg bg-muted/60 p-2">참고: {k.prov.note}</div>}
            <div>{cat.period_note}</div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function Spark({ data }: { data: number[] }) {
  const d = data.filter((v) => !Number.isNaN(v));
  if (d.length < 2) return null;
  const w = 72,
    h = 30,
    min = Math.min(...d),
    max = Math.max(...d);
  const pts = d.map((v, i) => `${(i / (d.length - 1)) * w},${h - ((v - min) / (max - min || 1)) * (h - 4) - 2}`).join(" ");
  return (
    <svg width={w} height={h} className="shrink-0 overflow-visible">
      <polyline points={pts} fill="none" stroke="#6366f1" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
