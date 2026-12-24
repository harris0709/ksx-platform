import { Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { SessionProvider, useSession } from "./lib/session";
import { Callback } from "./pages/Callback";
import { Login } from "./pages/Login";
import { Overview } from "./pages/Overview";
import { Placeholder } from "./pages/Placeholder";
import { SystemStatus } from "./pages/SystemStatus";
import { Agent } from "./pages/Agent";
import { Events } from "./pages/Events";
import { Explore } from "./pages/Explore";
import { Kpi } from "./pages/Kpi";
import { Quality } from "./pages/Quality";
import { Docs } from "./pages/Docs";
import { Splash } from "./components/Splash";

// 화면이 준비된 메뉴(P1). 나머지 메뉴는 '준비 중' 화면 — 메뉴 목록은 서버(menu.yaml)가 역할별로 내려 준다.
// P2 화면 시안(agent·explore·events·kpi)은 예시 데이터로 먼저 보인다(화면 시안 배너 표시).
const READY: Record<string, () => React.JSX.Element | null> = { overview: Overview, system: SystemStatus, agent: Agent, explore: Explore, events: Events, kpi: Kpi, quality: Quality, docs: Docs };

function Routed() {
  const s = useSession();
  if (s.state === "loading") return <Splash />;
  if (s.state === "error") return <Splash error={s.message} />;
  if (s.state === "anonymous") return <Login />;
  const items = s.me.menu.flatMap((g) => g.items);
  return (
    <Layout>
      <Routes>
        {items.map((it) => {
          const Page = READY[it.id];
          return <Route key={it.id} path={it.path} element={Page ? <Page /> : <Placeholder item={it} />} />;
        })}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}

export function App() {
  return (
    <Routes>
      <Route path="/auth/callback" element={<Callback />} />
      <Route
        path="*"
        element={
          <SessionProvider>
            <Routed />
          </SessionProvider>
        }
      />
    </Routes>
  );
}
