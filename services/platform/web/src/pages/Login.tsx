import { motion } from "framer-motion";
import { ArrowRight, Network, ShieldCheck, Sparkles } from "lucide-react";
import { Logo } from "@/components/Logo";
import { ThemeToggle } from "@/components/ThemeToggle";
import { Button } from "@/components/ui/button";
import { login } from "@/lib/auth";
import { useSession } from "@/lib/session";

const FEATURES = [
  { icon: Network, title: "KS X 9101 온톨로지", text: "원천 데이터를 국가표준 명사·관계로 표준화한 지식 그래프" },
  { icon: Sparkles, title: "규칙 추론 · GraphRAG", text: "추론 사건과 SOP 근거를 묶어 답하는 AI 에이전트" },
  { icon: ShieldCheck, title: "범위 격리", text: "기업·사업장·공장 권한 밖의 값은 도구 단계에서 차단" },
];

export function Login() {
  const s = useSession();
  const cfg = s.state === "anonymous" ? s.config : undefined;
  return (
    <div className="aurora grid-dots relative flex min-h-full items-center justify-center p-6">
      <div className="absolute right-4 top-4 z-10">
        <ThemeToggle />
      </div>
      <motion.div
        initial={{ opacity: 0, y: 16 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5, ease: "easeOut" }}
        className="relative z-10 grid w-full max-w-5xl gap-8 md:grid-cols-[1.15fr_1fr] md:items-center"
      >
        <div>
          <div className="mb-6 flex items-center gap-3">
            <Logo size={44} />
            <div>
              <div className="text-xs font-medium uppercase tracking-[0.2em] text-muted-fg">Manufacturing AI</div>
              <div className="text-lg font-semibold">{cfg?.product ?? "제조 AI 플랫폼"}</div>
            </div>
          </div>
          <h1 className="text-4xl font-bold leading-tight tracking-tight md:text-5xl">
            모니터링을 넘어
            <br />
            <span className="bg-gradient-to-r from-brand-500 to-accent-500 bg-clip-text text-transparent">근거 있는 의사결정</span>으로
          </h1>
          <p className="mt-4 max-w-lg text-muted-fg">
            표준 온톨로지 위에서 KPI·추론 사건·SOP를 연결하고, AI 에이전트가 원장 값과 근거 번호로 답합니다.
          </p>
          <div className="mt-8 grid gap-3 sm:grid-cols-3 md:grid-cols-1 lg:grid-cols-3">
            {FEATURES.map((f, i) => (
              <motion.div
                key={f.title}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: 0.15 + i * 0.08 }}
                className="glass rounded-xl2 p-4"
              >
                <f.icon className="mb-2 size-5 text-brand-500" />
                <div className="text-sm font-semibold">{f.title}</div>
                <div className="mt-1 text-xs text-muted-fg">{f.text}</div>
              </motion.div>
            ))}
          </div>
        </div>
        <div className="glass rounded-[1.5rem] p-8 shadow-2xl shadow-brand-500/10">
          <div className="text-xl font-semibold">로그인</div>
          <p className="mt-1 text-sm text-muted-fg">회사 계정(Keycloak)으로 로그인합니다. 보이는 데이터는 계정의 범위로 정해집니다.</p>
          <Button size="lg" className="mt-6 w-full" onClick={() => login(window.location.pathname)}>
            로그인 <ArrowRight />
          </Button>
          <div className="mt-6 flex items-center justify-between text-xs text-muted-fg">
            <span>{cfg?.enterprise || "설치 1개 = 기업 1개"}</span>
            <span>v{cfg?.version}</span>
          </div>
        </div>
      </motion.div>
    </div>
  );
}
