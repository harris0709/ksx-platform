import { motion } from "framer-motion";
import { CheckCircle2, CircleDashed, Mic, RefreshCw, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useSession } from "@/lib/session";
import { useServices } from "@/lib/useServices";
import { cn } from "@/lib/utils";

// 관리 › 시스템 — 서비스 상태(S0 healthcheck를 화면으로) · 음성 입력 엔진(설계안 12.2). 인증·범위 정책 점검·모델 설정은 P3에서 이어 붙인다.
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
      <SttSettings />
    </div>
  );
}

type SttHealth = { set: boolean; ok?: boolean; host?: string; engine?: string; model?: string; device?: string; terms?: number; detail?: string };
type SttAdmin = {
  engine: string;
  default: string;
  updated_by: string | null;
  updated_at: number | null;
  engines: { id: string; label: string; external: boolean; note: string }[];
  stats: { n: number; fail: number; fallback: number; p50: number | null; p95: number | null };
  primary: SttHealth;
  fallback: SttHealth;
};

// 음성 입력 엔진 — 관리 › 시스템 역할만(서버가 확인). 외부로 보내는 엔진은 안내를 보고 고른다(결정 #129).
function SttSettings() {
  const [a, setA] = useState<SttAdmin>();
  const [err, setErr] = useState<string>();
  const [saving, setSaving] = useState(false);
  const load = () =>
    api<SttAdmin>("/api/admin/stt")
      .then((x) => (setA(x), setErr(undefined)))
      .catch((e) => setErr(String(e instanceof Error ? e.message : e)));
  useEffect(() => {
    load();
  }, []);
  async function pick(id: string, external: boolean) {
    if (!a || id === a.engine) return;
    if (external && !window.confirm("이 엔진은 음성을 외부(브라우저 공급사)로 보냅니다. 고객 동의를 받았나요?")) return;
    setSaving(true);
    try {
      setA(await api<SttAdmin>("/api/admin/stt", { method: "PUT", body: JSON.stringify({ engine: id }) }));
    } catch (e) {
      setErr(String(e instanceof Error ? e.message : e));
    } finally {
      setSaving(false);
    }
  }
  if (err?.startsWith("403")) return null;
  const svc = (label: string, h?: SttHealth) =>
    h?.set ? (
      <div className="flex items-center gap-2 text-xs">
        {h.ok ? <CheckCircle2 className="size-4 text-emerald-500" /> : <XCircle className="size-4 text-rose-500" />}
        <span className="font-medium">{label}</span>
        <span className="text-muted-fg">{h.host} · {h.ok ? `${h.model} · ${h.device} · 용어 ${h.terms ?? 0}개` : `연결 안 됨(${h.detail})`}</span>
      </div>
    ) : (
      <div className="flex items-center gap-2 text-xs text-muted-fg">
        <CircleDashed className="size-4" /> {label}: 설정 안 함
      </div>
    );
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Mic className="size-4 text-brand-500" /> 음성 입력(STT)
        </CardTitle>
        <CardDescription>AI 에이전트 질문창의 마이크. 받아쓴 글은 질문창에 채우기만 하고, 사용자가 확인한 뒤 보냅니다. 음성은 저장하지 않습니다.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {err && <div className="text-sm text-rose-500">{err}</div>}
        {a && (
          <>
            <div className="grid gap-2 sm:grid-cols-3">
              {a.engines.map((x) => (
                <button
                  key={x.id}
                  disabled={saving}
                  onClick={() => void pick(x.id, x.external)}
                  className={cn("rounded-xl border p-3 text-left transition-colors", a.engine === x.id ? "border-brand-500/60 bg-brand-500/8 ring-1 ring-brand-500/30" : "border-border hover:bg-muted")}
                >
                  <div className="flex items-center gap-2 text-sm font-semibold">
                    <span className={cn("size-3 rounded-full border-2", a.engine === x.id ? "border-brand-500 bg-brand-500" : "border-muted-fg/50")} />
                    {x.label}
                    {x.external && <Badge tone="warn">외부 전송</Badge>}
                  </div>
                  <div className="mt-1 text-xs leading-5 text-muted-fg">{x.note}</div>
                </button>
              ))}
            </div>
            <div className="flex flex-col gap-1.5 rounded-xl bg-muted/50 p-3">
              {svc("주 stt", a.primary)}
              {svc("대체 stt(CPU)", a.fallback)}
              <div className="pt-1 text-xs text-muted-fg">
                최근 {a.stats.n}건 · 실패 {a.stats.fail} · 대체 사용 {a.stats.fallback} · 처리 p50 {a.stats.p50 ?? "—"}ms · p95 {a.stats.p95 ?? "—"}ms
                {a.updated_by && ` · ${new Date((a.updated_at ?? 0) * 1000).toLocaleString("ko-KR")} ${a.updated_by} 변경`}
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
