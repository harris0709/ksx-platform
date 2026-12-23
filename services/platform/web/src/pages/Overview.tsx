import { motion } from "framer-motion";
import { ArrowUpRight, CheckCircle2, CircleDashed, XCircle } from "lucide-react";
import { Link } from "react-router-dom";
import { Icon } from "@/components/Icon";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useSession } from "@/lib/session";
import { useServices } from "@/lib/useServices";
import { cn, soonTip } from "@/lib/utils";

// 방법론 단계(S0~S9) — 모든 기업에 같은 틀(원칙 G1). 기업별 진행 상태는 P4(관리 › 기업)에서 붙는다.
const STAGES = [
  { id: "S0", name: "환경", text: "인증·범위 정책·서비스" },
  { id: "S1", name: "원천 분석", text: "프로파일·업무 질의서·KPI" },
  { id: "S2", name: "표준 매핑", text: "KS X 9101 대응·확장 판정" },
  { id: "S3", name: "적재", text: "표준 원장·대사·정제" },
  { id: "S4", name: "온톨로지", text: "T-Box·SHACL·매핑 생성" },
  { id: "S5", name: "지식 그래프", text: "물질화·가상 그래프 대조" },
  { id: "S6", name: "검증", text: "SHACL 위반·품질" },
  { id: "S7", name: "규칙 추론", text: "사건 추론·정답 사례" },
  { id: "S8", name: "그래프·벡터", text: "속성 그래프·SOP 색인" },
  { id: "S9", name: "AI 에이전트", text: "도구·GraphRAG·평가" },
];

export function Overview() {
  const s = useSession();
  const svc = useServices(s.state === "ready" && s.me.admin);
  if (s.state !== "ready") return null;
  const { me } = s;
  const items = me.menu.filter((g) => g.id !== "home").flatMap((g) => g.items);
  const services = svc.data?.services ?? [];
  const required = services.filter((x) => !x.optional);
  const up = required.filter((x) => x.ok).length;

  return (
    <div className="flex flex-col gap-6">
      <motion.div
        initial={{ opacity: 0, scale: 0.98 }}
        animate={{ opacity: 1, scale: 1 }}
        className="relative overflow-hidden rounded-[1.5rem] bg-gradient-to-br from-brand-600 via-brand-500 to-accent-500 p-6 text-white shadow-xl shadow-brand-500/20 md:p-8"
      >
        <div className="absolute -right-16 -top-16 size-64 rounded-full bg-white/10 blur-2xl" />
        <div className="absolute -bottom-24 right-24 size-72 rounded-full bg-cyan-300/20 blur-3xl" />
        <div className="relative">
          <div className="text-sm text-white/80">안녕하세요, {me.name} 님</div>
          <div className="mt-1 text-2xl font-bold md:text-3xl">{s.config.product}</div>
          <div className="mt-4 flex flex-wrap gap-2 text-xs">
            <span className="rounded-full bg-white/15 px-3 py-1 backdrop-blur">기업 {me.scope.enterprise}</span>
            <span className="rounded-full bg-white/15 px-3 py-1 backdrop-blur">사업장 {me.scope.site}</span>
            <span className="rounded-full bg-white/15 px-3 py-1 backdrop-blur">공장 {me.scope.plants.join(" · ")}</span>
            {me.admin && <span className="rounded-full bg-white/25 px-3 py-1 font-semibold backdrop-blur">관리자</span>}
          </div>
        </div>
      </motion.div>

      {me.admin && (
        <div className="grid gap-4 sm:grid-cols-3">
          <Stat label="필수 서비스" value={services.length ? `${up} / ${required.length}` : "—"} tone={services.length && up === required.length ? "ok" : "warn"} />
          <Stat label="선택 서비스(임베딩·대화)" value={services.length ? `${services.filter((x) => x.optional && x.ok).length} / ${services.filter((x) => x.optional).length}` : "—"} tone="neutral" />
          <Stat label="마지막 점검" value={svc.data ? new Date(svc.data.checked_at).toLocaleTimeString("ko-KR") : svc.error ? "실패" : "…"} tone="neutral" />
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
        <Card>
          <CardHeader>
            <CardTitle>바로 가기</CardTitle>
            <CardDescription>내 역할로 쓸 수 있는 화면입니다. ‘준비 중’ 화면은 순서대로 열립니다.</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2">
            {items.map((it, i) => (
              <motion.div key={it.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: i * 0.03 }}>
                <Link to={it.path} className="group flex h-full items-start gap-3 rounded-xl border border-border p-4 transition-all hover:-translate-y-0.5 hover:border-brand-500/40 hover:shadow-lg hover:shadow-brand-500/10">
                  <span className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500/15 to-accent-500/15 text-brand-500">
                    <Icon name={it.icon} className="size-5" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-2 text-sm font-semibold">
                      {it.label}
                      {!it.ready && (
                        <Badge className="text-[10px]" title={soonTip(it.phase)}>
                          준비 중
                        </Badge>
                      )}
                    </span>
                    <span className="mt-0.5 line-clamp-2 block text-xs text-muted-fg">{it.description}</span>
                  </span>
                  <ArrowUpRight className="size-4 text-muted-fg opacity-0 transition-opacity group-hover:opacity-100" />
                </Link>
              </motion.div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>구축 단계</CardTitle>
            <CardDescription>S0~S9 — 방법론의 단계별 산출물이 이 플랫폼에 쌓입니다.</CardDescription>
          </CardHeader>
          <CardContent>
            <ol className="relative flex flex-col gap-3 border-l border-border pl-5">
              {STAGES.map((st) => (
                <li key={st.id} className="relative">
                  <span className="absolute -left-[27px] top-0.5 flex size-3.5 items-center justify-center rounded-full bg-gradient-to-br from-brand-500 to-accent-500 ring-4 ring-bg" />
                  <div className="text-sm">
                    <span className="font-mono text-xs text-brand-500">{st.id}</span> <span className="font-semibold">{st.name}</span>
                  </div>
                  <div className="text-xs text-muted-fg">{st.text}</div>
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      </div>

      {me.admin && services.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>서비스 상태</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            {services.map((x) => (
              <span key={x.id} className={cn("inline-flex items-center gap-1.5 rounded-full border border-border px-3 py-1 text-xs", !x.ok && !x.optional && "border-rose-500/40")}>
                {x.ok ? <CheckCircle2 className="size-3.5 text-emerald-500" /> : x.optional ? <CircleDashed className="size-3.5 text-muted-fg" /> : <XCircle className="size-3.5 text-rose-500" />}
                {x.label}
              </span>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone: "ok" | "warn" | "neutral" }) {
  return (
    <Card className="p-5">
      <div className="text-xs text-muted-fg">{label}</div>
      <div className={cn("mt-1 text-2xl font-bold tabular-nums", tone === "ok" && "text-emerald-500", tone === "warn" && "text-amber-500")}>{value}</div>
    </Card>
  );
}
