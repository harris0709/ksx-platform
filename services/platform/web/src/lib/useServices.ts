import { useCallback, useEffect, useState } from "react";
import { api, type Health } from "./api";

// 서비스 상태(관리 역할만). 30초마다 다시 읽는다.
export function useServices(enabled: boolean) {
  const [data, setData] = useState<Health>();
  const [error, setError] = useState<string>();
  const [loading, setLoading] = useState(false);
  const refresh = useCallback(async () => {
    if (!enabled) return;
    setLoading(true);
    try {
      setData(await api<Health>("/api/services"));
      setError(undefined);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [enabled]);
  useEffect(() => {
    refresh();
    if (!enabled) return;
    const t = setInterval(refresh, 30_000);
    return () => clearInterval(t);
  }, [enabled, refresh]);
  return { data, error, loading, refresh };
}
