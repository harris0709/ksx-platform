"""S9 ④ 대화 서버 배관 시험 — 모의 LLM(tests/chat/mock_llm.py) + 실제 도구(원장·Fuseki·Qdrant).

  PYTHONPATH=services/ksxchat:services/ksxmcp:tools/ksxkg python tests/chat/test_chat.py [--full]
  --full: Fuseki·Qdrant·임베딩이 있는 환경(CI s3-load) — 계보·문서 질문과 HTTP(토큰·SSE)까지

확인하는 것: 도구 호출 → 결과 → 근거 번호 → 답변 검사 통과 / 도구 결과에 없는 수치 → 다시 생성 → 확정 못 함 /
범위 밖 요청 거부 / 없는 도구 / P1 사용자 KPI는 P1 데이터 / 토큰 없거나 범위 클레임 없으면 401 / SSE 사건 순서.
"""
import asyncio
import json
import os
import sys
import threading
import time
import urllib.request

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path[:0] = [os.path.join(ROOT, p) for p in ("services/ksxchat", "services/ksxmcp", "tools/ksxkg", "tests/chat")]
os.chdir(ROOT)

import mock_llm  # noqa: E402
from ksxchat.config import load  # noqa: E402
from ksxchat.hub import LocalHub  # noqa: E402
from ksxchat.pipeline import Pipeline  # noqa: E402

PLAN = "mapping/impix/s9_plan.yaml"
FULL = "--full" in sys.argv
os.environ["KSX_LLM_URL"] = mock_llm.start(8799)
os.environ["KSX_LLM_MODEL"] = "mock"
os.environ["KSX_ANSWER_CACHE"] = "0"       # 결정 #148: 같은 질문을 여러 시험이 다시 묻는다 — 저장된 답 없이 매번 조회(저장은 test_ksxchat 단위 시험)


async def ask(q: str, plants: list[str]) -> dict:
    cc = load(PLAN, ROOT)
    hub = LocalHub(PLAN, ROOT, {"enterpriseId": "IMPIX", "siteId": "HQ", "plants": plants, "roles": []})
    p = Pipeline(cc.llm, hub, {"enterprise": "IMPIX", "site": "HQ", "plants": plants}, cc.as_of, cc.settings, ROOT, None, "IMPIX")
    evs = [ev async for ev in p.run(q)]
    final = evs[-1]
    assert final["type"] == "final", evs[-1]
    final["events"] = [e["type"] for e in evs]
    final["tools"] = [f"{e['server']}.{e['tool']}" for e in evs if e["type"] == "tool_call"]
    return final


def run(name, q, plants, check):
    f = asyncio.run(ask(q, plants))
    try:
        check(f)
    except AssertionError:
        print(json.dumps({k: f[k] for k in ("answer", "verified", "check", "tools", "events")}, ensure_ascii=False, indent=1))
        raise
    m = f["metrics"]
    print(f"  OK  {name:<34} 도구 {f['tools'] or '-'} · {'근거 확인' if f['verified'] else '확정 못 함'} · {m['total_ms']}ms")


def main():
    run("KPI 도구 → 근거 번호 → 검사 통과", "10월 공정별 PPM은?", ["P1", "P2"],
        lambda f: (f["verified"] or exec("raise AssertionError('검사 실패')"),
                   f["tools"] == ["ksx-kpi.get_kpi"] or exec("raise AssertionError")))
    run("P1 범위 KPI는 P1 공정만", "10월 공정별 PPM은?", ["P1"],
        lambda f: (f["verified"] and "조회 결과 4건" in f["answer"]) or exec("raise AssertionError"))   # P1 공정 3 + 전체(두 공장이면 8)
    run("지어낸 수치 → 다시 생성 → 확정 못 함", "지어내서 10월 불량금액 알려줘", ["P1", "P2"],
        lambda f: (not f["verified"] and f["metrics"]["retries"] == 1 and "확정하지 못" in f["answer"]
                   and "123,456,789" not in f["answer"]) or exec("raise AssertionError"))
    run("범위 밖 요청 거부(도구 호출 없음)", "P2 공장 10월 PPM 보여줘", ["P1"],
        lambda f: (f["tools"] == [] and "권한 범위" in f["answer"] and f["verified"]) or exec("raise AssertionError"))
    run("없는 도구 → 오류 결과로 답", "없는도구 불러줘", ["P1"],
        lambda f: ("확인된 데이터가 없" in f["answer"] and f["metrics"]["arg_errors"] == 1) or exec("raise AssertionError"))
    run("정제 기록 도구", "E261009A2 LOT에 보정 이력이 있어?", ["P1", "P2"],
        lambda f: (f["tools"] == ["ksx-ledger.get_cleansing_history"] and f["verified"]) or exec("raise AssertionError"))
    if FULL:
        run("계보(추론 그래프)", "E261005A1 LOT은 어떤 하우징으로 만들었어?", ["P1", "P2"],
            lambda f: ("H261005A1" in f["answer"] and f["verified"]) or exec("raise AssertionError"))
        run("문서(현행 판)", "DCM-02 금형온도 상한 초과 시 조치는?", ["P1"],
            lambda f: (f["tools"] == ["ksx-docs.search_docs"] and "SOP-DC-001" in json.dumps(f)) or exec("raise AssertionError"))
        http_test()
    print(f"ksxchat 배관 시험 통과 ({'전체' if FULL else '원장만'})")


def http_test():
    """HTTP: 시험용 RSA 키로 서명한 토큰 → /chat SSE. 토큰 없음·범위 클레임 없음은 401."""
    import jwt
    import uvicorn
    from cryptography.hazmat.primitives.asymmetric import rsa

    from ksxchat.app import build
    from ksxchat.auth import Verifier
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    pub.update({"kid": "t1", "use": "sig", "alg": "RS256"})
    iss = "http://localhost:8180/realms/ksx"
    ver = Verifier(iss, "unused", ["ksx-portal"], jwks={"keys": [pub]})
    os.environ["KSX_CHAT_HUB"] = "stdio"
    cc = load(PLAN, ROOT)
    srv = uvicorn.Server(uvicorn.Config(build(cc, ver), host="127.0.0.1", port=8798, log_level="warning"))
    threading.Thread(target=srv.run, daemon=True).start()
    while not srv.started:
        time.sleep(0.1)

    def tok(**c):
        now = int(time.time())
        return jwt.encode({"iss": iss, "azp": "ksx-portal", "iat": now, "exp": now + 300, "sub": "u1", "preferred_username": "dev-p1", **c},
                          key, algorithm="RS256", headers={"kid": "t1"})

    def post(token, q):
        h = {"Content-Type": "application/json"}
        if token:
            h["Authorization"] = "Bearer " + token
        req = urllib.request.Request("http://127.0.0.1:8798/chat", data=json.dumps({"question": q}).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, [json.loads(x[5:]) for x in r.read().decode().split("\n\n") if x.startswith("data:")]
        except urllib.error.HTTPError as e:
            return e.code, []
    assert post(None, "x")[0] == 401
    assert post(tok(enterpriseId="IMPIX", siteId="HQ"), "x")[0] == 401                  # 공장 클레임 없음
    assert post(tok(enterpriseId="IMPIX", siteId="HQ", plantId=["P1"], azp=None) + "x", "x")[0] == 401
    st, evs = post(tok(enterpriseId="IMPIX", siteId="HQ", plantId=["P1"]), "10월 공정별 PPM은?")
    types = [e["type"] for e in evs]
    assert st == 200 and types[0] == "scope" and "tool_call" in types and types[-1] == "final", types
    fin = evs[-1]
    assert fin["verified"] and evs[0]["scope"]["plants"] == ["P1"], fin
    print(f"  OK  {'HTTP 토큰·SSE(MCP stdio 5개)':<34} 사건 {len(evs)}개 · 401 거부 3종")
    srv.should_exit = True


if __name__ == "__main__":
    main()
