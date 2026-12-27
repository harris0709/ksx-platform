"""대화 서버(HTTP) — 최소 대화 화면(S9 D-11 A안) + /chat 스트리밍(SSE).

  GET  /          대화 화면(로그인: Keycloak ksx-portal, PKCE)
  GET  /config    화면 설정(Keycloak 주소·realm·클라이언트, 모델, 기준 시각)
  POST /chat      {question, history?} + Authorization: Bearer <토큰> → SSE 사건 흐름
  GET  /docs_catalog 현행 판 문서 목록(번호·판·제목·절) + 토큰 — 콘솔 문서 화면(P2)
  GET  /quality   데이터 품질 요약(S3 정제 기록·S6 SHACL) + 토큰 — 콘솔 데이터 품질 화면(P2)
  POST /tool      {server, tool, args} + 토큰 → 도구 결과(콘솔 화면용, 읽기 도구 허용 목록만 — 플랫폼 P2)
  GET  /kpi_catalog + 토큰 → KPI 카탈로그 메타(이름·단위·주기·방향·목표·대표값·차원 — 값·산식 SQL 없음, 콘솔 KPI 화면)
  GET  /health

세션: 사용자(토큰 sub)마다 MCP 서버 5개(StdioHub)를 그 클레임으로 띄워 30분 동안 유지 — 범위가 바뀌면 새로 띄운다.
"""
from __future__ import annotations

import asyncio
import logging
import json
import urllib.error
import os
import time

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.routing import Route

from . import answer_cache as ac
from .auth import AuthError, Verifier
from .config import ChatConfig, hint_fn
from .hub import LocalHub, StdioHub
from .pipeline import Pipeline

HERE = os.path.dirname(os.path.abspath(__file__))
TTL = 1800
# 콘솔 화면(제조 AI 플랫폼 P2)이 직접 부르는 도구 — 결과가 정해진 전용 도구만. 자유 질의(sparql_query·sql_query)는 빼고,
# 범위는 대화와 같은 허브(사용자 클레임)로 적용된다.
CONSOLE_TOOLS = {
    "ksx-ontology": {"get_noun_card", "get_lot_genealogy", "find_affected_orders", "explain_inference", "graph_path",
                     "find_inferred_events", "ground_question", "trace_lot"},
    "ksx-ledger": {"get_struct", "get_bom_tree", "get_cleansing_history", "production_output", "lot_quantity",
                   "defect_breakdown", "lot_yield", "order_progress"},
    "ksx-kpi": {"get_kpi", "kpi_breakdown"},
    "ksx-timeseries": {"trace_parameter_summary", "spec_out_windows", "alarm_history", "equipment_faults"},
    "ksx-docs": {"search_docs", "get_clause"},
}
log = logging.getLogger("ksxchat")


def build(cc: ChatConfig, verifier: Verifier | None = None) -> Starlette:
    ver = verifier or Verifier(cc.issuer, cc.jwks, cc.clients)
    cache = ac.AnswerCache()                              # 결정 #148: 같은 질문 답 저장(프로세스 메모리, 최근 500건)
    hubs: dict[str, tuple] = {}
    lock = asyncio.Lock()
    hints = None
    try:
        hints = hint_fn(cc.plan, cc.repo)
    except Exception:  # noqa: BLE001 — 임베딩·색인이 없어도 대화는 된다
        hints = None

    pending: dict[str, asyncio.Future] = {}

    async def hub_for(user: str, claims: dict):
        """사용자·범위별 도구 허브. S9 ⑧(결정 #142): 잠금은 찾기·정리에만 — 허브 기동(1~2초)은 잠금 밖에서, 같은 사용자의 동시 요청은
        기동 하나를 함께 기다린다(전에는 기동 동안 다른 사용자 요청까지 줄을 섰다 — 동시 10이면 마지막이 약 20초 대기)."""
        key = json.dumps({"u": user, "e": claims["enterpriseId"], "s": claims["siteId"], "p": claims["plants"]}, sort_keys=True)
        stale = []
        async with lock:
            now = time.time()
            for k, (h, at) in list(hubs.items()):
                if now - at > TTL or not getattr(h, "alive", True):   # 오래됐거나 도구 서버 연결이 끊긴 허브는 닫고 새로
                    hubs.pop(k)
                    stale.append(h)
            if key in hubs:
                h, _ = hubs[key]
                hubs[key] = (h, now)
                fut, mine = None, False
            else:
                h = None
                fut = pending.get(key)
                mine = fut is None
                if mine:
                    fut = asyncio.get_running_loop().create_future()
                    pending[key] = fut
        for old in stale:
            try:
                await old.close()
            except Exception as e:  # noqa: BLE001 — 낡은 허브 정리 실패가 새 질문을 막지 않게
                log.warning("허브 닫기 실패(무시): %s", e)
        if h is not None:
            return h
        if not mine:
            return await asyncio.shield(fut)
        try:
            mcp_claims = {k: claims[k] for k in ("enterpriseId", "siteId", "plants", "roles")}
            h = await StdioHub(cc.plan, cc.repo, mcp_claims).start() if cc.hub == "stdio" else LocalHub(cc.plan, cc.repo, mcp_claims)
        except BaseException as e:
            async with lock:
                pending.pop(key, None)
            fut.set_exception(e)
            fut.exception()                                  # 기다리는 쪽이 없어도 '가져가지 않은 예외' 경고를 내지 않게
            raise
        async with lock:
            hubs[key] = (h, time.time())
            pending.pop(key, None)
        fut.set_result(h)
        return h

    async def index(_req: Request):
        # 화면을 고친 뒤 브라우저가 예전 파일을 캐시에서 쓰지 않게 — 매번 서버에 확인(바뀌지 않았으면 304로 가볍게)
        return FileResponse(os.path.join(HERE, "static", "index.html"), headers={"Cache-Control": "no-cache"})

    async def config(_req: Request):
        return JSONResponse({"keycloak": cc.public_kc, "realm": cc.realm, "client": cc.portal_client, "model": cc.llm.model,
                             "as_of": cc.as_of, "enterprise": cc.ent})

    async def token(req: Request):
        """로그인 코드 → 토큰(Keycloak 내부 주소로 교환 — 브라우저 CORS를 피한다). 공개 클라이언트 + PKCE."""
        import urllib.parse
        import urllib.request
        b = await req.json()
        data = urllib.parse.urlencode({"grant_type": "authorization_code", "client_id": cc.portal_client, "code": b.get("code", ""),
                                       "code_verifier": b.get("verifier", ""), "redirect_uri": b.get("redirect_uri", "")}).encode()
        url = cc.jwks.replace("/protocol/openid-connect/certs", "/protocol/openid-connect/token")

        def ex():
            try:
                with urllib.request.urlopen(urllib.request.Request(url, data=data, method="POST"), timeout=15) as r:
                    return 200, json.load(r)
            except urllib.error.HTTPError as e:
                return e.code, {"error": e.read().decode(errors="replace")[:300]}
        code, js = await asyncio.to_thread(ex)
        return JSONResponse({k: js.get(k) for k in ("access_token", "expires_in", "error")}, status_code=code)

    async def warm(req: Request):
        """S9 ⑧(결정 #142): 로그인 직후 콘솔이 부른다 — 첫 질문 전에 도구 허브(도구 서버 5개)를 미리 띄워 첫 질문의 기동 대기를 없앤다."""
        auth = req.headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            return JSONResponse({"error": "로그인이 필요합니다"}, status_code=401)
        try:
            claims = await asyncio.to_thread(ver.verify, auth.split(None, 1)[1])
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)

        async def go():
            try:
                await hub_for(claims["user"] or "", claims)
            except Exception as e:  # noqa: BLE001 — 미리 띄우기 실패는 첫 질문에서 다시
                log.warning("허브 미리 띄우기 실패: %s", e)
        asyncio.get_running_loop().create_task(go())
        return JSONResponse({"ok": True}, status_code=202)

    async def health(_req: Request):
        return JSONResponse({"ok": True, "model": cc.llm.model, "llm": cc.llm.url, "hub": cc.hub,
                             "answer_cache": cache.summary() if cc.settings.answer_cache else None})   # 결정 #148: 적중률

    async def tool(req: Request):
        auth = req.headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            return JSONResponse({"error": "로그인이 필요합니다"}, status_code=401)
        try:
            claims = await asyncio.to_thread(ver.verify, auth.split(None, 1)[1])
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        try:
            body = await req.json()
        except Exception:  # noqa: BLE001
            return JSONResponse({"error": "JSON 본문이 필요합니다"}, status_code=400)
        srv, name, args = str(body.get("server") or ""), str(body.get("tool") or ""), body.get("args") or {}
        if name not in CONSOLE_TOOLS.get(srv, set()) or not isinstance(args, dict):
            return JSONResponse({"error": f"콘솔에서 쓸 수 없는 도구: {srv}.{name}"}, status_code=403)
        hub = await hub_for(claims["user"] or "", claims)
        t0 = time.time()
        out = await hub.call(srv, name, args)
        return JSONResponse({"server": srv, "tool": name, "ms": int((time.time() - t0) * 1000), "result": out})

    async def kpi_catalog(req: Request):
        auth = req.headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            return JSONResponse({"error": "로그인이 필요합니다"}, status_code=401)
        try:
            claims = await asyncio.to_thread(ver.verify, auth.split(None, 1)[1])
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)

        def meta():
            from ksxmcp import core, kpi
            cat = kpi.spec(core.load(cc.plan, cc.repo, claims))["_catalog"]
            keys = ("id", "name", "unit", "period", "direction", "target", "headline", "dims", "area", "group")
            return {"as_of": cat.get("as_of"), "months": cat.get("months") or [], "period_note": cat.get("period_note", ""),
                    "kpis": [{k: x.get(k) for k in keys} | {"daily": bool(x.get("daily"))} for x in cat.get("kpis") or []]}
        try:
            return JSONResponse(await asyncio.to_thread(meta))
        except Exception as e:  # noqa: BLE001 — 설정·파일 문제는 화면에 이유로
            return JSONResponse({"error": f"KPI 카탈로그를 읽지 못했습니다: {type(e).__name__}: {str(e)[:200]}"}, status_code=500)

    async def quality(req: Request):
        """데이터 품질 화면(P2) — S3 정제 기록 요약(audit.cleansing_history 뷰: 마지막 게시·범위 필터) +
        S6 SHACL 검증 요약(audit.shacl_result 최근 실행, 대상 그래프가 허용 그래프인 것만). 조회 계정·세션 범위로만 읽는다."""
        auth = req.headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            return JSONResponse({"error": "로그인이 필요합니다"}, status_code=401)
        try:
            claims = await asyncio.to_thread(ver.verify, auth.split(None, 1)[1])
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)

        def summary():
            from ksxmcp import core, ledger
            ctx = core.load(cc.plan, cc.repo, claims)
            notes = ledger.rule_notes(ctx)
            cl = core.ledger_rows(ctx, "select rule_id, issue_id, action, split_part(model, '_', 1) as noun, model, count(*) as n, "
                                       "to_char(max(logged_at), 'YYYY-MM-DD HH24:MI') as logged_at, max(run_id::text) as run_id "
                                       "from audit.cleansing_history group by 1, 2, 3, 4, 5 order by n desc, rule_id")
            from ksxmcp.ground import mask_scope
            for r in cl:
                n = notes.get(r["rule_id"], {})
                note, decision = mask_scope(ctx, n.get("note", ""), n.get("decision", ""))   # 결정 #147: 범위 밖 ID 가림
                r.update(note=note, decision=decision, issue=n.get("issue") or r.get("issue_id"))
            sh = core.ledger_rows(ctx, "with last as (select run_id from audit.shacl_result where mode = 'data' order by logged_at desc limit 1) "
                                       "select graph, shape, class, dimension, severity, count(*) as n, min(message) as message, "
                                       "to_char(max(logged_at), 'YYYY-MM-DD HH24:MI') as logged_at "
                                       "from audit.shacl_result where mode = 'data' and run_id in (select run_id from last) "
                                       "group by 1, 2, 3, 4, 5 order by n desc")
            allowed = set(ctx.scope.graphs)
            sh = [r for r in sh if not r.get("graph") or r["graph"] in allowed]          # 범위 밖 공장 그래프의 결과는 빼고
            short = lambda v: (v or "").rsplit("#", 1)[-1].rsplit("/", 1)[-1]          # noqa: E731
            for r in sh:
                r.update(shape=short(r["shape"]), cls=short(r.pop("class", "")), graph=(r.get("graph") or "").split("/graph/", 1)[-1])
            return {"cleansing": cl, "shacl": sh,
                    "shacl_note": "최근 S6 검증(ksxkg validate) 결과 — 결과가 없으면 위반·경고 0건이거나 아직 검증하지 않음",
                    "cleansing_note": "마지막 적재(S3 게시)의 격리·보정·중복 제거 기록 — 원장에는 보정된 값만 있다"}
        try:
            return JSONResponse(await asyncio.to_thread(summary))
        except Exception as e:  # noqa: BLE001
            return JSONResponse({"error": f"품질 요약을 읽지 못했습니다: {type(e).__name__}: {str(e)[:200]}"}, status_code=500)

    async def docs_catalog(req: Request):
        """문서 화면(P2) — 허용 사업장의 현행 판 문서 목록(번호·판·제목·절 목록). Qdrant documents를 search_docs와 같은 필터로 훑는다
        (임베딩 없이 — 목록·조항 보기는 임베딩 서비스가 꺼져 있어도 된다). 본문은 내지 않는다."""
        auth = req.headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            return JSONResponse({"error": "로그인이 필요합니다"}, status_code=401)
        try:
            claims = await asyncio.to_thread(ver.verify, auth.split(None, 1)[1])
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)

        def catalog():
            import re as _re
            from ksxmcp import core, docs
            ctx = core.load(cc.plan, cc.repo, claims)
            q = docs._clients(ctx)[0]
            out: dict[str, dict] = {}
            off = None
            while True:
                body = {"limit": 512, "with_payload": ["doc_id", "version", "status", "title", "section", "chunk", "text"],
                        "with_vector": False, "filter": docs._flt(ctx)}
                if off is not None:
                    body["offset"] = off
                r = q.req("POST", f"/collections/{docs.COLL}/points/scroll", body)
                for pt in r["points"]:
                    p_ = pt["payload"]
                    d = out.setdefault(p_["doc_id"], {"doc_id": p_["doc_id"], "version": p_.get("version"), "status": p_.get("status"),
                                                      "title": p_.get("title"), "chunks": 0, "_sec": {}})
                    d["chunks"] += 1
                    secs = [p_.get("section") or ""] + _re.findall(r"^\[(.+)\]$", p_.get("text", ""), flags=_re.M)
                    for sec in secs:
                        if sec and _re.match(r"^\d", sec):
                            d["_sec"].setdefault(sec, (p_.get("chunk") or 0))
                off = r.get("next_page_offset")
                if off is None:
                    break
            items = []
            for d in sorted(out.values(), key=lambda x: x["doc_id"]):
                d["sections"] = [k for k, _ in sorted(d.pop("_sec").items(), key=lambda kv: (kv[1], [int(x) for x in _re.findall(r"\d+", kv[0].split()[0])]))]
                items.append(d)
            return {"documents": items, "note": "허용 사업장의 현행 판만(폐기·초안 제외) — 본문은 조항을 고르면 get_clause로"}
        try:
            return JSONResponse(await asyncio.to_thread(catalog))
        except Exception as e:  # noqa: BLE001
            return JSONResponse({"error": f"문서 목록을 읽지 못했습니다(벡터 색인 Qdrant 확인): {type(e).__name__}: {str(e)[:200]}"}, status_code=500)

    async def chat(req: Request):
        auth = req.headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            return JSONResponse({"error": "로그인이 필요합니다"}, status_code=401)
        try:
            claims = await asyncio.to_thread(ver.verify, auth.split(None, 1)[1])
        except AuthError as e:
            return JSONResponse({"error": str(e)}, status_code=401)
        body = await req.json()
        q = str(body.get("question") or "").strip()
        if not q or len(q) > 2000:
            return JSONResponse({"error": "질문은 1~2,000자"}, status_code=400)
        history = [m for m in (body.get("history") or [])[-6:] if m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str)]
        t0 = time.time()
        t_hub = time.time()
        hub = await hub_for(claims["user"] or "", claims)
        scope = {"enterprise": claims["enterpriseId"], "site": claims["siteId"], "plants": claims["plants"], "user": claims["user"]}
        p = Pipeline(cc.llm, hub, scope, cc.as_of, cc.settings, cc.repo, hints, cc.ent, cc.tool_llm)
        p.hub_ms = int((time.time() - t_hub) * 1000)          # 결정 #142: 도구 허브 기동 대기(미리 띄우면 0에 가깝다)
        # 결정 #148: 같은 질문 답 저장 — 대화 첫 질문만, 범위·데이터 기준·지시문 판이 같을 때. fresh면 다시 조회(새 답으로 바꿔 저장)
        key, dv = None, None
        if cc.settings.answer_cache and not history:
            dv = await asyncio.to_thread(cache.data_version, lambda: ac.read_data_version(cc, claims))
            if dv:
                key = ac.AnswerCache.key(q, scope, dv, ac.prompt_version(cc, hub.schemas))
            if key and not body.get("fresh"):
                hit = cache.get(key)
                if hit:
                    async def again():
                        for ev in ac.replay(hit, {"type": "scope", "scope": scope, "as_of": cc.as_of}, t0):
                            yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
                    return StreamingResponse(again(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
            elif key:
                cache.stats["bypass"] += 1

        async def gen():
            kept, answer, failed = [], "", False
            async for ev in p.run(q, history):
                if key:
                    t = ev.get("type")
                    if ac.keep_event(ev):
                        kept.append(ev)
                    elif t == "error":
                        failed = True
                    elif t == "final" and ev.get("verified") and not failed:
                        answer = ev.get("answer") or ""
                        if answer:
                            cache.put(key, {"events": kept, "answer": answer, "final": ev, "data_version": dv,
                                            "at": time.strftime("%Y-%m-%d %H:%M")})
                yield f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"
        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return Starlette(routes=[Route("/", index), Route("/config", config), Route("/health", health),
                             Route("/chat", chat, methods=["POST"]), Route("/tool", tool, methods=["POST"]), Route("/kpi_catalog", kpi_catalog), Route("/quality", quality), Route("/docs_catalog", docs_catalog),
                             Route("/auth/token", token, methods=["POST"]), Route("/warm", warm, methods=["POST"])])
