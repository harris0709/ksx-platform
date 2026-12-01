"""토큰 검증 — Keycloak(realm ksx) 액세스 토큰(RS256)을 JWKS로 검증해 범위 클레임을 꺼낸다(구현안내서 12.2).

  issuer   토큰의 iss(브라우저가 본 주소, 예: http://localhost:8180/realms/ksx)
  jwks     서명 키 주소 — 컨테이너 안에서는 내부 주소(예: http://keycloak:8080/realms/ksx/protocol/openid-connect/certs)
  clients  허용 클라이언트(azp) — 화면 ksx-portal · 명령줄 ksx-cli

클레임: enterpriseId · siteId · plantId(여러 값) 또는 plants · roles. 빠지면 거부(기본 거부).
"""
from __future__ import annotations

import json
import time
import urllib.request

import jwt


class AuthError(Exception):
    pass


class Verifier:
    def __init__(self, issuer: str, jwks_url: str = "", clients: list[str] | None = None, jwks: dict | None = None):
        self.issuer = issuer.rstrip("/")
        self.jwks_url = jwks_url or f"{self.issuer}/protocol/openid-connect/certs"
        self.clients = set(clients or ["ksx-portal", "ksx-cli"])
        self._jwks, self._at = jwks, time.time() if jwks else 0

    def keys(self, force: bool = False) -> dict:
        if force or not self._jwks or time.time() - self._at > 3600:
            with urllib.request.urlopen(self.jwks_url, timeout=10) as r:
                self._jwks = json.load(r)
            self._at = time.time()
        return self._jwks

    def _key(self, kid: str):
        for force in (False, True):                         # 키 교체 대비 한 번 다시 받는다
            for k in self.keys(force).get("keys", []):
                if k.get("kid") == kid and k.get("use", "sig") == "sig":
                    return jwt.PyJWK(k).key
        raise AuthError("서명 키 없음")

    def verify(self, token: str) -> dict:
        try:
            head = jwt.get_unverified_header(token)
            claims = jwt.decode(token, self._key(head.get("kid", "")), algorithms=["RS256"], issuer=self.issuer,
                                options={"verify_aud": False, "require": ["exp", "iat", "iss"]})
        except jwt.PyJWTError as e:
            raise AuthError(f"토큰 거부: {e}") from e
        if claims.get("azp") not in self.clients:
            raise AuthError(f"허용되지 않은 클라이언트: {claims.get('azp')}")
        return scope_claims(claims)


def scope_claims(c: dict) -> dict:
    plants = c.get("plants") if isinstance(c.get("plants"), list) else []
    pid = c.get("plantId")
    plants = sorted({*(p for p in plants if p), *((pid if isinstance(pid, list) else [pid]) if pid else [])})
    roles = c.get("roles") or (c.get("realm_access") or {}).get("roles") or []
    out = {"enterpriseId": c.get("enterpriseId"), "siteId": c.get("siteId"), "plants": plants, "roles": list(roles),
           "user": c.get("preferred_username") or c.get("sub")}
    if not (out["enterpriseId"] and out["siteId"] and out["plants"]):
        raise AuthError("범위 클레임(enterpriseId·siteId·plantId)이 없음 — 기본 거부")
    return out
