import { motion } from "framer-motion";
import { CheckCircle2, CircleDashed, RefreshCw, XCircle } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useSession } from "@/lib/session";
import { useServices } from "@/lib/useServices";
import { cn } from "@/lib/utils";

// 관리 › 시스템 — 서비스 상태(S0 healthcheck를 화면으로). 인증·범위 정책 점검·모델 설정은 P3에서 이어 붙인다.
export function SystemStatus() {
  const s = useSession();
  const { data, error, loading, refresh } = useServices(s.state === "ready" && s.me.admin);
  const groups = [...new Set((data?.services ?? []).map((x) => x.group))];

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold">서비스 상태</h2>
          <p className="text-sm text-muted-fg">
            {data ? `${new Date(data.checked_at).toLocaleString("ko-KR")} 점검 · 30초마다 갱신` : "점검 중…"}
          </p>
        </div>
        <Button variant="secondary" onClick={refresh} disabled={loading}>
          <RefreshCw className={cn(loading && "animate-spin")} /> 다시 점검
        </Button>
      </div>
      {error && <Card className="border-rose-500/40 p-4 text-sm text-rose-500">{error}</Card>}
      {groups.map((g) => (
        <Card key={g}>
          <CardHeader>
            <CardTitle>{g}</CardTitle>
            <CardDescription>{g === "AI" ? "임베딩·대화 서버는 쓸 때만 켭니다(선택)." : " "}</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {data!.services
              .filter((x) => x.group === g)
              .map((x, i) => (
                <motion.div
                  key={x.id}
                  initial={{ opacity: 0, y: 6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: i * 0.04 }}
                  className={cn("flex items-center gap-3 rounded-xl border border-border p-4", !x.ok && !x.optional && "border-rose-500/40 bg-rose-500/5")}
                >
                  <span className="relative flex size-9 items-center justify-center">
                    {x.ok && <span className="absolute inline-flex size-full animate-ping rounded-full bg-emerald-400/30" style={{ animationDuration: "2.5s" }} />}
                    {x.ok ? (
                      <CheckCircle2 className="relative size-6 text-emerald-500" />
                    ) : x.optional ? (
                      <CircleDashed className="size-6 text-muted-fg" />
                    ) : (
                      <XCircle className="size-6 text-rose-500" />
                    )}
                  </span>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2 text-sm font-semibold">
                      {x.label}
                      {x.optional && <Badge className="text-[10px]">선택</Badge>}
                    </div>
                    <div className="truncate text-xs text-muted-fg" title={x.detail}>
                      {x.ok ? `${x.ms} ms` : x.optional ? "꺼져 있음" : x.detail}
                    </div>
                  </div>
                </motion.div>
              ))}
          </CardContent>
        </Card>
      ))}
    </div>
  );
}
