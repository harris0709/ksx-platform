"""콘솔 API + 화면 내보내기.

  GET /api/config   로그인 설정(issuer·client) — 로그인 전에 읽는다
  GET /api/health   이 서버 상태(설치 점검용, 로그인 없이)
  GET /api/me       로그인 사용자·범위·역할별 메뉴 (토큰 필요)
  GET /api/services 서비스 상태 (토큰 + 관리 역할)
  POST /api/tool    {server, tool, args} → 대화 서버 /tool (콘솔 화면 데이터, P2) — 사용자 토큰을 그대로 넘김
  POST /api/chat    {question, history} → 대화 서버 /chat 스트리밍(SSE) 그대로 (AI 에이전트, P2)
  GET  /api/kpis    KPI 카탈로그 메타(이름·단위·주기·방향·목표·대표값·차원) — 대화 서버 /kpi_catalog
  GET  /api/quality 데이터 품질 요약(S3 정제 기록·S6 SHACL) — 대화 서버 /quality
  GET  /api/docs    현행 판 문서 목록(번호·판·제목·절) — 대화 서버 /docs_catalog
  GET/POST /api/conversations · GET/PATCH/DELETE /api/conversations/{id} · POST /api/conversations/{id}/turns
                    AI 에이전트 대화 기록(#136) — 토큰의 사용자 것만
  그 밖          web/dist 의 SPA(없는 경로는 index.html — 화면 라우터가 처리)

범위(기업·사업장·공장)는 토큰 클레임에서만 정한다. 화면이 보낸 값으로 범위를 바꾸지 않는다(구현안내서 12.2).
"""
from __future__ import annotations

import json
from pathlib import Path

import httpx

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route

from ksxchat.auth import AuthError, Verifier

from . import health as health_mod
from .config import Config
from .store import Store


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
            row["ready"] = bool(it.get("ready", it.get("phase") in released))
            if admin:                      # 개발 단계 번호는 관리 역할에게만
                row["phase"] = it.get("phase", "")
            items.append(row)
        if items:
            out.append({"id": g["id"], "label": g["label"], "items": items})
    return out, admin


def build(cfg: Config, verifier: Verifier | None = None, probe=None, store: Store | None = None) -> Starlette:
    ver = verifier or Verifier(cfg.issuer, cfg.jwks, [cfg.client])
    st = store or Store(cfg.data)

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

    def bearer(request: Request) -> str | None:
        h = request.headers.get("authorization", "")
        return h if h.lower().startswith("bearer ") else None

    async def call_tool(auth: str, body: dict) -> tuple[int, dict]:
        try:
            async with httpx.AsyncClient(timeout=90) as c:
                r = await c.post(f"{cfg.chat}/tool", json=body, headers={"Authorization": auth})
            return r.status_code, r.json()
        except (httpx.HTTPError, ValueError) as e:
            return 503, {"error": f"대화 서버(도구 허브)에 연결할 수 없습니다 — docker compose --profile chat up -d chat ({type(e).__name__})"}

    async def tool(request: Request) -> Response:
        auth = bearer(request)
        if not auth:
            return JSONResponse({"error": "로그인이 필요합니다"}, status_code=401)
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": "JSON 본문이 필요합니다"}, status_code=400)
        code, js = await call_tool(auth, {k: body.get(k) for k in ("server", "tool", "args")})
        return JSONResponse(js, status_code=code)

    async def relay_get(request: Request, path: str) -> Response:
        auth = bearer(request)
        if not auth:
            return JSONResponse({"error": "로그인이 필요합니다"}, status_code=401)
        try:
            async with httpx.AsyncClient(timeout=60) as c:
                r = await c.get(f"{cfg.chat}{path}", headers={"Authorization": auth})
            return JSONResponse(r.json(), status_code=r.status_code)
        except (httpx.HTTPError, ValueError) as e:
            return JSONResponse({"error": f"대화 서버(도구 허브)에 연결할 수 없습니다 ({type(e).__name__})"}, status_code=503)

    async def kpis(request: Request) -> Response:
        return await relay_get(request, "/kpi_catalog")

    async def quality(request: Request) -> Response:
        return await relay_get(request, "/quality")

    async def docs(request: Request) -> Response:
        return await relay_get(request, "/docs_catalog")

    async def chat(request: Request) -> Response:
        auth = bearer(request)
        if not auth:
            return JSONResponse({"error": "로그인이 필요합니다"}, status_code=401)
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": "JSON 본문이 필요합니다"}, status_code=400)

        async def relay():
            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(600, connect=10)) as c:
                    async with c.stream("POST", f"{cfg.chat}/chat", json=body, headers={"Authorization": auth}) as r:
                        if r.status_code != 200:
                            msg = (await r.aread()).decode(errors="replace")[:300]
                            yield f"data: {json.dumps({'type': 'error', 'message': f'대화 서버 {r.status_code}: {msg}'}, ensure_ascii=False)}\n\n"
                            return
                        async for chunk in r.aiter_raw():
                            yield chunk
            except httpx.HTTPError as e:
                yield f"data: {json.dumps({'type': 'error', 'message': f'대화 서버에 연결할 수 없습니다 ({type(e).__name__})'}, ensure_ascii=False)}\n\n"
        return StreamingResponse(relay(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    # ---- 대화 기록(#136) — 소유자는 토큰의 기업/사용자
    def owner_of(request: Request) -> tuple[str, dict]:
        s = scope(request)
        return f"{s['enterpriseId']}/{s['user']}", s

    async def conv_list(request: Request) -> Response:
        try:
            owner, s = owner_of(request)
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        if request.method == "POST":
            try:
                body = await request.json()
            except ValueError:
                body = {}
            return JSONResponse(await run_in_threadpool(st.create, owner, str(body.get("title") or ""), s["plants"]), status_code=201)
        return JSONResponse({"conversations": await run_in_threadpool(st.list, owner)})

    async def conv_one(request: Request) -> Response:
        try:
            owner, _ = owner_of(request)
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        cid = request.path_params["cid"]
        if request.method == "DELETE":
            ok = await run_in_threadpool(st.delete, owner, cid)
        elif request.method == "PATCH":
            try:
                body = await request.json()
            except ValueError:
                body = {}
            ok = await run_in_threadpool(st.rename, owner, cid, str(body.get("title") or ""))
        else:
            c = await run_in_threadpool(st.get, owner, cid)
            return JSONResponse(c) if c else JSONResponse({"error": "대화가 없습니다"}, status_code=404)
        return JSONResponse({"ok": True}) if ok else JSONResponse({"error": "대화가 없습니다"}, status_code=404)

    async def conv_turn(request: Request) -> Response:
        try:
            owner, _ = owner_of(request)
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse({"error": "JSON 본문이 필요합니다"}, status_code=400)
        try:
            r = await run_in_threadpool(st.add_turn, owner, request.path_params["cid"], body)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=409)
        return JSONResponse(r, status_code=201) if r else JSONResponse({"error": "대화가 없습니다"}, status_code=404)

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
        Route("/api/conversations", conv_list, methods=["GET", "POST"]),
        Route("/api/conversations/{cid}", conv_one, methods=["GET", "PATCH", "DELETE"]),
        Route("/api/conversations/{cid}/turns", conv_turn, methods=["POST"]),
        Route("/api/tool", tool, methods=["POST"]), Route("/api/chat", chat, methods=["POST"]), Route("/api/kpis", kpis), Route("/api/quality", quality), Route("/api/docs", docs),
        Mount("/api", routes=[Route("/{path:path}", api_404)]),
        Route("/{path:path}", spa),
    ])
