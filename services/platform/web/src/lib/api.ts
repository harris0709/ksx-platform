import { currentUser } from "./auth";

// API 호출 — 사용자 토큰을 그대로 넘긴다. 범위(기업·사업장·공장)는 서버·도구가 토큰에서 정한다(화면이 정하지 않음).
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const u = await currentUser();
  const headers = new Headers(init.headers);
  if (u) headers.set("Authorization", `Bearer ${u.access_token}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const r = await fetch(path, { ...init, headers });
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
