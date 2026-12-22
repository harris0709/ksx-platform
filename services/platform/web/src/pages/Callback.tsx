import { useEffect, useState } from "react";
import { Splash } from "@/components/Splash";
import { completeLogin } from "@/lib/auth";

// Keycloak 로그인 후 돌아오는 주소 — 토큰을 받아 원래 화면으로
export function Callback() {
  const [err, setErr] = useState<string>();
  useEffect(() => {
    completeLogin()
      .then((to) => window.location.replace(to))
      .catch((e) => setErr(e instanceof Error ? e.message : String(e)));
  }, []);
  return <Splash error={err} />;
}
