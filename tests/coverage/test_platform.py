"""제조 AI 플랫폼 콘솔 API(services/platform) 회귀 시험 — 저장소·Keycloak 없이 시험용 RSA 키로.
설정·로그인 전 응답, 토큰 거부(기본 거부), 역할별 메뉴(관리 그룹은 관리 역할만), 서비스 상태 권한, 화면(SPA) 내보내기, 원칙 G1.
화면 형식 검사(tsc)와 빌드는 CI의 '플랫폼 화면 빌드' 단계."""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path[:0] = [os.path.join(ROOT, p) for p in ("services/ksxchat", "services/platform/api", "services/stt")]

import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from ksxchat.auth import Verifier  # noqa: E402
from platform_api.app import build, menu_for  # noqa: E402
from platform_api.config import load  # noqa: E402
from platform_api import health  # noqa: E402
from platform_api.store import Store  # noqa: E402

KEY, OTHER = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))


def _client(web: Path | None = None, probe=None):
    pub = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
    pub.update({"kid": "k1", "use": "sig"})
    env = {"KSX_ENTERPRISE": "시험기업"}
    if web:
        env["PLATFORM_WEB"] = str(web)
    cfg = load(env)
    v = Verifier(cfg.issuer, "unused", [cfg.client], jwks={"keys": [pub]})
    return TestClient(build(cfg, verifier=v, probe=probe, store=Store(":memory:"))), cfg


def _tok(cfg, roles=(), key=KEY, **c):
    now = int(time.time())
    body = {"iss": cfg.issuer, "azp": cfg.client, "iat": now, "exp": now + 60, "sub": "s", "preferred_username": "u1",
            "enterpriseId": "E1", "siteId": "S1", "plantId": ["A1"], "realm_access": {"roles": list(roles)}, **c}
    body = {k: v for k, v in body.items() if v is not None}
    return {"Authorization": "Bearer " + jwt.encode(body, key, algorithm="RS256", headers={"kid": "k1"})}


def test_config_and_health_without_login():
    c, cfg = _client()
    r = c.get("/api/config").json()
    assert r["issuer"] == "http://localhost:8180/realms/ksx" and r["clientId"] == "ksx-portal" and r["enterprise"] == "시험기업"
    assert c.get("/api/health").json()["status"] == "ok"
    assert c.get("/api/nothing").status_code == 404


def test_config_env():
    cfg = load({"KSX_KC_PUBLIC": "http://srv:8180/", "KSX_KC_INTERNAL": "http://keycloak:8080", "KSX_REALM": "r2"})
    assert cfg.issuer == "http://srv:8180/realms/r2"
    assert cfg.jwks == "http://keycloak:8080/realms/r2/protocol/openid-connect/certs"


def test_me_requires_valid_token():
    c, cfg = _client()
    assert c.get("/api/me").status_code == 401
    for bad in (_tok(cfg, key=OTHER), _tok(cfg, azp="ksx-bod-gateway"), _tok(cfg, plantId=None), _tok(cfg, enterpriseId=None),
                _tok(cfg, exp=int(time.time()) - 10)):
        assert c.get("/api/me", headers=bad).status_code == 401, bad


def test_me_scope_from_token_only():
    c, cfg = _client()
    r = c.get("/api/me?enterprise=X&plant=Z", headers=_tok(cfg, plantId=["A2", "A1"])).json()
    assert r["scope"] == {"enterprise": "E1", "site": "S1", "plants": ["A1", "A2"]}     # 질의 문자열로 범위가 바뀌지 않음
    assert r["username"] == "u1"


def test_menu_by_role():
    c, cfg = _client()
    user = c.get("/api/me", headers=_tok(cfg, roles=["customer-reviewer"])).json()
    assert not user["admin"] and [g["id"] for g in user["menu"]] == ["home", "user"]
    onto = c.get("/api/me", headers=_tok(cfg, roles=["ontology-engineer"])).json()
    ids = {i["id"] for g in onto["menu"] for i in g["items"]}
    assert onto["admin"] and {"pipeline", "ontology", "system"} <= ids and not {"enterprise", "standardize"} & ids
    pm = c.get("/api/me", headers=_tok(cfg, roles=["pm"])).json()
    assert {i["id"] for i in pm["menu"][-1]["items"]} == {i["id"] for i in cfg.menu["groups"][-1]["items"]}   # pm은 관리 전부
    for g in pm["menu"]:
        for it in g["items"]:
            assert set(it) == {"id", "label", "icon", "path", "ready", "phase", "description"}   # roles 등 내부 값은 내지 않음
    for g in user["menu"]:
        for it in g["items"]:
            assert set(it) == {"id", "label", "icon", "path", "ready", "description"}   # 단계 번호(P2…)는 일반 사용자에게 내지 않음
    ready = {i["id"]: i["ready"] for g in pm["menu"] for i in g["items"]}
    assert ready["overview"] and ready["system"] and ready["agent"] and ready["kpi"] and ready["explore"] and ready["quality"] and ready["docs"] and not ready["pipeline"]


def test_menu_unique_and_phased():
    cfg = load({})
    items = [i for g in cfg.menu["groups"] for i in g["items"]]
    assert len({i["id"] for i in items}) == len(items) and len({i["path"] for i in items}) == len(items)
    assert all(i["phase"] in {f"P{n}" for n in range(1, 9)} for i in items)
    assert all(set(i.get("roles", [])) <= set(cfg.menu["admin_roles"]) for g in cfg.menu["groups"] if g.get("admin") for i in g["items"])
    menu, admin = menu_for(cfg.menu, [])
    assert not admin and all(g["id"] != "admin" for g in menu)


def test_services_admin_only():
    calls = []

    def probe(s, t):
        calls.append(s["id"])
        return {"id": s["id"], "label": s["label"], "group": s["group"], "ok": True, "optional": False, "ms": 1, "detail": "정상"}
    c, cfg = _client(probe=probe)
    assert c.get("/api/services").status_code == 401
    assert c.get("/api/services", headers=_tok(cfg, roles=["customer-reviewer"])).status_code == 403
    assert not calls
    r = c.get("/api/services", headers=_tok(cfg, roles=["infra-security"])).json()
    assert {s["id"] for s in r["services"]} == {s["id"] for s in cfg.menu["services"]} and "checked_at" in r


def test_health_probe_tcp_and_http():
    import socket
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    r = health.check([{"id": "a", "kind": "tcp", "host": "127.0.0.1", "port": port},
                      {"id": "b", "kind": "tcp", "host": "127.0.0.1", "port": 1, "optional": True},
                      {"id": "c", "kind": "http", "url": "http://127.0.0.1:1/x"}], timeout=1)
    srv.close()
    got = {s["id"]: s for s in r["services"]}
    assert got["a"]["ok"] and got["a"]["ms"] is not None
    assert not got["b"]["ok"] and got["b"]["optional"] and got["b"]["ms"] is None
    assert not got["c"]["ok"] and got["c"]["detail"]


def test_spa_serving():
    web = Path(tempfile.mkdtemp())
    c, _ = _client(web=web)
    assert c.get("/admin/system").status_code == 503                    # 빌드 없음
    (web / "index.html").write_text('<div id="root"></div>', encoding="utf-8")
    (web / "assets").mkdir()
    (web / "assets" / "a.js").write_text("x", encoding="utf-8")
    (web.parent / "secret.txt").write_text("s", encoding="utf-8")
    assert 'id="root"' in c.get("/admin/system").text                   # 화면 라우터 경로 → index.html
    assert c.get("/assets/a.js").text == "x"
    assert 'id="root"' in c.get("/../secret.txt").text                  # 폴더 밖 파일은 내지 않음
    assert c.get("/api/health").json()["web"] is True


def test_p2_proxy_to_chat_server():
    """P2 — /api/tool·/api/kpis·/api/chat 이 대화 서버로 사용자 토큰을 그대로 넘기고 결과·SSE를 그대로 돌려준다."""
    import threading
    import uvicorn
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse as J, StreamingResponse as S
    from starlette.routing import Route
    seen = []

    async def tool(req):
        b = await req.json()
        seen.append((req.headers.get("authorization"), b))
        return J({"server": b["server"], "tool": b["tool"], "ms": 3, "result": {"rows": [{"a": 1}]}})

    async def kpi_catalog(req):
        seen.append((req.headers.get("authorization"), "catalog"))
        return J({"months": ["2026-09"], "kpis": [{"id": "K01", "name": "생산량 달성률", "headline": "전체"}]})

    async def chat(req):
        async def gen():
            yield 'data: {"type": "delta", "text": "안녕"}\n\n'
            yield 'data: {"type": "final", "answer": "안녕", "verified": true}\n\n'
        return S(gen(), media_type="text/event-stream")
    async def quality(req):
        seen.append((req.headers.get("authorization"), "quality"))
        return J({"cleansing": [{"rule_id": "R01", "n": 3}], "shacl": []})
    async def docs(req):
        return J({"documents": [{"doc_id": "SOP-DC-001", "sections": ["1. 적용 범위"]}]})
    fake = Starlette(routes=[Route("/quality", quality), Route("/docs_catalog", docs), Route("/tool", tool, methods=["POST"]), Route("/chat", chat, methods=["POST"]), Route("/kpi_catalog", kpi_catalog)])
    import socket
    sk = socket.socket(); sk.bind(("127.0.0.1", 0)); port = sk.getsockname()[1]; sk.close()
    server = uvicorn.Server(uvicorn.Config(fake, host="127.0.0.1", port=port, log_level="error"))
    th = threading.Thread(target=server.run, daemon=True); th.start()
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.1)
    try:
        c, cfg = _client()
        cfg.chat = f"http://127.0.0.1:{port}"
        h = _tok(cfg, roles=["customer-reviewer"])
        assert c.post("/api/tool", json={"server": "ksx-kpi", "tool": "get_kpi", "args": {"kpi": "K01"}}).status_code == 401
        r = c.post("/api/tool", json={"server": "ksx-kpi", "tool": "get_kpi", "args": {"kpi": "K01"}}, headers=h).json()
        assert r["result"]["rows"] == [{"a": 1}] and seen[-1][0] == h["Authorization"]
        assert c.get("/api/kpis", headers=h).json()["kpis"][0]["headline"] == "전체" and seen[-1] == (h["Authorization"], "catalog")
        assert c.get("/api/quality").status_code == 401
        assert c.get("/api/quality", headers=h).json()["cleansing"][0]["rule_id"] == "R01" and seen[-1] == (h["Authorization"], "quality")
        assert c.get("/api/docs", headers=h).json()["documents"][0]["doc_id"] == "SOP-DC-001"
        body = c.post("/api/chat", json={"question": "q"}, headers=h).text
        assert '"type": "delta"' in body and '"type": "final"' in body
    finally:
        server.should_exit = True
        th.join(5)
    c, cfg = _client()
    cfg.chat = "http://127.0.0.1:1"
    h = _tok(cfg)
    assert c.post("/api/tool", json={"server": "ksx-kpi", "tool": "get_kpi", "args": {}}, headers=h).status_code == 503
    assert '"type": "error"' in c.post("/api/chat", json={"question": "q"}, headers=h).text


def test_conversations_per_user():
    """#136 — 대화 기록: 토큰 사용자 것만(다른 사용자는 404), 만들기·질문 추가·목록·이름 바꾸기·지우기, 근거 행은 20행까지."""
    c, cfg = _client()
    a, b = _tok(cfg, preferred_username="alice", plantId=["A1"]), _tok(cfg, preferred_username="bob")
    assert c.get("/api/conversations").status_code == 401
    cv = c.post("/api/conversations", json={"title": "  성형 OEE 하락 원인  "}, headers=a).json()
    assert cv["title"] == "성형 OEE 하락 원인" and cv["scope"] == ["A1"]
    t = {"question": "q1", "answer": "답 [R1]", "status": "ok", "ms": 1234, "check": {"ok": True},
         "sources": [{"n": 1, "server": "ksx-kpi", "tool": "get_kpi", "args": {"kpi": "K1"}, "row_count": 50, "rows": [{"i": i} for i in range(50)], "secret": "x"}]}
    assert c.post(f"/api/conversations/{cv['id']}/turns", json=t, headers=a).json() == {"seq": 1}
    assert c.post(f"/api/conversations/{cv['id']}/turns", json={**t, "question": "q2"}, headers=a).json() == {"seq": 2}
    got = c.get(f"/api/conversations/{cv['id']}", headers=a).json()
    assert [x["question"] for x in got["turns"]] == ["q1", "q2"] and got["turns"][0]["check"] == {"ok": True}
    s0 = got["turns"][0]["sources"][0]
    assert len(s0["rows"]) == 20 and s0["row_count"] == 50 and "secret" not in s0
    # 다른 사용자: 목록에 없고, 읽기·추가·이름·지우기 모두 404(있는지도 알리지 않음)
    assert c.get("/api/conversations", headers=b).json()["conversations"] == []
    assert c.get(f"/api/conversations/{cv['id']}", headers=b).status_code == 404
    assert c.post(f"/api/conversations/{cv['id']}/turns", json=t, headers=b).status_code == 404
    assert c.patch(f"/api/conversations/{cv['id']}", json={"title": "x"}, headers=b).status_code == 404
    assert c.delete(f"/api/conversations/{cv['id']}", headers=b).status_code == 404
    lst = c.get("/api/conversations", headers=a).json()["conversations"]
    assert len(lst) == 1 and lst[0]["n"] == 2
    assert c.patch(f"/api/conversations/{cv['id']}", json={"title": "새 이름"}, headers=a).json() == {"ok": True}
    assert c.get(f"/api/conversations/{cv['id']}", headers=a).json()["title"] == "새 이름"
    assert c.delete(f"/api/conversations/{cv['id']}", headers=a).json() == {"ok": True}
    assert c.get(f"/api/conversations/{cv['id']}", headers=a).status_code == 404
    # 같은 이름이라도 다른 기업이면 다른 사용자
    cv2 = c.post("/api/conversations", json={"title": "t"}, headers=a).json()
    assert c.get(f"/api/conversations/{cv2['id']}", headers=_tok(cfg, preferred_username="alice", enterpriseId="E2")).status_code == 404


def test_stt_engine_setting_and_fallback():
    """음성 입력(설계안 12절) — 엔진 설정은 관리 › 시스템 역할만, /api/stt는 주 서비스가 꺼져 있으면 대체(CPU)로, 키를 넘기고, 음성·글은 기록에 남기지 않는다."""
    import socket
    import threading
    import uvicorn
    from ksxstt.engine import MockEngine, Settings
    from ksxstt.server import build as stt_build
    from ksxstt.evaluate import cer, code_hit, score
    from ksxstt.engine import code_candidates, prompt_of

    eng = MockEngine(Settings(mock_text="DCM-83 설비 스펙아웃 사건은?", terms=["문장: DCM-02 설비의 스펙아웃 사건은?", "스펙아웃", "DCM-02", "DCM-03", "H261003A1"]))
    sk = socket.socket(); sk.bind(("127.0.0.1", 0)); port = sk.getsockname()[1]; sk.close()
    server = uvicorn.Server(uvicorn.Config(stt_build(engine=eng, key="sk1"), host="127.0.0.1", port=port, log_level="error"))
    th = threading.Thread(target=server.run, daemon=True); th.start()
    for _ in range(50):
        if server.started:
            break
        time.sleep(0.1)
    try:
        c, cfg = _client()
        cfg.stt_url, cfg.stt_fallback, cfg.stt_key = "http://127.0.0.1:1", f"http://127.0.0.1:{port}", "sk1"
        user, admin = _tok(cfg, roles=["customer-reviewer"]), _tok(cfg, roles=["infra-security"])
        assert c.get("/api/stt/config").status_code == 401
        assert c.get("/api/stt/config", headers=user).json()["engine"] == "whisper"
        r = c.post("/api/stt", content=b"\x1a\x45webm", headers={**user, "content-type": "audio/webm"})
        assert r.status_code == 200 and r.json()["text"].startswith("DCM-83") and r.json()["via"] == "fallback", r.text
        assert r.json()["candidates"] == [{"text": "DCM-83", "options": ["DCM-03", "DCM-02"]}]   # 코드 후보(자동 치환 없음)
        assert c.post("/api/stt", content=b"", headers=user).status_code == 400
        assert c.post("/api/stt", content=b"x" * (4 * 1024 * 1024 + 1), headers=user).status_code == 413
        # 관리: 일반 사용자는 못 바꾼다
        assert c.get("/api/admin/stt", headers=user).status_code == 403
        a = c.get("/api/admin/stt", headers=admin).json()
        assert a["engine"] == "whisper" and a["stats"]["fallback"] == 1 and a["fallback"]["ok"] and not a["primary"]["ok"]
        assert c.put("/api/admin/stt", json={"engine": "mock"}, headers=admin).status_code == 400   # 개발용은 화면에서 못 고름
        a = c.put("/api/admin/stt", json={"engine": "browser"}, headers=admin).json()
        assert a["engine"] == "browser" and a["updated_by"] == "E1/u1"
        cf = c.get("/api/stt/config", headers=user).json()
        assert cf["engine"] == "browser" and cf["external"] is True
        assert c.post("/api/stt", content=b"abc", headers=user).status_code == 409    # 브라우저 변환이면 서버는 받지 않음
        c.put("/api/admin/stt", json={"engine": "whisper"}, headers=admin)
        cfg.stt_key = "wrong"
        assert c.post("/api/stt", content=b"abc", headers=user).status_code == 400    # stt 키가 틀리면 거부(401 → 400)
        cfg.stt_fallback = ""
        assert c.post("/api/stt", content=b"abc", headers=user).status_code == 503
    finally:
        server.should_exit = True
        th.join(5)
    # 앞말은 한국어 문장·낱말만(코드 나열은 영문으로 끌고 감), 코드는 후보 목록으로
    st_ = Settings(terms=["문장: DCM-02 설비의 금형온도는?", "금형온도", "스펙아웃", "DCM-02", "H261003A1"])
    assert prompt_of(st_) == "DCM-02 설비의 금형온도는? 금형온도, 스펙아웃" and st_.codes == ["DCM-02", "H261003A1"]
    assert code_candidates("LOT H261003 A1과 DCM 02", st_.codes) == [{"text": "H261003 A1", "options": ["H261003A1"]}, {"text": "DCM 02", "options": ["DCM-02"]}]
    assert code_candidates("DCM-02와 SOP 조항", st_.codes) == []
    # 평가 지표
    assert cer("DCM-02 설비 금형온도", "DCM 02 설비 금형 온도") == 0 and code_hit("H261003A1", "에이치 H261003 A1")
    sents = {"q1": {"text": "가나다라 AB-01", "codes": ["AB-01"]}}
    sm = score(sents, [{"speaker": "s1", "id": "q1", "text": "가나다마 AB 01", "ms": 500}])
    assert sm["cer"] == 0.125 and sm["code"] == 1.0 and sm["pass"]["p50"] and not sm["pass"]["cer"]


def test_g1_no_company_values():
    """원칙 G1 — 플랫폼 코드·메뉴에 특정 기업 값(가상기업 이름·공장 코드)을 두지 않는다."""
    bad = ("IMPIX", "impix")
    for base in ("services/platform/api", "services/platform/web/src", "services/stt", "install"):
        for p in Path(ROOT, base).rglob("*"):
            if p.is_file() and p.suffix in {".py", ".yaml", ".ts", ".tsx", ".css", ".sh"}:
                t = p.read_text(encoding="utf-8")
                assert not any(b in t for b in bad), p


if __name__ == "__main__":     # 맨 끝에 둔다
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
