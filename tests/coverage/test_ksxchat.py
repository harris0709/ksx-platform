"""ksxchat(S9 ④ 대화 서버) 회귀 시험 — 저장소·LLM 없이: 답변 검사 규칙, 토큰 검증(시험용 RSA 키), 도구 이름 변환, 시스템 지시.
배관 시험(모의 LLM + 실제 도구)은 tests/chat/test_chat.py(CI s3-load)."""
import json
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path[:0] = [os.path.join(ROOT, p) for p in ("services/ksxchat", "services/ksxmcp", "tools/ksxkg")]

from ksxchat import check  # noqa: E402
from ksxchat.hub import fn_name, openai_tools, split_fn  # noqa: E402

SRC = [{"rows": [{"OperationID": "A200", "amount": 6837719.0, "share_pct": 60.3}], "provenance": {"as_of": "2026-10-20 17:00"}},
       {"rows": [{"dim": "전체", "value": 400.04}], "provenance": {}}]


def test_check_numbers_and_citations():
    ok = check.check("10월 불량금액 1위는 A200 공정 6,837,719원(60.3%)입니다[R1]. 공정 PPM은 400입니다[R2].", SRC)
    assert ok["ok"], ok
    assert check.check("A200 불량금액은 6.84백만 원입니다[R1].", SRC)["ok"]            # 단위 환산·반올림
    bad = check.check("A200 불량금액은 7,200,000원입니다[R1].", SRC)
    assert not bad["ok"] and bad["unsupported"] == [7200000.0]
    assert not check.check("A200 불량금액은 6,837,719원입니다.", SRC)["ok"]              # 근거 번호 없음
    assert not check.check("6,837,719원입니다[R3].", SRC)["ok"]                         # 없는 근거 번호
    assert check.check("확인된 데이터가 없습니다.", [{"rows": []}])["ok"]
    assert not check.check("불량은 1,234건입니다[R1].", [{"rows": []}])["ok"]          # 결과 없이 단정
    # 날짜·시각·ID는 수치로 보지 않는다
    assert check.answer_numbers("2026-10-20 17:00 기준 E261005A1·SO260928001·DCM-02 설비, 2026년 10월") == []
    assert check.check("기준 2026-10-20, LOT E261005A1은 H261005A1을 투입했습니다[R1].", SRC)["ok"]


def test_check_group_separators():
    # 실측(gpt-oss-20b): "3\u202f125 PPM" — 좁은 공백 천 단위가 "125"로 잘려 확정 실패하던 문제
    src = [{"rows": [{"dim": "P100", "value": 3125}, {"dim": "P200", "value": 4806.687565308255},
                     {"dim": "P300", "value": 11549.769004619908}]}]
    for sep in (",", "\u202f", "\u00a0", "\u2009"):
        t = f"P100 3{sep}125 PPM, P200 4{sep}806.69 PPM, P300 11{sep}549.77 PPM입니다[R1]."
        assert check.check(t, src)["ok"], sep
    assert check.answer_numbers("공정 A\u2011200, 2\u202f000\u202f000원") == [2000000.0]
    assert check.answer_numbers("3개 공정 125건") == [125.0]                      # 숫자 사이 공백이 아니면 그대로


def test_compact_limits():
    big = {"rows": [{"i": i, "t": "x" * 50} for i in range(500)], "provenance": {"q": "s"}, "scope": {}}
    s = json.loads(check.compact(big, 40, 3000))
    assert s["row_count"] == 500 and s["truncated"] and len(s["rows"]) <= 40
    assert len(check.compact(big, 40, 3000)) <= 3000
    assert json.loads(check.compact({"error": {"code": "not_found", "message": "x"}}, 40, 3000))["error"]["code"] == "not_found"


def test_tool_names():
    assert fn_name("ksx-ledger", "sql_query") == "ksx_ledger__sql_query"
    assert split_fn("ksx_ledger__sql_query") == ("ksx-ledger", "sql_query")
    t = openai_tools({"ksx-kpi": {"get_kpi": {"name": "get_kpi", "description": "d", "inputSchema": {"type": "object"}}}})
    assert t[0]["function"]["name"] == "ksx_kpi__get_kpi" and t[0]["type"] == "function"


def test_token_verification():
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa

    from ksxchat.auth import AuthError, Verifier, scope_claims
    key, other = (rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2))
    pub = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    pub.update({"kid": "k1", "use": "sig"})
    iss = "http://localhost:8180/realms/ksx"
    v = Verifier(iss, "unused", ["ksx-portal"], jwks={"keys": [pub]})

    def tok(k=key, **c):
        now = int(time.time())
        body = {"iss": iss, "azp": "ksx-portal", "iat": now, "exp": now + 60, "sub": "s", "preferred_username": "dev-p1",
                "enterpriseId": "IMPIX", "siteId": "HQ", "plantId": ["P1"], **c}
        return jwt.encode({k2: v2 for k2, v2 in body.items() if v2 is not None}, k, algorithm="RS256", headers={"kid": "k1"})
    assert v.verify(tok()) == {"enterpriseId": "IMPIX", "siteId": "HQ", "plants": ["P1"], "roles": [], "user": "dev-p1"}
    assert v.verify(tok(plantId=["P2", "P1"]))["plants"] == ["P1", "P2"]
    for bad in (tok(k=other), tok(iss="http://evil/realms/ksx"), tok(exp=int(time.time()) - 10), tok(azp="ksx-bod-gateway"),
                tok(plantId=None), tok(enterpriseId=None)):
        try:
            v.verify(bad)
            raise AssertionError("거부해야 함")
        except AuthError:
            pass
    assert scope_claims({"enterpriseId": "IMPIX", "siteId": "HQ", "plants": ["P2"], "plantId": "P1"})["plants"] == ["P1", "P2"]


def test_system_prompt_scope():
    from ksxchat.pipeline import Pipeline

    class H:
        schemas = {}
    p = Pipeline(None, H(), {"site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00", ent="IMPIX")
    s = p.system(["Lot(로트)"])
    assert "공장 P1" in s and '"오늘"=2026-10-20' in s and '"지난달"=2026-09' in s and "Lot(로트)" in s
    assert "권한 범위(P1) 밖" in s and "ksx_kpi__get_kpi" in s
    p2 = Pipeline(None, H(), {"site": "HQ", "plants": ["P1"]}, "2027-01-05 09:00", ent="IMPIX")
    assert '"지난달"=2026-12' in p2.system([])


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
