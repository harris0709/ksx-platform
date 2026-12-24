import { motion } from "framer-motion";
import { AlertTriangle, CheckCircle2, Loader2, RefreshCw, ShieldCheck, Wrench, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Chart } from "@/components/charts/Chart";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api } from "@/lib/api";
import { callTool } from "@/lib/tools";
import { cn } from "@/lib/utils";

// 데이터 품질 — S3 정제 기록(마지막 적재의 격리·보정·중복 제거·참조 처리)과 S6 SHACL 검증 결과(최근 실행).
// 요약은 /api/quality(대화 서버 /quality, 조회 계정·범위), 규칙별 원천 행은 ledger.get_cleansing_history.
type Cl = { rule_id: string; issue: string; action: string; noun: string; model: string; n: number; logged_at: string; note: string; decision: string };
type Sh = { graph: string; shape: string; cls: string; dimension: string; severity: string; n: number; message: string; logged_at: string };
type Q = { cleansing: Cl[]; shacl: Sh[]; shacl_note: string; cleansing_note: string };

const ACTION: Record<string, { label: string; color: string }> = {
  quarantine: { label: "격리", color: "#f43f5e" },
  correct: { label: "보정", color: "#6366f1" },
  dedupe: { label: "중복 제거", color: "#f59e0b" },
  nullify_orphan: { label: "참조 비움", color: "#06b6d4" },
  replace_orphan: { label: "참조 대체", color: "#10b981" },
};
const act = (a: string) => ACTION[a] ?? { label: a, color: "#64748b" };
const DIMS = ["구조", "값", "관계", "의미"];

export function Quality() {
  const [q, setQ] = useState<Q | null>(null);
  const [err, setErr] = useState<string>();
  const [rule, setRule] = useState<Cl | null>(null);

  const load = () => {
    setQ(null);
    setErr(undefined);
    api<Q>("/api/quality")
      .then(setQ)
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  };
  useEffect(() => {
    load();
  }, []);

  const total = useMemo(() => (q?.cleansing ?? []).reduce((s, r) => s + Number(r.n), 0), [q]);
  const byAction = useMemo(() => {
    const m = new Map<string, number>();
    (q?.cleansing ?? []).forEach((r) => m.set(r.action, (m.get(r.action) ?? 0) + Number(r.n)));
    return [...m.entries()].sort((a, b) => b[1] - a[1]);
  }, [q]);
  const nouns = useMemo(() => [...new Set((q?.cleansing ?? []).map((r) => r.noun))], [q]);
  const viol = (q?.shacl ?? []).filter((r) => r.severity === "Violation").reduce((s, r) => s + Number(r.n), 0);
  const warn = (q?.shacl ?? []).filter((r) => r.severity !== "Violation").reduce((s, r) => s + Number(r.n), 0);

  if (err)
    return (
      <Card className="flex items-start gap-3 p-6 text-sm">
        <AlertTriangle className="size-5 shrink-0 text-rose-500" />
        <div className="flex-1">
          <div className="font-semibold">데이터 품질을 불러오지 못했습니다</div>
          <div className="mt-1 text-muted-fg">{err}</div>
        </div>
        <Button variant="secondary" size="sm" onClick={load}>
          <RefreshCw /> 다시
        </Button>
      </Card>
    );
  if (!q)
    return (
      <Card className="flex items-center gap-2 p-6 text-sm text-muted-fg">
        <Loader2 className="size-4 animate-spin" /> 정제 기록·검증 결과를 불러오는 중…
      </Card>
    );

  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Stat icon={Wrench} label="정제 처리 행(마지막 적재)" value={total.toLocaleString("ko-KR")} sub={`규칙 ${q.cleansing.length}개 · 명사 ${nouns.length}개`} />
        {byAction.slice(0, 2).map(([a, n]) => (
          <Stat key={a} icon={Wrench} label={act(a).label} value={n.toLocaleString("ko-KR")} sub={`${Math.round((n / (total || 1)) * 100)}%`} color={act(a).color} />
        ))}
        <Stat
          icon={viol ? AlertTriangle : CheckCircle2}
          label="SHACL 검증(최근)"
          value={viol || warn ? `위반 ${viol.toLocaleString("ko-KR")}` : "통과"}
          sub={viol || warn ? `경고 ${warn.toLocaleString("ko-KR")}` : "위반·경고 0건(내 범위)"}
          color={viol ? "#f43f5e" : "#10b981"}
        />
      </div>

      <div className="grid gap-4 xl:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>명사별 정제 처리</CardTitle>
            <CardDescription>{q.cleansing_note}</CardDescription>
          </CardHeader>
          <CardContent>
            {q.cleansing.length ? (
              <Chart
                height={Math.max(220, nouns.length * 30)}
                option={{
                  legend: { top: 0, right: 0, textStyle: { color: "#8b95ad" }, itemWidth: 10, itemHeight: 10 },
                  grid: { left: 8, right: 16, top: 28, bottom: 8, containLabel: true },
                  tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
                  xAxis: { type: "value", minInterval: 1, splitLine: { lineStyle: { color: "rgba(148,163,184,0.15)" } } },
                  yAxis: { type: "category", data: nouns, axisTick: { show: false } },
                  series: byAction.map(([a]) => ({
                    name: act(a).label,
                    type: "bar",
                    stack: "s",
                    barMaxWidth: 18,
                    itemStyle: { color: act(a).color, borderRadius: 3 },
                    data: nouns.map((n) => q.cleansing.filter((r) => r.noun === n && r.action === a).reduce((s, r) => s + Number(r.n), 0) || null),
                  })),
                }}
              />
            ) : (
              <div className="py-10 text-center text-sm text-muted-fg">내 범위에 정제 기록이 없습니다.</div>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShieldCheck className="size-4 text-brand-500" /> SHACL 검증 — 차원별
            </CardTitle>
            <CardDescription>{q.shacl_note}</CardDescription>
          </CardHeader>
          <CardContent>
            {q.shacl.length ? (
              <Chart
                height={220}
                option={{
                  legend: { top: 0, right: 0, textStyle: { color: "#8b95ad" }, itemWidth: 10, itemHeight: 10 },
                  xAxis: { type: "category", data: DIMS, axisTick: { show: false } },
                  yAxis: { type: "value", minInterval: 1, splitLine: { lineStyle: { color: "rgba(148,163,184,0.15)" } } },
                  series: ["Violation", "Warning"].map((sv) => ({
                    name: sv === "Violation" ? "위반" : "경고",
                    type: "bar",
                    stack: "d",
                    barMaxWidth: 36,
                    itemStyle: { color: sv === "Violation" ? "#f43f5e" : "#f59e0b", borderRadius: 4 },
                    data: DIMS.map((d) => q.shacl.filter((r) => r.dimension === d && (sv === "Violation" ? r.severity === "Violation" : r.severity !== "Violation")).reduce((s, r) => s + Number(r.n), 0)),
                  })),
                }}
              />
            ) : (
              <div className="flex flex-col items-center gap-2 py-10 text-sm text-muted-fg">
                <CheckCircle2 className="size-8 text-emerald-500" />
                최근 검증에서 내 범위의 위반·경고가 없습니다.
                <span className="text-xs">적합성 셰이프(S4) + 품질 셰이프(S6) 기준 · 정제(S3)로 원천 오류가 원장에 들어오기 전에 걸러졌습니다</span>
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>정제 규칙별 기록</CardTitle>
          <CardDescription>행을 누르면 그 규칙이 처리한 원천 행(보정 전 값)을 봅니다</CardDescription>
        </CardHeader>
        <CardContent className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-border text-left text-xs text-muted-fg">
                <th className="pb-2 pr-3 font-medium">규칙</th>
                <th className="pb-2 pr-3 font-medium">이슈</th>
                <th className="pb-2 pr-3 font-medium">명사</th>
                <th className="pb-2 pr-3 font-medium">처리</th>
                <th className="pb-2 pr-3 text-right font-medium">행</th>
                <th className="pb-2 font-medium">판단·결정 사유</th>
              </tr>
            </thead>
            <tbody>
              {q.cleansing.map((r) => (
                <tr key={`${r.rule_id}-${r.model}`} onClick={() => setRule(r)} className={cn("cursor-pointer border-b border-border/60 transition-colors", rule?.rule_id === r.rule_id && rule.model === r.model ? "bg-brand-500/8" : "hover:bg-muted/60")}>
                  <td className="py-2.5 pr-3 font-mono text-xs">{r.rule_id}</td>
                  <td className="py-2.5 pr-3 font-mono text-xs text-muted-fg">{r.issue}</td>
                  <td className="py-2.5 pr-3">{r.noun}</td>
                  <td className="py-2.5 pr-3">
                    <Badge className="text-white" style={{ background: act(r.action).color }}>
                      {act(r.action).label}
                    </Badge>
                  </td>
                  <td className="py-2.5 pr-3 text-right tabular-nums">{Number(r.n).toLocaleString("ko-KR")}</td>
                  <td className="max-w-xl py-2.5 text-xs text-muted-fg">
                    <div className="line-clamp-2" title={`${r.note}${r.decision && r.decision !== r.note ? `\n결정: ${r.decision}` : ""}`}>
                      {r.note}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      {rule && <RuleRows rule={rule} onClose={() => setRule(null)} />}

      {q.shacl.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>SHACL 셰이프별 결과</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-xs text-muted-fg">
                  <th className="pb-2 pr-3 font-medium">셰이프</th>
                  <th className="pb-2 pr-3 font-medium">명사</th>
                  <th className="pb-2 pr-3 font-medium">차원</th>
                  <th className="pb-2 pr-3 font-medium">심각도</th>
                  <th className="pb-2 pr-3 text-right font-medium">건수</th>
                  <th className="pb-2 font-medium">메시지 예</th>
                </tr>
              </thead>
              <tbody>
                {q.shacl.map((r, i) => (
                  <tr key={i} className="border-b border-border/60">
                    <td className="py-2 pr-3 font-mono text-xs">{r.shape}</td>
                    <td className="py-2 pr-3">{r.cls}</td>
                    <td className="py-2 pr-3">{r.dimension}</td>
                    <td className="py-2 pr-3">
                      <Badge tone={r.severity === "Violation" ? "bad" : "warn"}>{r.severity === "Violation" ? "위반" : "경고"}</Badge>
                    </td>
                    <td className="py-2 pr-3 text-right tabular-nums">{Number(r.n).toLocaleString("ko-KR")}</td>
                    <td className="max-w-xl truncate py-2 text-xs text-muted-fg" title={r.message}>
                      {r.message}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function Stat({ icon: I, label, value, sub, color }: { icon: typeof Wrench; label: string; value: string; sub?: string; color?: string }) {
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
      <Card className="relative overflow-hidden p-4">
        {color && <span className="absolute inset-y-0 left-0 w-1" style={{ background: color }} />}
        <div className="flex items-center gap-1.5 text-xs text-muted-fg">
          <I className="size-3.5" /> {label}
        </div>
        <div className="mt-1 text-2xl font-bold tabular-nums">{value}</div>
        {sub && <div className="text-xs text-muted-fg">{sub}</div>}
      </Card>
    </motion.div>
  );
}

const SKIP = new Set(["rule_id", "issue_id", "action", "noun", "model", "processed_at", "note", "decision"]);
function RuleRows({ rule, onClose }: { rule: Cl; onClose: () => void }) {
  const [rows, setRows] = useState<Record<string, unknown>[] | null>(null);
  const [err, setErr] = useState<string>();
  const [cut, setCut] = useState(false);
  useEffect(() => {
    setRows(null);
    setErr(undefined);
    callTool("ksx-ledger", "get_cleansing_history", { rule: rule.rule_id, noun: rule.noun, limit: 100 })
      .then((r) => {
        setRows((r.rows as Record<string, unknown>[]) ?? []);
        setCut(!!r.truncated);
      })
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, [rule]);
  const cols = rows?.length ? Object.keys(rows[0]).filter((k) => !SKIP.has(k)).slice(0, 10) : [];
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
      <Card className="border-brand-500/30">
        <CardHeader className="flex-row items-start justify-between gap-3">
          <div>
            <CardTitle className="flex items-center gap-2">
              <span className="font-mono">{rule.rule_id}</span> {rule.noun}
              <Badge className="text-white" style={{ background: act(rule.action).color }}>
                {act(rule.action).label}
              </Badge>
            </CardTitle>
            <CardDescription className="mt-1">{rule.note}</CardDescription>
            {rule.decision && rule.decision !== rule.note && <CardDescription className="mt-0.5">결정 사유: {rule.decision}</CardDescription>}
          </div>
          <Button variant="ghost" size="icon" onClick={onClose} aria-label="닫기">
            <X />
          </Button>
        </CardHeader>
        <CardContent className="max-h-[420px] overflow-auto">
          {err && <div className="text-sm text-rose-500">{err}</div>}
          {!rows && !err && <Loader2 className="size-4 animate-spin text-muted-fg" />}
          {rows && !rows.length && <div className="text-sm text-muted-fg">내 범위의 원천 행이 없습니다.</div>}
          {rows && rows.length > 0 && (
            <>
              <table className="w-full text-xs">
                <thead>
                  <tr className="text-left text-muted-fg">
                    {cols.map((k) => (
                      <th key={k} className="sticky top-0 border-b border-border bg-card pb-1 pr-3 font-medium">
                        {k}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i}>
                      {cols.map((k) => (
                        <td key={k} className="max-w-48 truncate border-b border-border/50 py-1 pr-3 font-mono" title={String(r[k] ?? "")}>
                          {String(r[k] ?? "")}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
              <div className="pt-2 text-[11px] text-muted-fg">원천 행(보정 전 값) · {rows.length}행{cut && " (처음 100행만)"} · 원장에는 보정된 값이 들어 있음</div>
            </>
          )}
        </CardContent>
      </Card>
    </motion.div>
  );
}
