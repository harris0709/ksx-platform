import { currentUser, login, renew } from "./auth";

// API 호출 — 사용자 토큰을 그대로 넘긴다. 범위(기업·사업장·공장)는 서버·도구가 토큰에서 정한다(화면이 정하지 않음).
// 401(토큰 만료·서명 시각 차이)이면 한 번 새 토큰으로 다시. 그래도 안 되면 로그인으로.
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const send = async (token?: string) => {
    const headers = new Headers(init.headers);
    if (token) headers.set("Authorization", `Bearer ${token}`);
    if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
    return fetch(path, { ...init, headers });
  };
  const u = await currentUser();
  let r = await send(u?.access_token);
  if (r.status === 401 && u) {
    const nu = await renew();
    if (!nu) {
      await login(window.location.pathname + window.location.search);
      throw new Error("로그인이 끝나 다시 로그인합니다");
    }
    r = await send(nu.access_token);
  }
  if (!r.ok) {
    const msg = await r.text();
    throw new Error(`${r.status} ${msg || r.statusText}`);
  }
  return (await r.json()) as T;
}

// ready=false 는 '준비 중' 화면. phase(개발 단계 번호)는 관리 역할에게만 온다.
export type MenuItem = { id: string; label: string; icon: string; path: string; ready: boolean; phase?: string; description: string };
export type MenuGroup = { id: string; label: string; items: MenuItem[] };
export type Me = {
  name: string;
  username: string;
  roles: string[];
  admin: boolean;
  scope: { enterprise: string; site: string; plants: string[] };
  menu: MenuGroup[];
};
export type Health = {
  checked_at: string;
  services: { id: string; label: string; group: string; ok: boolean; optional: boolean; ms: number | null; detail: string }[];
};
