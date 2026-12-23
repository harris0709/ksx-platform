import { UserManager, WebStorageStateStore, type User } from "oidc-client-ts";

// 로그인 — Keycloak(OIDC, 공개 클라이언트 + PKCE). 주소·클라이언트는 서버 설정(/api/config)에서 받는다(기업마다 다름, 원칙 G1).
export type PlatformConfig = {
  product: string;
  enterprise: string;
  site: string;
  issuer: string;
  clientId: string;
  version: string;
};

let manager: UserManager | null = null;
let config: PlatformConfig | null = null;

export async function loadConfig(): Promise<PlatformConfig> {
  if (config) return config;
  const r = await fetch("/api/config");
  if (!r.ok) throw new Error(`설정을 읽지 못했습니다 (${r.status})`);
  config = (await r.json()) as PlatformConfig;
  return config;
}

export async function userManager(): Promise<UserManager> {
  if (manager) return manager;
  const c = await loadConfig();
  manager = new UserManager({
    authority: c.issuer,
    client_id: c.clientId,
    redirect_uri: `${window.location.origin}/auth/callback`,
    post_logout_redirect_uri: `${window.location.origin}/`,
    response_type: "code",
    scope: "openid profile",
    userStore: new WebStorageStateStore({ store: window.sessionStorage }),
    automaticSilentRenew: true,
  });
  return manager;
}

// 토큰이 30초 안에 끝나면 미리 새로 받는다(갱신 토큰). PC가 잠들었다 깨면 자동 갱신 타이머가 놓친다 — 2026-12-24 PC 확인
const SKEW = 30;
export async function currentUser(): Promise<User | null> {
  const m = await userManager();
  const u = await m.getUser();
  if (!u) return null;
  if ((u.expires_in ?? 0) > SKEW) return u;
  return renew();
}

// 갱신 토큰으로 새 토큰 — 실패하면(갱신 토큰도 만료·Keycloak 세션 끝) 저장된 사용자를 지워 로그인 화면으로
export async function renew(): Promise<User | null> {
  const m = await userManager();
  try {
    const u = await m.signinSilent();
    return u && !u.expired ? u : null;
  } catch {
    await m.removeUser();
    return null;
  }
}

export async function login(returnTo = "/") {
  await (await userManager()).signinRedirect({ state: { returnTo } });
}

export async function logout() {
  await (await userManager()).signoutRedirect();
}

export async function completeLogin(): Promise<string> {
  const u = await (await userManager()).signinRedirectCallback();
  const s = u.state as { returnTo?: string } | undefined;
  return s?.returnTo ?? "/";
}
