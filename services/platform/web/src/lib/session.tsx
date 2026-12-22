import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api, type Me } from "./api";
import { currentUser, loadConfig, type PlatformConfig } from "./auth";

type Session =
  | { state: "loading" }
  | { state: "error"; message: string }
  | { state: "anonymous"; config: PlatformConfig }
  | { state: "ready"; config: PlatformConfig; me: Me };

const Ctx = createContext<Session>({ state: "loading" });

export function SessionProvider({ children }: { children: ReactNode }) {
  const [s, setS] = useState<Session>({ state: "loading" });
  useEffect(() => {
    let live = true;
    (async () => {
      try {
        const config = await loadConfig();
        const u = await currentUser();
        if (!u) return live && setS({ state: "anonymous", config });
        const me = await api<Me>("/api/me");
        if (live) setS({ state: "ready", config, me });
      } catch (e) {
        if (live) setS({ state: "error", message: e instanceof Error ? e.message : String(e) });
      }
    })();
    return () => {
      live = false;
    };
  }, []);
  return <Ctx.Provider value={s}>{children}</Ctx.Provider>;
}

export const useSession = () => useContext(Ctx);
