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
  GET  /api/stt/config  음성 입력 엔진(whisper·browser·off)과 1회 최대 길이 — 화면이 마이크 버튼을 그릴 때
  POST /api/stt         본문 = 음성 → stt 서비스(Whisper) → {text, ms, via} — 주 서비스가 안 되면 대체(CPU)로(설계안 12절)
  GET/PUT /api/admin/stt  음성 입력 엔진 고르기·상태·최근 지연(관리 › 시스템 역할)
  그 밖          web/dist 의 SPA(없는 경로는 index.html — 화면 라우터가 처리)

범위(기업·사업장·공장)는 토큰 클레임에서만 정한다. 화면이 보낸 값으로 범위를 바꾸지 않는다(구현안내서 12.2).
"""
from __future__ import annotations

import asyncio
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


STT_MAX_S = 60
STT_MAX_BYTES = 4 * 1024 * 1024
STT_ENGINES = {   # 설계안 12.2 — 화면은 엔진을 모르고 /api/stt만 부른다(browser는 화면 안에서 변환)
    "whisper": {"label": "Whisper(우리 서버)", "external": False,
                "note": "stt 서비스(클라우드 GPU 또는 설치 서버 CPU)에서 변환 — 음성은 저장하지 않음. 클라우드 GPU면 음성이 우리 클라우드로 나감(고객 동의)"},
    "browser": {"label": "브라우저 내장", "external": True,
                "note": "Chrome·Edge의 Web Speech API — 음성이 Google·Microsoft로 전송됨, 용어 보정 불가(고객 동의 후 선택)"},
    "off": {"label": "끄기", "external": False, "note": "마이크 버튼을 숨김"},
}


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

    warming: set = set()

    def warm(auth: str) -> None:
        """S9 ⑧(결정 #142): 로그인 정보를 내려줄 때 대화 서버에 도구 허브를 미리 띄우라고 알린다(기다리지 않음) — 첫 질문의 기동 대기 제거."""
        if not cfg.chat or not auth:
            return

        async def go():
            try:
                async with httpx.AsyncClient(timeout=3) as c:
                    await c.post(f"{cfg.chat}/warm", headers={"Authorization": auth})
            except httpx.HTTPError:
                pass                                         # 대화 서버가 꺼져 있어도 콘솔은 그대로
            finally:
                warming.discard(task)
        task = asyncio.get_running_loop().create_task(go())
        warming.add(task)                                    # 작업이 끝나기 전에 사라지지 않게 참조를 쥔다

    async def me(request: Request) -> Response:
        try:
            s = scope(request)
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        menu, admin = menu_for(cfg.menu, s["roles"])
        warm(request.headers.get("authorization", ""))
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

    # ---- 음성 입력(STT, 설계안 12절·결정 #129·#130)
    def stt_engine() -> str:
        row = st.setting("stt.engine")
        return row["value"] if row else cfg.stt_engine

    def system_admin(roles: list[str]) -> bool:
        item = next((it for g in cfg.menu.get("groups", []) for it in g.get("items", []) if it.get("id") == "system"), {})
        allowed = set(item.get("roles") or cfg.menu.get("admin_roles", []))
        return bool(set(roles) & allowed & set(cfg.menu.get("admin_roles", [])))

    async def stt_config(request: Request) -> Response:
        try:
            scope(request)
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        eng = stt_engine()
        meta = STT_ENGINES.get(eng, {"label": "모의 엔진(개발용)", "external": False, "note": ""})
        return JSONResponse({"engine": eng, "max_s": STT_MAX_S, "external": meta["external"], "note": meta["note"]})

    async def stt_call(url: str, audio: bytes, ctype: str) -> httpx.Response:
        hdr = {"content-type": ctype or "application/octet-stream"}
        if cfg.stt_key:
            hdr["x-stt-key"] = cfg.stt_key
        async with httpx.AsyncClient(timeout=httpx.Timeout(45, connect=3)) as c:
            return await c.post(f"{url}/transcribe", content=audio, headers=hdr)

    async def stt(request: Request) -> Response:
        try:
            scope(request)
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        eng = stt_engine()
        if eng not in ("whisper", "mock"):
            return JSONResponse({"error": f"서버 변환을 쓰지 않는 설정입니다(엔진 {eng})"}, status_code=409)
        audio = await request.body()
        if not audio:
            return JSONResponse({"error": "음성이 비어 있습니다"}, status_code=400)
        if len(audio) > STT_MAX_BYTES:
            return JSONResponse({"error": f"음성이 너무 깁니다({STT_MAX_S}초까지)"}, status_code=413)
        if eng == "mock":
            await run_in_threadpool(st.stt_log, "mock", None, None, 0, True)
            return JSONResponse({"text": "모의 받아쓰기입니다", "ms": 0, "via": "mock", "audio_s": None, "candidates": []})
        ctype = request.headers.get("content-type", "")
        tries = [("primary", cfg.stt_url)] + ([("fallback", cfg.stt_fallback)] if cfg.stt_fallback else [])
        last = "stt 서비스에 연결할 수 없습니다 — docker compose --profile stt up -d stt"
        for via, url in tries:
            try:
                r = await stt_call(url, audio, ctype)
            except httpx.HTTPError as e:
                last = f"stt 서비스({via})에 연결할 수 없습니다 ({type(e).__name__})"
                continue
            if r.status_code in (502, 503, 504):          # 클라우드 GPU가 꺼짐·준비 중 → 대체로
                last = f"stt 서비스({via}) {r.status_code}"
                continue
            try:
                js = r.json()
            except ValueError:
                js = {"error": r.text[:200]}
            ok = r.status_code == 200
            await run_in_threadpool(st.stt_log, "whisper", via, js.get("audio_s"), js.get("ms"), ok)
            if not ok:
                return JSONResponse({"error": js.get("error") or f"stt {r.status_code}"}, status_code=400 if r.status_code < 500 else 502)
            return JSONResponse({"text": js.get("text", ""), "ms": js.get("ms"), "asr_ms": js.get("asr_ms"), "audio_s": js.get("audio_s"), "via": via,
                                 "candidates": js.get("candidates") or []})
        await run_in_threadpool(st.stt_log, "whisper", None, None, None, False)
        return JSONResponse({"error": last}, status_code=503)

    async def stt_health(url: str) -> dict:
        if not url:
            return {"set": False}
        try:
            async with httpx.AsyncClient(timeout=4) as c:
                js = (await c.get(f"{url}/health")).json()
            return {"set": True, "ok": True, "host": httpx.URL(url).host, **{k: js.get(k) for k in ("engine", "model", "device", "terms")}}
        except (httpx.HTTPError, ValueError) as e:
            return {"set": True, "ok": False, "host": httpx.URL(url).host, "detail": type(e).__name__}

    async def admin_stt(request: Request) -> Response:
        try:
            s = scope(request)
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        if not system_admin(s["roles"]):
            return JSONResponse({"error": "관리 › 시스템 역할이 필요합니다"}, status_code=403)
        if request.method == "PUT":
            try:
                body = await request.json()
            except ValueError:
                body = {}
            eng = str(body.get("engine") or "")
            if eng not in STT_ENGINES:
                return JSONResponse({"error": f"엔진은 {', '.join(STT_ENGINES)} 중 하나"}, status_code=400)
            await run_in_threadpool(st.set_setting, "stt.engine", eng, f"{s['enterpriseId']}/{s['user']}")
        row = st.setting("stt.engine")
        return JSONResponse({"engine": stt_engine(), "default": cfg.stt_engine, "updated_by": row["updated_by"] if row else None,
                             "updated_at": row["updated_at"] if row else None,
                             "engines": [{"id": k, **v} for k, v in STT_ENGINES.items()],
                             "stats": await run_in_threadpool(st.stt_stats),
                             "primary": await stt_health(cfg.stt_url), "fallback": await stt_health(cfg.stt_fallback)})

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
        Route("/api/stt/config", stt_config), Route("/api/stt", stt, methods=["POST"]), Route("/api/admin/stt", admin_stt, methods=["GET", "PUT"]),
        Route("/api/tool", tool, methods=["POST"]), Route("/api/chat", chat, methods=["POST"]), Route("/api/kpis", kpis), Route("/api/quality", quality), Route("/api/docs", docs),
        Mount("/api", routes=[Route("/{path:path}", api_404)]),
        Route("/{path:path}", spa),
    ])
