"""콘솔 API + 화면 내보내기.

  GET /api/config   로그인 설정(issuer·client) — 로그인 전에 읽는다
  GET /api/health   이 서버 상태(설치 점검용, 로그인 없이)
  GET /api/me       로그인 사용자·범위·역할별 메뉴 (토큰 필요)
  GET /api/services 서비스 상태 (토큰 + 관리 역할)
  그 밖          web/dist 의 SPA(없는 경로는 index.html — 화면 라우터가 처리)

범위(기업·사업장·공장)는 토큰 클레임에서만 정한다. 화면이 보낸 값으로 범위를 바꾸지 않는다(구현안내서 12.2).
"""
from __future__ import annotations

from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route

from ksxchat.auth import AuthError, Verifier

from . import health as health_mod
from .config import Config


def menu_for(menu: dict, roles: list[str]) -> tuple[list[dict], bool]:
    """역할로 메뉴를 거른다. 관리 그룹은 admin_roles 중 하나가 있어야 보이고, 항목마다 roles로 다시 거른다."""
    have = set(roles)
    admin = bool(have & set(menu.get("admin_roles", [])))
    out = []
    for g in menu.get("groups", []):
        if g.get("admin") and not admin:
            continue
        released = set(menu.get("released_phases", []))
        items = []
        for it in g.get("items", []):
            if it.get("roles") and not have & set(it["roles"]):
                continue
            row = {k: it.get(k, "") for k in ("id", "label", "icon", "path", "description")}
            row["ready"] = it.get("phase") in released
            if admin:                      # 개발 단계 번호는 관리 역할에게만
                row["phase"] = it.get("phase", "")
            items.append(row)
        if items:
            out.append({"id": g["id"], "label": g["label"], "items": items})
    return out, admin


def build(cfg: Config, verifier: Verifier | None = None, probe=None) -> Starlette:
    ver = verifier or Verifier(cfg.issuer, cfg.jwks, [cfg.client])

    def scope(request: Request) -> dict:
        h = request.headers.get("authorization", "")
        if not h.lower().startswith("bearer "):
            raise AuthError("로그인이 필요합니다")
        return ver.verify(h[7:].strip())

    async def config(_: Request) -> Response:
        return JSONResponse({"product": cfg.product, "enterprise": cfg.enterprise, "issuer": cfg.issuer,
                             "clientId": cfg.client, "version": cfg.version})

    async def health(_: Request) -> Response:
        return JSONResponse({"status": "ok", "version": cfg.version, "web": (cfg.web / "index.html").exists()})

    async def me(request: Request) -> Response:
        try:
            s = scope(request)
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        menu, admin = menu_for(cfg.menu, s["roles"])
        return JSONResponse({"username": s["user"], "name": s["user"], "roles": sorted(s["roles"]), "admin": admin,
                             "scope": {"enterprise": s["enterpriseId"], "site": s["siteId"], "plants": s["plants"]},
                             "menu": menu})

    async def services(request: Request) -> Response:
        try:
            s = scope(request)
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        if not set(s["roles"]) & set(cfg.menu.get("admin_roles", [])):
            return JSONResponse({"error": "관리 역할이 필요합니다"}, status_code=403)
        kw = {"probe": probe} if probe else {}
        return JSONResponse(await run_in_threadpool(health_mod.check, cfg.menu.get("services", []), **kw))

    async def spa(request: Request) -> Response:
        web: Path = cfg.web
        rel = request.path_params.get("path", "")
        f = (web / rel).resolve()
        if rel and f.is_file() and web.resolve() in f.parents:
            return FileResponse(f)
        index = web / "index.html"
        if not index.exists():
            return JSONResponse({"error": "화면 빌드가 없습니다 — services/platform/web 에서 npm run build"}, status_code=503)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    async def api_404(_: Request) -> Response:
        return JSONResponse({"error": "없는 API"}, status_code=404)

    return Starlette(routes=[
        Route("/api/config", config), Route("/api/health", health), Route("/api/me", me), Route("/api/services", services),
        Mount("/api", routes=[Route("/{path:path}", api_404)]),
        Route("/{path:path}", spa),
    ])
