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


def _impix_settings():
    """IMPIX 계획의 대화 설정(회사 값·KPI 카탈로그 포함 — PB-008 뒤 Settings() 기본에는 회사 값이 없다).
    보조 층(③)은 켠다 — 공통에서 뺐지만(결정 #119) 소형 모델용 층으로 보관하므로 그 문구·검사도 계속 시험한다."""
    import yaml as _y
    from ksxchat.pipeline import Settings
    s = Settings.from_plan(_y.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9_plan.yaml"), encoding="utf-8")))
    s.aux_prompt = s.aux_checks = True
    return s


def _company_text() -> str:
    """지시문 = 틀(pipeline.SYSTEM) + 회사 값(PB-008) — 지시문 문구를 보는 시험은 둘을 함께 본다."""
    import yaml as _y
    v = _y.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9", "company_values.yaml"), encoding="utf-8"))
    return "\n".join(map(str, v["prompt"].values()))           # 모델이 보는 값만(주석 제외)


SRC = [{"rows": [{"OperationID": "A200", "amount": 6837719.0, "share_pct": 60.3}], "provenance": {"as_of": "2026-10-20 17:00"}},
       {"rows": [{"dim": "전체", "value": 400.04}], "provenance": {}}]


def test_check_numbers_and_citations():
    ok = check.check("10월 불량금액 1위는 A200 공정 6,837,719원(60.3%)입니다[R1]. 공정 PPM은 400입니다[R2].", SRC)
    assert ok["ok"], ok
    assert check.check("A200 불량금액은 6.84백만 원입니다[R1].", SRC)["ok"]            # 단위 환산·반올림
    bad = check.check("A200 불량금액은 7,200,000원입니다[R1].", SRC)
    assert not bad["ok"] and bad["unsupported"] == [7200000.0]
    fixed = check.check("A200 불량금액은 6,837,719원입니다.", SRC)                      # 근거 번호 없음 — 수가 결과에 있으면 붙여 통과(E1, #70)
    assert fixed["ok"] and fixed["text"] == "A200 불량금액은 6,837,719원입니다[R1]." and fixed["attached"][0]["cites"] == [1]
    assert not check.check("6,837,719원입니다[R3].", SRC)["ok"]                         # 없는 근거 번호
    assert check.check("확인된 데이터가 없습니다[R1].", [{"rows": []}])["ok"]          # '없음'은 성공한 0행 + 근거 번호(2-2)
    assert not check.check("불량은 1,234건입니다[R1].", [{"rows": []}])["ok"]          # 결과 없이 단정
    # 날짜·시각·ID는 수치로 보지 않는다
    assert check.answer_numbers("2026-10-20 17:00 기준 E261005A1·SO260928001·DCM-02 설비, 2026년 10월") == []
    lots = SRC + [{"rows": [{"LotID": "E261005A1", "ConsumedLotID": "H261005A1"}]}]
    assert check.check("기준 2026-10-20, LOT E261005A1은 H261005A1을 투입했습니다[R3].", lots)["ok"]       # 날짜·ID는 수치가 아님
    assert "근거에 없는 식별자: H261005A2" in check.check("LOT E261005A1은 H261005A2를 투입했습니다[R3].", lots)["problems"]   # 결정 #72


def test_check_group_separators():
    # 실측(gpt-oss-20b): "3\u202f125 PPM" — 좁은 공백 천 단위가 "125"로 잘려 확정 실패하던 문제
    src = [{"rows": [{"dim": "P100", "value": 3125}, {"dim": "P200", "value": 4806.687565308255},
                     {"dim": "P300", "value": 11549.769004619908}]}]
    for sep in (",", "\u202f", "\u00a0", "\u2009"):
        t = f"P100 3{sep}125 PPM, P200 4{sep}806.69 PPM, P300 11{sep}549.77 PPM입니다[R1]."
        assert check.check(t, src)["ok"], sep
    assert check.answer_numbers("공정 A\u2011200, 2\u202f000\u202f000원") == [2000000.0]
    assert sorted(check.answer_numbers("3개 공정 125건")) == [3.0, 125.0]          # 숫자 사이 공백이 아니면 그대로, 단위 붙은 한 자리도 수치(12-04)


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
    p = Pipeline(None, H(), {"site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00", settings=_impix_settings(), repo=ROOT, ent="IMPIX")
    s = p.system(["Lot(로트)"])
    assert "공장 P1" in s and '"오늘"=2026-10-20' in s and '"지난달"=2026-09' in s and "Lot(로트)" in s
    assert "권한 범위(P1) 밖" in s and "ksx_kpi__get_kpi" in s
    p2 = Pipeline(None, H(), {"site": "HQ", "plants": ["P1"]}, "2027-01-05 09:00", settings=_impix_settings(), repo=ROOT, ent="IMPIX")
    assert '"지난달"=2026-12' in p2.system([])



# ------------------------------------------------------------------ 파이프라인 보완(④ PC 실측 2026-12-01)
class _LLM:
    """정해 둔 응답을 차례로 — 각 응답은 텍스트(str) 또는 도구 호출 (이름, 인자)."""
    model = "fake"

    def __init__(self, script):
        self.script, self.seen = list(script), []

    def stream_turn(self, messages, tools=None, **kw):
        self.seen.append((json.loads(json.dumps(messages)), tools is not None))
        r = self.script.pop(0) if self.script else ""
        if isinstance(r, tuple):
            yield ("message", {"content": None, "tool_calls": [{"id": f"c{len(self.seen)}", "type": "function",
                                                                 "function": {"name": r[0], "arguments": json.dumps(r[1])}}]}, {"ms": 1})
        else:
            if r:
                yield ("delta", r)
            yield ("message", {"content": r}, {"ms": 1})


class _Hub:
    schemas = {"ksx-docs": {"search_docs": {"name": "search_docs", "description": "d", "inputSchema": {"type": "object"}}},
               "ksx-kpi": {"get_kpi": {"name": "get_kpi", "description": "k", "inputSchema": {"type": "object"}}}}

    def __init__(self):
        self.calls = []

    async def call(self, srv, tool, args):
        self.calls.append((srv, tool, args))
        return {"rows": [{"doc_id": "SOP-DC-001", "text": "x" * 3000, "value": 3125}], "provenance": {}}


def _run(script, q="질문", **settings):
    import asyncio

    from ksxchat.pipeline import Pipeline, Settings
    llm, hub = _LLM(script), _Hub()
    p = Pipeline(llm, hub, {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                 Settings(hints=False, log_dir="/tmp/ksxchat-test", **settings), ROOT)

    async def go():
        return [ev async for ev in p.run(q)]
    evs = asyncio.run(go())
    return evs[-1], llm, hub


def test_pipeline_nudges_answer_without_tools():
    # 실측 Q-SC02-23: 도구 없이 테이블 이름·LOT을 지어낸 답이 '근거 확인'으로 나가던 문제
    fin, llm, hub = _run(["ERP Inventory 테이블의 H‑12345 LOT입니다.", ("ksx_kpi__get_kpi", {"kpi": "QM05"}), "P100 PPM은 3,125입니다[R1]."])
    assert hub.calls == [("ksx-kpi", "get_kpi", {"kpi": "QM05"})] and fin["verified"] and "3,125" in fin["answer"]
    assert "[안내] 아직 도구를 부르지 않았습니다" in llm.seen[1][0][-1]["content"]
    # 범위 밖 거절은 도구 없이 답해도 된다
    fin, llm, hub = _run(["요청하신 P2 데이터는 권한 범위(P1) 밖이라 조회할 수 없습니다."])
    assert not hub.calls and fin["verified"] and len(llm.seen) == 1
    # 되돌린 뒤에도 도구 없이 지어내면 검사에서 막는다 — 결정 #83-G: 막기 전에 도구를 남긴 채 한 번 더 되돌린다(다시 조회)
    fin, llm, _ = _run(["Inventory 테이블 기준 입고 상태입니다.", "Inventory 테이블 기준 입고 상태입니다.", "그래도 입고입니다.",
                        "끝까지 입고입니다."])
    assert not fin["verified"] and "도구를 부르지 않고" in fin["answer"]
    assert "[검사 결과] 이 답은 확정할 수 없습니다" in llm.seen[2][0][-1]["content"] and llm.seen[2][1]   # 다시 조회 — 도구 있음
    assert not llm.seen[3][1]                                                                            # 다시 쓰기 — 도구 없음


def test_pipeline_empty_answer_and_step_limit():
    # 실측 6건: 도구 6번을 다 쓰고 빈 답 → '근거 확인'으로 집계되던 문제
    calls = [("ksx_docs__search_docs", {"query": f"q{i}"}) for i in range(6)]
    fin, llm, hub = _run(calls + ["", "문서 SOP-DC-001이 있습니다[R1]."], max_same_tool=9, max_steps=6)
    assert len(hub.calls) == 6 and fin["answer"].startswith("문서") and fin["verified"]
    assert any("도구 사용 한도" in m["content"] for m in llm.seen[6][0] if m["role"] == "user")
    assert llm.seen[6][1] is False                                         # 한도 뒤에는 도구 없이
    fin, _, _ = _run([("ksx_docs__search_docs", {"query": "a"}), "", ""])
    assert not fin["verified"] and "빈 답변" in fin["answer"]


def test_pipeline_repeat_and_cap_and_trim():
    # 실측: search_docs 5번 반복 → 문맥 16k 초과(LLM 400)
    same = ("ksx_docs__search_docs", {"query": "보전 주기"})
    fin, llm, hub = _run([same, same, ("ksx_docs__search_docs", {"query": "b"}), ("ksx_docs__search_docs", {"query": "c"}),
                          ("ksx_docs__search_docs", {"query": "d"}), "확인된 데이터가 없습니다."], max_context_chars=5000)
    assert len(hub.calls) == 3                                             # 반복 1번 막음 + 3번 상한
    tool_msgs = [m for m in llm.seen[-1][0] if m["role"] == "tool"]
    assert "같은 호출을 되풀이" in tool_msgs[1]["content"] and "3번까지" in tool_msgs[4]["content"]
    assert "문맥 상한으로 줄임" in tool_msgs[0]["content"] and sum(len(m["content"]) for m in tool_msgs) <= 5000 + 3500


def test_pipeline_kpi_list_in_system():
    from ksxchat.pipeline import Pipeline, Settings
    p = Pipeline(_LLM([]), _Hub(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                 Settings(kpi_catalog="mapping/impix/s1/kpi_catalog.yaml"), ROOT)
    s = p.system([])
    assert "QM05 공정 불량률(공정 PPM)[공정]" in s and "SC05 제조 리드타임[품목]" in s and 'ksx."Lot"' in s


def test_check_question_numbers_and_empty():
    src = [{"rows": [{"n": 2, "first": "2026-10-03 10:00"}]}]
    assert check.check("관리상한 3.5 mm/s를 넘은 것은 2회입니다[R1].", src, "CNC-03 진동이 관리상한(3.5 mm/s)을 넘은 횟수는?")["ok"]
    assert not check.check("관리상한 4.5 mm/s를 넘었습니다[R1].", src, "관리상한(3.5 mm/s)")["ok"]
    assert check.check("  ", src)["problems"] == ["빈 답변"]
    assert not check.check("Inventory 테이블 기준 입고 상태입니다.", [])["ok"]
    assert check.check("확인된 데이터가 없습니다.", [])["ok"]


def test_check_derived_numbers():
    # 2차 실측: 알람 113건(행 수)·양품 합계 726·생산−불량이 '근거 없는 수치'로 막히던 문제
    rows = [{"LotID": "L1", "ProducedQuantity": 200, "DefectQuantity": 6}, {"LotID": "L2", "ProducedQuantity": 190, "DefectQuantity": 8},
            {"LotID": "L3", "ProducedQuantity": 200, "DefectQuantity": 0}]
    src = [{"rows": rows}]
    assert check.check("LOT은 3개이고 생산 합계는 590개입니다[R1].", src)["ok"]
    assert not check.check("L1 양품은 194개입니다[R1].", src)["ok"]                      # 계산 재료(200·6)를 답에 보이지 않은 값 — 검산 불가(결정 #49)
    mode = [{"rows": [{"m": "ONLINE", "n": 1146}, {"m": "LOCAL", "n": 99}]}]
    assert check.check("온라인 비율은 92.05%입니다[R1].", mode)["ok"]                    # 구성비
    assert not check.check("L1 양품률은 77.7%입니다[R1].", src)["ok"]                     # 여러 단계 계산은 만들지 않음


def test_pipeline_retry_after_error_or_rows():
    # 2차 실측: 열 이름 오류 한 번 뒤 바로 "데이터 없음"(SC02-22), KPI 9행을 받고도 "데이터 없음"(SC02-21)
    class Err(_Hub):
        async def call(self, srv, tool, args):
            self.calls.append((srv, tool, args))
            if args.get("kpi") == "bad":
                return {"error": {"code": "invalid_args", "message": "열 없음"}}
            return {"rows": [{"value": 3125}], "provenance": {}}
    import asyncio

    from ksxchat.pipeline import Pipeline, Settings
    llm = _LLM([("ksx_kpi__get_kpi", {"kpi": "bad"}), "확인된 데이터가 없습니다.", ("ksx_kpi__get_kpi", {"kpi": "QM05"}),
                "확인된 데이터가 없습니다.", "P100 PPM은 3,125입니다[R2]."])
    p = Pipeline(llm, Err(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                 Settings(hints=False, log_dir="/tmp/ksxchat-test"), ROOT)

    async def go():
        return [ev async for ev in p.run("q")]
    fin = asyncio.run(go())[-1]
    users = [m["content"] for m in llm.seen[-1][0] if m["role"] == "user"]
    assert any("오류였습니다" in u for u in users)                                     # 첫 번째 되돌림(오류)
    # 되돌림은 한 번만이지만, 두 번째 '없음'은 성공한 0행 근거가 없어(R2는 1행) 검사가 막고 다시 답하게 한다(2-2 근본 조치)
    assert fin["verified"] and fin["answer"].startswith("P100 PPM은 3,125")
    llm2 = _LLM([("ksx_kpi__get_kpi", {"kpi": "QM05"}), "확인된 데이터가 없습니다.", "P100 PPM은 3,125입니다[R1]."])
    p2 = Pipeline(llm2, Err(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                  Settings(hints=False, log_dir="/tmp/ksxchat-test"), ROOT)

    async def go2():
        return [ev async for ev in p2.run("q")]
    fin2 = asyncio.run(go2())[-1]
    assert fin2["verified"] and "3,125" in fin2["answer"]
    assert "행이 1개 있는데" in [m for m in llm2.seen[-1][0] if m["role"] == "user"][-1]["content"]


def test_pipeline_sql_not_capped():
    calls = [("ksx_ledger__sql_query", {"sql": f"select {i}"}) for i in range(5)]

    class H(_Hub):
        schemas = {**_Hub.schemas, "ksx-ledger": {"sql_query": {"name": "sql_query", "description": "s", "inputSchema": {"type": "object"}}}}
    import asyncio

    from ksxchat.pipeline import Pipeline, Settings
    hub = H()
    p = Pipeline(_LLM(calls + ["값은 3,125입니다[R5]."]), hub, {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                 Settings(hints=False, log_dir="/tmp/ksxchat-test"), ROOT)

    async def go():
        return [ev async for ev in p.run("q")]
    asyncio.run(go())
    assert len(hub.calls) == 5


def test_dictionary_link_and_render():
    # 근본 원인(2차 실측): 원장 구조·코드를 모른 채 SQL을 짐작 — 질문 해석 단계에서 사전을 붙인다
    from ksxchat.dictionary import Dictionary
    d = Dictionary(ROOT)
    assert d.link("MES에서는 보류(H)인데 ERP에서 입고·출하된 LOT은?")[0] == "Lot"
    assert d.link("금형온도 상한 초과 알람(A101)의 발생 횟수와 시간대 분포는?")[0] == "Alarm"     # 원천 알람 코드 A101
    assert "ProductionOrder" in d.link("계획 시작일보다 첫 착공이 늦은 제조오더는?")             # 현장 용어(S1): 제조오더 = 생산지시
    assert d.link("규격 이탈 측정값을 검증결과코드로 분류하면 몇 건씩인가?") == ["TraceParameter"]
    assert d.link("DCM-02 고장의 원인 코드와 정지시간은?")[0] == "EquipmentState"     # 코드 이름(SKOS): DOWN 정지(고장) — 알람이 아니라 설비상태
    assert d.link("사용 중인 다이캐스팅기 목록과 제조사·도입일은?") == ["Equipment"]     # 원천 코드명(S1): MES EQP_GRP DCM 다이캐스팅기
    txt = d.render("Lot", {"sql_tables": {'ksx."Lot"': ["LotSequenceNo", "EnterpriseID", "LotID", "LotState", "ProducedQuantity"]},
                           "code_values": {"LotState": ["HOLD 보류 [원천 MES LOT_STAT H]", "RELEASE 해제 [원천 MES LOT_STAT W]"]}})
    assert 'ksx."Lot": LotID(로트식별자)' in txt and "LotState(로트상태){HOLD 보류 [원천 MES LOT_STAT H] | RELEASE 해제 [원천 MES LOT_STAT W]}" in txt
    assert "LotSequenceNo" not in txt and "ProductionOrderID, ProductionOrderSequence → ProductionOrder" in txt
    lot = d.render("Lot", {"sql_tables": {'ksx."Lot"': ["ProducedQuantity", "DefectQuantity"]}})
    assert "ProducedQuantity(생산수량)[MES: 생산수량 = 양품 + 불량" in lot and "cur_qty" not in lot and "tb_" not in lot   # S2 명세의 열 뜻(결정 #48: 표준 정의) — 원천 열·테이블 이름은 빼고(원칙 D5, 결정 #72)


def test_pipeline_puts_dictionary_in_system():
    class H(_Hub):
        schemas = {**_Hub.schemas, "ksx-ontology": {"get_noun_card": {"name": "get_noun_card", "description": "n", "inputSchema": {"type": "object"}}}}

        async def call(self, srv, tool, args):
            self.calls.append((srv, tool, args))
            if tool == "get_noun_card":
                return {"rows": [{"noun": args["noun"]}], "provenance": {"sql_tables": {'ksx."Lot"': ["LotID", "LotState"]},
                                                                         "code_values": {"LotState": ["HOLD 보류 [원천 MES LOT_STAT H]"]}}}
            return await super().call(srv, tool, args)
    import asyncio

    from ksxchat.pipeline import Pipeline, Settings
    llm, hub = _LLM(["보류 LOT은 없습니다. 확인된 데이터가 없습니다."]), H()
    p = Pipeline(llm, hub, {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                 Settings(hints=False, log_dir="/tmp/ksxchat-test"), ROOT)

    async def go():
        return [ev async for ev in p.run("MES 보류(H) LOT은?")]
    evs = asyncio.run(go())
    sysmsg = llm.seen[0][0][0]["content"]
    assert "[데이터 사전" in sysmsg and "LotState(로트상태){HOLD 보류 [원천 MES LOT_STAT H]}" in sysmsg
    assert next(e for e in evs if e["type"] == "hints")["dictionary"][0] == "Lot"
    assert all(c[1] == "get_noun_card" for c in hub.calls)                     # 사전 조회는 근거([R])로 세지 않는다


def test_stdio_hub_closes_from_another_task():
    """허브는 한 요청 작업에서 열고 30분 뒤 다른 요청 작업에서 닫힌다 — 닫기가 오류·멈춤 없이 끝나야 한다(2026-12-03 PC)."""
    try:
        import mcp  # noqa: F401
    except ImportError:
        print("SKIP mcp 없음"); return
    import asyncio

    from ksxchat.hub import StdioHub
    claims = {"enterpriseId": "IMPIX", "siteId": "HQ", "plants": ["P1"], "roles": []}

    async def go():
        box = {}

        async def opener():
            box["h"] = await StdioHub(os.path.join(ROOT, "mapping/impix/s9_plan.yaml"), ROOT, claims, servers=["ksx-ontology"]).start()
        await asyncio.create_task(opener())
        h = box["h"]
        assert h.alive and h.schemas["ksx-ontology"]
        r = await h.call("ksx-ontology", "list_nouns", {}) if "list_nouns" in h.schemas["ksx-ontology"] else {}
        assert "error" not in r or r["error"].get("code") != "unavailable"
        await asyncio.wait_for(asyncio.create_task(h.close()), 30)
        assert not h.alive
        assert (await h.call("ksx-ontology", "x", {}))["error"]["code"] == "unavailable"   # 닫힌 허브는 오류로 답한다(멈추지 않음)
    asyncio.run(go())



def test_stream_norm_across_chunks():
    """답을 내보내는 입구에서 수 표기 정리 — 조각 경계에 걸려도 normalize(전체)와 같고, 글자를 잃지 않는다(1-5 근본 조치)."""
    import random
    text = "DCM\u201102 알람은 3\u202f125건, 합계 1\u202f234\u202f567원[R1]. 연 2026년 12\u202f3개 ASM\u201101."
    want = check.normalize(text)
    assert "3,125" in want and "1,234,567" in want and "ASM-01" in want and "12 3" in want   # 3자리 아닌 묶음은 묶지 않고 보통 공백(3회차: 시각 키)
    rnd = random.Random(7)
    for _ in range(200):
        sn, out, i = check.StreamNorm(), "", 0
        while i < len(text):
            k = rnd.randint(1, 4)
            out += sn.feed(text[i:i + k]); i += k
        out += sn.flush()
        assert out == want



def test_absence_needs_successful_empty_query():
    """2-2 근본 조치(2026-12-03): 조회 실패를 '없음'으로 답하면 통과시키지 않는다 — '없음'은 성공한 0행 조회 + 그 근거 번호."""
    err = {"tool": "sql_query", "rows": [], "error": {"code": "invalid_args", "message": "column does not exist"}}
    empty = {"tool": "sql_query", "rows": [], "error": None}
    card = {"tool": "get_noun_card", "rows": [{"noun": "Lot"}], "error": None}
    c = check.check
    r = c("해당 LOT의 불량 이력은 확인된 데이터가 없습니다.", [card, err])
    assert not r["ok"] and any("조회가 실패했는데" in p for p in r["problems"])
    assert c("조회하지 못했습니다(열 이름 오류)[R2].", [card, err])["ok"]                       # 실패를 실패로 — 통과
    assert c("도구 오류로 확인된 데이터가 없습니다(invalid_args).", [card, err])["ok"]            # 오류였다고 밝힌 '없음'도 통과
    r = c("해당 LOT의 불량 이력은 확인된 데이터가 없습니다.", [card, empty])
    assert not r["ok"] and any("근거 번호 없음" in p for p in r["problems"])
    assert c("해당 LOT의 불량 이력은 확인된 데이터가 없습니다[R2].", [card, empty])["ok"]       # 성공한 0행 + 근거 — 통과
    assert c("없거나 사용자 권한 제한(공장 P1) 범위 밖입니다.", [err])["ok"]                     # 범위 거절(D-12 B)은 대상 아님
    assert c("확인된 데이터가 없습니다.", [card])["problems"] == ["'없음'의 근거인 0행 조회가 없음"]  # 명사 카드는 데이터 근거가 아님
    assert "조회 오류: [R2] sql_query: invalid_args" in check.failure_note([card, err])



def test_fault_question_source_views():
    """2026-12-03 컨설턴트 결정: 고장·에러코드는 장비 알람(알람 기준)과 정지 후 등록(등록 기준) 두 원천 — 질문이 원천을
    드러내지 않으면 두 기준을 함께, 드러내면 그 원천을 근거로."""
    c = check.check
    alarms = {"tool": "alarm_history", "rows": [{"n": 113}], "error": None}
    faults = {"tool": "equipment_faults", "rows": [{"등록_원인코드": "EQ-003", "알람_원인코드": "EQ-003-01"},
                                                   {"등록_원인코드": "EQ-006", "알람_원인코드": "EQ-001-01"}], "error": None}
    state = {"tool": "sql_query", "rows": [{"n": 4}], "error": None, "provenance": {"sql": 'select count(*) as n from ksx."EquipmentState"'}}
    r = c("DCM-02 고장은 113건입니다[R1].", [alarms], "DCM-02 고장과 에러코드는?")           # 12-02 사례 — 알람만
    assert not r["ok"] and any("함께" in p for p in r["problems"])
    assert c("등록 기준 2건, 알람 기준 2건입니다[R1].", [faults], "DCM-02 고장과 에러코드는?")["ok"]
    r = c("고장 2건입니다[R1].", [faults], "DCM-02 고장과 에러코드는?")                       # 기준 표시 없음 — 알림(형식, E1 #70)
    assert r["ok"] and any("표시가 없음" in n for n in r["notes"])
    assert c("고장 연동 알람은 113건입니다[R1].", [alarms], "DCM-02 고장 알람은 몇 번 울렸어?")["ok"]   # 알람을 물음
    assert c("정지 등록은 4건입니다[R1].", [state], "DCM-02 고장 정지시간은?")["ok"]           # 등록 기준을 물음
    assert not c("고장은 113건입니다[R1].", [alarms], "DCM-02 고장 정지시간은?")["ok"]
    assert c("10월 PPM은 3,125입니다[R1].", [{"tool": "get_kpi", "rows": [{"v": 3125}]}], "10월 PPM은?")["ok"]   # 고장 질문 아님



def test_production_quantity_view():
    """2026-12-03 컨설턴트 결정: 생산량은 MES 마지막 공정 완공 양품 기준, ERP 생산입고는 한 줄(입고 시기 차이 가능)."""
    c = check.check
    mes = {"tool": "sql_query", "rows": [{"q": 7600}], "provenance": {"sql": 'select sum("ProducedQuantity") as q from ksx."OperationEnd"'}}
    erp = {"tool": "sql_query", "rows": [{"q": 7200}], "provenance": {"sql": 'select sum("ItemUnitQuantity") as q from ksx."ProductIncoming"'}}
    q = "10월 EWP-A100 몇 개 만들었어?"
    assert c("10월 EWP-A100은 7,600개입니다[R1]. ERP 생산입고 기준으로는 7,200개입니다[R2].", [mes, erp], q)["ok"]
    r = c("10월 EWP-A100은 7,200개입니다[R1].", [erp], q)
    assert not r["ok"] and any("완공 양품" in p for p in r["problems"])                 # ERP 입고를 기준으로 답함
    r = c("10월 EWP-A100은 7,600개입니다[R1].", [mes], q)                                     # ERP 한 줄 없음 — 알림(형식, E1 #70)
    assert r["ok"] and any("한 줄이 없음" in n for n in r["notes"])
    assert c("10월 생산입고는 7,200개입니다[R1].", [erp], "10월 EWP-A100 생산입고 수량은?")["ok"]   # 원천을 직접 물음
    # 2026-12-04 보완: MES 공정실적은 현장관리용, ERP 생산입고는 재고·원가 확정용 — 재고·원가 용도면 ERP가 기준
    qc = "10월 원가 마감용 EWP-A100 생산 수량은 몇 개야?"
    assert c("원가 마감 기준(ERP 생산입고)은 7,200개입니다[R2]. MES 공정실적으로는 7,600개입니다[R1].", [mes, erp], qc)["ok"]
    r = c("10월 EWP-A100은 7,600개입니다[R1].", [mes], qc)
    assert not r["ok"] and any("재고·원가" in p for p in r["problems"])



def test_production_output_source_counts_as_mes():
    """production_output 근거는 MES 마지막 공정 + ERP 생산입고 — 생산량 검사가 기준 원천으로 본다."""
    po = {"tool": "production_output", "rows": [{"ItemID": "EWP-A100", "MES_완공양품": 7760, "ERP_생산입고": 7760}], "error": None}
    assert check.source_nouns(po) == {"OperationEnd", "ProductIncoming"}
    assert check.production_view_problems("10월 EWP-A100 몇 개 만들었어?", "MES 마지막 공정(포장) 7,760개, ERP 생산입고 7,760개입니다[R1].", [po]) == []



def test_inventory_view():
    """2026-12-04 컨설턴트 결정: 재고는 ERP LOT 재고가 기준 — MES LOT 수량(출고 미반영)으로 답하면 되돌린다.
    양품은 양품수량(= 생산수량 − 불량수량, 결정 #48), 잔량은 양품 잔량(= 양품 − 출고)."""
    c = check.check
    lot = {"tool": "sql_query", "rows": [{"q": 195}], "error": None, "provenance": {"sql": 'select "ProducedQuantity" as q from ksx."Lot"'}}
    lq = {"tool": "lot_quantity", "rows": [{"LotID": "E261016B1", "양품수량": 195, "출고수량": 71, "양품잔량": 124, "ERP_LOT재고": 124}], "error": None}
    r = c("E261016B1 재고는 195개입니다[R1].", [lot], "E261016B1 재고 몇 개 남았어?")
    assert not r["ok"] and any("ERP LOT 재고" in p for p in r["problems"])
    assert c("E261016B1 재고는 ERP LOT 재고 기준 124개입니다[R1].", [lq], "E261016B1 재고 몇 개 남았어?")["ok"]
    assert c("E261016B1 양품은 195개입니다[R1].", [lot], "E261016B1 양품 몇 개 나왔어?")["ok"]          # 양품수량은 MES



def test_defect_view():
    """2026-12-04 컨설턴트 결정: 불량 총계는 완공 불량, 유형별은 불량코드 유형별 — 유형 미상은 밝힌다."""
    c = check.check
    typ = {"tool": "sql_query", "rows": [{"q": 166}], "error": None,
           "provenance": {"sql": 'select sum("DefectTypeQuantity") as q from ksx."ProductionPerformanceQuality"'}}
    r = c("10월 불량은 166개입니다[R1].", [typ], "10월 불량 몇 개야?")
    assert not r["ok"] and any("완공 불량" in p for p in r["problems"])
    db = {"tool": "defect_breakdown", "error": None, "rows": [
        {"공정": "A200", "불량코드명": "누설", "수량": 166}, {"공정": "P100", "불량코드명": "유형 미상", "수량": 45}]}
    assert not c("A200 누설 166개입니다[R1].", [db], "10월 불량 유형별로 알려줘")["ok"]
    assert c("A200 누설 166개, P100 45개는 유형 미상입니다[R1].", [db], "10월 불량 유형별로 알려줘")["ok"]



def test_numbers_from_cited_sources_only():
    """2026-12-04 컨설턴트 결정 B: 수치는 인용한 근거의 값·행 수·열 합계·평균·구성비만 — 인용하지 않은 결과의 숫자는 근거가 아니다."""
    c = check.check
    mes = {"tool": "sql_query", "rows": [{"ItemID": "EWP-A100", "q": 5630}, {"ItemID": "EWP-B200", "q": 3110}], "error": None,
           "provenance": {"sql": 'select 1 from ksx."OperationEnd"'}}
    erp = {"tool": "sql_query", "rows": [{"q": 5809}], "error": None, "provenance": {"sql": 'select 1 from ksx."ProductIncoming"'}}
    r = c("EWP-A100은 5,809개입니다[R1].", [mes, erp])
    assert not r["ok"] and 5809 in r["unsupported"]                                   # 인용한 R1에 없음(R2에만 있음)
    assert c("EWP-A100은 5,809개입니다[R2].", [mes, erp])["ok"]
    assert c("EWP 합계는 8,740개입니다[R1].", [mes, erp])["ok"]                          # 인용한 결과의 열 합계
    assert not c("EWP 합계는 8,740개입니다[R2].", [mes, erp])["ok"]



def test_claims_need_reason_sources():
    """2-4(2026-12-04 컨설턴트 승인): 원인·조치 문장도 근거 번호, 그 근거가 원인·조치를 담은 결과여야 — 숫자 없는 서술도 검사."""
    c = check.check
    ef = {"tool": "equipment_faults", "rows": [{"등록_원인코드": "EQ-003", "등록_정지분": 90}], "error": None}
    kpi = {"tool": "get_kpi", "rows": [{"KPI": "QM05", "값": 1200}], "error": None}
    doc = {"tool": "get_clause", "rows": [{"조항": "5.2", "내용": "금형온도 상한 초과 시 냉각수 유량 점검"}], "error": None}
    q = "DCM-02 정지 원인은?"
    assert c("DCM-02는 10/4 금형온도 이상(EQ-003)으로 90분 정지했습니다[R1].", [ef], q)["ok"]
    assert c("DCM-02 정지 원인은 다음과 같습니다.\n- 10/4 금형온도 이상(EQ-003) 90분[R1]", [ef], q)["ok"]
    r = c("DCM-02는 90분 정지했습니다[R1]. 금형 냉각수 부족 때문으로 보입니다.", [ef], q)
    assert not r["ok"] and any("근거 번호 없음" in p for p in r["problems"])            # 근거 없는 원인 짐작
    r = c("10월 PPM은 1,200입니다[R1]. 정기 점검 주기를 줄이는 것이 좋겠습니다[R1].", [kpi], "10월 PPM은?")
    # 결정 #82-1: KPI 값으로 말한 대책(근거 없는 조치 권고)은 답 전체를 막지 않고 그 문장만 빼고 알림
    assert r["ok"] and "점검 주기" not in r["text"] and any("조치·권고 문장을 뺌" in n for n in r["notes"])
    assert c("10월 PPM은 1,200입니다[R1]. 작업표준상 금형온도 상한 초과 시 냉각수 유량 점검이 필요합니다[R2].", [kpi, doc], "10월 PPM은?")["ok"]
    assert c("10월 PPM은 1,200입니다[R1]. 원인은 조회한 데이터로 확인되지 않습니다.", [kpi], "10월 PPM이 왜 올랐어?")["ok"]



def test_absence_from_unmatched_values():
    """2-2 보강(2026-12-04 컨설턴트 승인): 원장에 없는 조건 값으로 난 0행은 '없음'의 근거가 아니다 — 진짜 없음은 값이 다 있는데 0행."""
    c = check.check
    guess = {"tool": "sql_query", "rows": [], "error": None,
             "provenance": {"sql": 'select 1 from ksx."Lot" where "ItemID" = \'HOU\'', "unmatched_values": {"ItemID": ["HOU"]},
                            "filter_values": {"ItemID": ["HSG-A100", "HSG-B200"]}}}
    real = {"tool": "sql_query", "rows": [], "error": None, "provenance": {"sql": 'select 1 from ksx."Lot" where "ItemID" = \'HSG-A100\''}}
    r = c("확인된 데이터가 없습니다[R1].", [guess], "하우징 LOT 수율은?")
    assert not r["ok"] and any("원장에 없는 조건 값" in p for p in r["problems"])
    assert c("확인된 데이터가 없습니다[R1].", [real], "하우징 LOT 수율은?")["ok"]
    assert c("품목 'HOU'는 원장에 없는 값이라 찾을 수 없습니다[R1].", [guess], "하우징 LOT 수율은?")["ok"]     # 값이 없다는 사실을 밝힘
    assert c("조건 값을 확인하지 못했습니다[R1].", [guess], "하우징 LOT 수율은?")["ok"]



def test_lot_yield_view():
    """LOT 추적 수율은 계보로(2026-12-04 컨설턴트 승인) — LOT 표 하나로 짐작한 수율은 되돌린다. 공정별 수율·FPY는 KPI."""
    c = check.check
    lot = {"tool": "sql_query", "rows": [{"y": 98.0}], "error": None, "provenance": {"sql": 'select 1 from ksx."Lot"'}}
    ly = {"tool": "lot_yield", "rows": [{"투입LOT": "H261003A1", "LOT수율(%)": 97.1}], "error": None,
          "provenance": {"summary": {"완료LOT수": 71, "평균수율(%)": 97.1}}}
    q = "하우징 LOT 200EA가 최종 포장까지 가는 평균 수율은?"
    assert not c("평균 수율은 98%입니다[R1].", [lot], q)["ok"]
    assert c("포장까지 끝난 71개 LOT의 평균 수율은 97.1%입니다[R1].", [ly], q)["ok"]
    assert c("10월 직행률은 98%입니다[R1].", [lot], "10월 공정별 수율과 직행률은?")["ok"]          # 공정 수율·FPY는 이 검사 밖



def test_small_numbers_with_units():
    """한두 자리 정수도 단위·%가 붙으면 근거와 대조(2026-12-04 컨설턴트 승인) — "수율 98%"가 근거 97.1이면 되돌린다."""
    c = check.check
    ly = {"tool": "lot_yield", "rows": [{"LOT": "H1", "y": 97.1, "상태": "완료"}, {"LOT": "H2", "y": 97.1, "상태": "완료"}], "error": None}
    assert check.answer_numbers("수율 98%, 71개 LOT, 10월 4일, 1차 측정") == [98.0, 71.0]
    assert not c("평균 수율은 98%입니다[R1].", [ly])["ok"]
    assert c("평균 수율은 97.1%이고 완료 LOT은 2개입니다[R1].", [ly])["ok"]                 # 행 수
    assert c("완료 상태가 2건입니다[R1].", [ly])["ok"]                                       # 열 값별 행 수


def test_dictionary_company_codes_and_manual_terms():
    """D-13 ④: 코드 이름의 근거는 S2 공통코드 확정본 하나. 매뉴얼 업무 용어는 SOP 연결표로 원장 값에(2026-12-05)."""
    from ksxchat.dictionary import Dictionary
    d = Dictionary(ROOT)
    assert len(d.company_codes) >= 236 and "ProductIncomingOriginType" in d.code_words.get("수기", set())
    assert "ProductIncoming" in d.link("수기 입고 건수는?")                          # 연결표: 수기 입고(직접 입력 생산입고) → MANUAL
    t = d.biz_terms("수기 입고 건수는?")
    assert d.biz_terms("직접 입력 생산입고는?") == t
    assert len(t) == 1 and "ProductIncomingOriginType = MANUAL" in t[0]
    u = d.biz_terms("10월 불량 유형 미상 수량은?")[0]
    assert "기록 없음" in u and "지어내지 않는다" in u and "유형 미상" in u
    assert d.biz_terms("오늘 날씨") == []


def test_glossary_xlsx():
    """AI 용어 사전 Excel: 안내 + 6개 시트, 업무 용어 20(설비가동률 2026-12-06, 생산수량·불량수량 2026-12-07 추가) · 회사 코드(적용) · 현업 확인란."""
    import tempfile
    from openpyxl import load_workbook
    from ksxchat.glossary import build
    out = build(ROOT, os.path.join(tempfile.mkdtemp(), "g.xlsx"))
    wb = load_workbook(out)
    assert wb.sheetnames == ["안내", "① 업무 용어(매뉴얼)", "② 회사 코드", "③ 열의 회사 뜻", "④ 현장 용어", "⑤ 원천·판단 규칙", "⑥ 원천 ID 대응"]
    assert wb["① 업무 용어(매뉴얼)"].max_row == 21 and wb["② 회사 코드"].max_row >= 237
    assert wb["① 업무 용어(매뉴얼)"]["H2"].fill.start_color.rgb.endswith("FFFF00")


def test_round1_check_units_none_truncation_error():
    """시스템 검증 1회차(2026-12-06) 검사 보강."""
    faults = [{"tool": "equipment_faults", "rows": [{"start": "2026-10-07 05:13", "down_min": 85, "ErrorCode": "EQ-006"}]}]
    table = ("DCM-02 고장은 다음과 같습니다[R1].\n| 정지 시작 | 정지 분 | 등록 기준 원인 코드 |\n|---|---|---|\n"
             "| 2026-10-07 05:13 | 85 | EQ-006 |")
    assert check.check(table, faults, "DCM-02 고장의 원인 코드와 정지시간은?")["ok"]          # Q-SC04-03: 표는 한 덩어리
    no_lead = "| 정지 시작 | 정지 분 |\n|---|---|\n| 2026-10-07 05:13 | 850 |"
    two = faults + [{"tool": "alarm_history", "rows": [{"start": "2026-10-07 05:13"}]}]
    assert "수치 문장 1개에 근거 번호 없음" in check.check(no_lead, two, "q")["problems"]       # 결과가 여럿인데 인용 없는 표는 막는다
    p1 = check.check(no_lead, faults, "q")["problems"]                                          # 결과가 하나뿐이면 그 결과가 근거(2회차)
    assert not any("근거 번호 없음" in x for x in p1) and "인용한 근거에 없는 수치: 850" in p1         # 숫자는 여전히 결과에 있어야
    err = [{"tool": "sql_query", "error": {"code": "invalid_args"}, "rows": []}]
    r = check.check("SETUP 상태를 기록한 행이 없습니다[R1].", err, "q")                         # Q-SC04-18
    assert not r["ok"] and any("오류가 난 조회 [R1]" in x for x in r["problems"])
    assert check.check("조회하지 못했습니다(오류)[R1].", err, "q")["ok"]                         # 실패를 밝힌 답은 통과
    assert check.NONE.search("남아 있는 경우는 현재 **없습니다**") and check.NONE.search("존재하지 않습니다")
    assert not check.NONE.search("두 값의 차이는 없습니다")
    cut = [{"tool": "sql_query", "rows": [{"ItemID": "A"}, {"ItemID": "B"}], "truncated": True}]
    assert any("잘림" in x for x in check.check("LOT 관리 품목: A, B [R1]", cut, "q")["problems"])  # Q-SC01-13
    assert check.check("LOT 관리 품목 중 일부: A, B [R1]", cut, "q")["ok"]


def test_round1_scoring_and_dictionary_joins():
    from ksxchat.evalrun import score
    from ksxchat.dictionary import get_dictionary
    q = {"id": "X", "expect": "answer", "kind": "table", "key": ["PersonnelID"]}
    ans = {"X": []}
    assert score(q, {"answer": "퇴직자가 남아 있는 경우는 현재 없습니다[R1].", "verified": True}, [], ans)["answer_ok"] is True
    assert score(q, {"answer": "조회가 실패했습니다(오류)", "verified": True}, [], ans)["answer_ok"] is False
    env = score(q, {"answer": "LLM 오류: 접속 실패", "verified": False, "metrics": {"llm_error": 1}}, [], ans)
    assert env["answer_ok"] is None and env["env_error"]
    d = get_dictionary(ROOT)
    rs = " ".join(d.rules(["ProductIncoming", "EquipmentState"]))
    assert "ProductIncomingExt" in rs and "EquipmentStateExt" in rs and "EQ09" in rs


def test_round1_value_hints_and_drafts_logged():
    from ksxchat.pipeline import Pipeline

    class H:
        schemas = {}
    p = Pipeline(None, H(), {"site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00", settings=_impix_settings(), repo=ROOT, ent="IMPIX")
    s = p.system(["Operation(공정)", "값 Operation:P200(CNC가공)"])
    assert "Operation(공정)" in s and "Operation:P200(CNC가공)" in s and "식별값으로 조회" in s
    # 검사에서 버린 초안이 대화 기록에 남는다(1회차: 초안이 없어 판정 불가)
    import glob
    for f in glob.glob("/tmp/ksxchat-test/*.jsonl"):
        os.remove(f)
    fin, _, _ = _run([("ksx_kpi__get_kpi", {"kpi": "QM05"}), "P100 PPM은 77,777입니다[R1].", "P100 PPM은 3,125입니다[R1]."])
    assert fin["verified"]
    rec = json.loads(open(glob.glob("/tmp/ksxchat-test/*.jsonl")[0], encoding="utf-8").read().splitlines()[-1])
    assert rec["drafts"] and "77,777" in rec["drafts"][0]["text"] and rec["drafts"][0]["problems"]


def test_round1_llm_error_in_retry_does_not_crash():
    from ksxchat.llm import LLMError

    class Boom(_LLM):
        def stream_turn(self, messages, tools=None, **kw):
            if len(self.seen) >= 2:
                raise LLMError("LLM 접속 실패(http://x): Network is unreachable")
            yield from super().stream_turn(messages, tools, **kw)
    import asyncio

    from ksxchat.pipeline import Pipeline, Settings
    llm = Boom([("ksx_kpi__get_kpi", {"kpi": "QM05"}), "P100 PPM은 77,777입니다[R1]."])
    p = Pipeline(llm, _Hub(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                 Settings(hints=False, log_dir="/tmp/ksxchat-test"), ROOT)

    async def go():
        return [ev async for ev in p.run("q")]
    evs = asyncio.run(go())
    assert evs[-1]["type"] == "final" and evs[-1]["metrics"].get("llm_error") == 1 and not evs[-1]["verified"]


def test_compact_long_single_row_terminates():
    """2회차(2026-12-07): 한 행이 글자 상한보다 길면 compact가 1행에서 무한히 돌았다(평가 CPU 100%·20분 정지)."""
    import threading
    out = {}
    t = threading.Thread(target=lambda: out.setdefault("s", check.compact({"rows": [{"a": "x" * 5000}]}, 20, 3000)), daemon=True)
    t.start()
    t.join(5)
    assert not t.is_alive(), "compact가 끝나지 않음"
    assert len(out["s"]) == 3000 and '"row_cut": true' not in out["s"][:0] and out["s"].startswith('{"rows": [{"a": "xxx')
    many = check.compact({"rows": [{"a": i} for i in range(500)]}, 20, 3000)
    assert '"truncated": true' in many and len(many) <= 3000


def test_round2_citation_scope():
    """2회차(2026-12-07): 문단 끝·'근거:' 줄·【R1】 인용, 결과 하나뿐인 답 — 맞는 초안이 문장마다 근거 번호가 없어 막혔다."""
    rows6 = [{"EquipmentID": f"CNC-0{i}"} for i in range(1, 7)]
    src = [{"tool": "sql_query", "rows": []}] * 3 + [{"tool": "sql_query", "rows": rows6}]
    t = "CNC 가공 공정에 배정된 설비는 총 6대이며, 설비명은 다음과 같습니다.\n- CNC-01\n- CNC-02\n\n사용 대수 열은 비어 있습니다[R4]."
    assert check.check(t, src, "CNC 가공 공정에 배정된 사용 중 설비와 대수는?")["ok"]                # Q-SC01-03
    al = [{"tool": "alarm_history", "rows": [{"t": "2026-10-04 04:30"}, {"t": "2026-10-05 05:00"}]}, {"tool": "x", "rows": [{"a": 1}]}]
    t = "발생 횟수는 **2회**이며, 발생 시각은 다음과 같습니다.\n\n| 발생 시각 |\n|---|\n| 2026-10-04 04:30 |\n\n**근거**: [R1]"
    assert check.check(t, al, "A101 알람의 발생 횟수와 시간대 분포는?")["ok"]                          # Q-SC04-08 근거 줄
    so = [{"tool": "spec_out_windows", "rows": [{"lot": "H261003A1"}, {"lot": "H261005A1"}], "provenance": {"spec": {"USL": 240}}},
          {"tool": "x", "rows": [{"a": 1}]}]
    assert check.check("USL 240 °C 초과 구간에 주조된 LOT은 2개입니다【R1】", so, "q")["ok"]               # Q-SC03-02 전각 괄호
    assert check.norm_cites("값[R1, R2] 그리고 【R3】") == "값[R1][R2] 그리고 [R3]"
    two = [{"tool": "a", "rows": [{"v": 777}]}, {"tool": "b", "rows": [{"v": 999}]}]
    r = check.check("값은 777입니다.\n\n다른 값은 999입니다[R2].", two, "q")      # 번호 없는 수가 다른 결과에 있으면 그 번호를 붙인다(E1, #70)
    assert r["ok"] and r["text"].startswith("값은 777입니다[R1].")
    assert "인용한 근거에 없는 수치: 777" in check.check("값은 777입니다[R2].\n\n다른 값은 999입니다[R2].", two, "q")["problems"]   # 틀린 인용은 막음
    ef = [{"tool": "equipment_faults", "rows": [{"원인코드": "EQ-003", "정지분": 90}]}]
    r = check.check("DCM-02는 90분 정지했습니다[R1]. 금형 냉각수 부족 때문으로 보입니다.", ef, "DCM-02 정지 원인은?")
    assert not r["ok"]                                                                          # 짐작한 원인은 옆 인용에 묻어가지 않는다
    assert check.NONE.search("현재 조회 결과가 없습니다[R3]")                                     # Q-SC02-19 채점
    guess = [{"tool": "sql_query", "rows": [], "provenance": {"unmatched_values": {"EquipmentState": ["SETUP"]},
                                                               "filter_values": {"EquipmentState": ["DOWN", "IDLE", "PM", "RUN"]}}}]
    assert check.check("셋업 상태 기록은 없습니다[R1]. 상태 값은 DOWN·IDLE·PM·RUN뿐입니다.", guess, "셋업 기록이 있나?")["ok"]  # Q-SC04-18

def test_round2_limit_floor_chat_side():
    """잘린 결과로 빈 답이 되지 않게 대화 쪽에서만 행 상한을 올린다(도구 계약 TC-LED-04는 limit 그대로)."""
    from ksxchat.pipeline import floor_limit
    assert floor_limit("sql_query", {"sql": "x", "limit": 10})["limit"] == 200
    assert floor_limit("sparql_query", {"query": "x", "limit": "5"})["limit"] == 200
    assert floor_limit("sql_query", {"sql": "x", "limit": 500})["limit"] == 500
    assert floor_limit("sql_query", {"sql": "x"}) == {"sql": "x"}
    assert floor_limit("search_docs", {"query": "x", "limit": 5})["limit"] == 5

def test_round3_fixes():
    """3회차(2026-12-07) 시스템 원인 — 기간 값·표 칸 수·시각 키·근거 목록·다른 한계·질문의 수."""
    # 기간(interval) 값: RunTime 45·55초 → 45·55·평균 50초 모두 근거(Q-SC03-17)
    rows = [{"OperationID": "P100", "RunTime": "00:00:45"}, {"OperationID": "P100", "RunTime": "00:00:55"}]
    pool = check.evidence_numbers([{"rows": rows}])
    assert all(check._supported(x, pool) for x in (45, 55, 50))
    # 채점: 표 칸의 한두 자리 수·시각 키 표기(Q-SC04-03)
    t = "| 시작 | 분 |\n|---|---|\n| 2026-10-05\u202f05:00 | 70 [R1] |"
    assert 70.0 in check.table_cell_numbers(t) and "2026-10-05 05:00" in check.normalize(t)
    from ksxchat.evalrun import key_forms
    assert "2026-10-05 05:00" in key_forms("2026-10-05T05:00:00")
    # "**근거**" 아래 맨 R번호도 인용 + 앞 덩어리를 덮는다(Q-SC02-22)
    txt = "| LOT | 수량 |\n|---|---|\n| E1 | 192 |\n\n**근거**\n- 수량: R1"
    src = [{"tool": "sql_query", "rows": [{"LotID": "E1", "Qty": 192}]}, {"tool": "sql_query", "rows": [{"x": 1}]}]
    r = check.check(txt, src, "재공 LOT 수량은?")
    assert r["ok"], r["problems"]
    # 다른 한계 기준으로는 벗어난 측정이 있는 0행은 '없음'의 근거가 아니다(Q-SC03-06)
    empty = [{"tool": "spec_out_windows", "rows": [], "provenance": {"other_limit": {"limit": "control", "measurements_out": 12,
                                                                                    "note": "관리한계 기준 12건"}}}]
    r = check.check("CNC-03 진동이 관리상한 3.5mm/s를 넘은 기록은 없습니다[R1].", empty, "CNC-03 진동이 관리상한(3.5mm/s)을 넘기 시작한 시점은?")
    assert not r["ok"] and any("한계 기준" in p for p in r["problems"])
    # 질문에 나온 수는 '비었는데 수치를 단정함'이 아니다
    plain = [{"tool": "spec_out_windows", "rows": [], "provenance": {}}]
    r = check.check("CNC-03 진동이 3.5mm/s를 넘은 기록은 없습니다[R1].", plain, "CNC-03 진동이 관리상한(3.5mm/s)을 넘었나?")
    assert not any("비었는데" in p for p in r["problems"]), r["problems"]
    # 없는 값('PM'은 제어모드 값이 아님)을 이름만 들어 '없다'고 하면 막는다(Q-SC04-06)
    pm = [{"tool": "sql_query", "rows": [], "provenance": {"unmatched_values": {"EquipmentControlMode": ["PM"]},
                                                           "filter_values": {"EquipmentControlMode": ["LOCAL", "ONLINE"]}}}]
    assert not check.check("계획보전(PM) 상태가 기록된 장비가 존재하지 않습니다[R1].", pm, "계획보전 주기는?")["ok"]

def test_round4_fixes():
    """4회차(2026-12-07) — 결과 행을 보여 주는 답의 '존재하지 않는', '결과에 없', 시각 키가 칸으로 나뉜 표, 서버 이름 틀린 도구."""
    rows = [{"LotID": "H260925A2", "ProductionOrderID": "MO260999001"}, {"LotID": "E261008B1", "ProductionOrderID": "MO260999001"}]
    src = [{"tool": "sql_query", "rows": [], "error": {"code": "scope_denied", "message": "erp"}},
           {"tool": "get_cleansing_history", "rows": rows}]
    txt = "ERP에 존재하지 않는 제조오더를 가진 LOT은 다음과 같습니다[R2].\n\n| LOT | 오더 |\n|---|---|\n| H260925A2 | MO260999001 |\n| E261008B1 | MO260999001 |"
    assert check.check(txt, src, "ERP에 없는 제조오더 번호를 가진 LOT은?")["ok"]
    assert check.NONE.search("늦은 제조오더는 현재 조회 결과에 없습니다[R2].")
    from ksxchat.evalrun import key_in
    assert key_in("2026-10-04T04:30:00", "| 2026-10-04 | 04:30 | 06:00 | 90 |")
    assert not key_in("2026-10-04T04:30:00", "| 2026-10-04 | 05:00 |\n| 2026-10-05 | 04:30 |")
    from ksxchat.pipeline import route_server
    sch = {"ksx-ontology": {"get_noun_card": {}}, "ksx-docs": {"search_docs": {}}}
    assert route_server(sch, "ksx-ontology", "search_docs") == "ksx-docs"
    assert route_server(sch, "ksx-ontology", "nope") == "ksx-ontology"

def test_round5_fixes():
    """5회차(2026-12-07) — 건수 1행을 인용한 '없음' 목록 답, "장비가 … 범위에서 없습니다" 표현."""
    cnt = [{"tool": "sql_query", "rows": [{"cnt": 1}]}, {"tool": "sql_query", "rows": [], "error": {"code": "invalid_args", "message": "x"}},
           {"tool": "sql_query", "rows": [{"cnt": 3}]}]
    txt = "보류 LOT은 ERP에서 입고·출하되지 않았습니다.\n- 조인한 결과가 0건이었습니다[R3].\n- 따라서 입고·출하 기록에 존재하지 않습니다."
    assert not check.check(txt, cnt, "MES에서는 보류(H)인데 ERP에서 입고·출하된 LOT은?")["ok"]
    pm = [{"tool": "sql_query", "rows": [], "provenance": {"unmatched_values": {"EquipmentControlMode": ["PM"]},
                                                           "filter_values": {"EquipmentControlMode": ["LOCAL", "ONLINE"]}}}]
    r = check.check("계획보전(PM) 상태가 기록된 장비가 현재 범위(P1, P2)에서 없습니다[R1].", pm, "계획보전 주기는?")
    assert not r["ok"] and any("조건 값" in p for p in r["problems"]), r["problems"]

def test_round7_count_unit():
    """'63 번'은 횟수 — 채점·검사가 두 자리 수로 읽는다(7회차 Q-SC03-06). '3번째'·'1번 설비'는 아니다."""
    assert 63.0 in check.answer_numbers(check.normalize("초과가 63 번(총 41 개 구간) 발생했습니다[R2]."))
    assert check.answer_numbers(check.normalize("3번째 LOT과 1번 설비")) == []

def test_decision49_verified_arithmetic():
    """결정 #49(2026-12-08): 답 글의 계산은 재료가 근거에 있고 검사기가 다시 계산해 맞으면 인정."""
    lots = [{"LotID": "H261005A1", "ProducedQuantity": 200, "DefectQuantity": 9}, {"LotID": "E261005A1", "ProducedQuantity": 191, "DefectQuantity": 17},
            {"LotID": "H261005A2", "ProducedQuantity": 200, "DefectQuantity": 3}, {"LotID": "E261005A2", "ProducedQuantity": 197, "DefectQuantity": 2}]
    tbl = ("| LOT | 생산 | 불량 | 양품 |\n|---|---|---|---|\n| H261005A1 | 200 | 9 | 191 |\n| E261005A1 | 191 | 17 | 174 |\n"
           "| H261005A2 | 200 | 3 | 197 |\n| E261005A2 | 197 | 2 | 195 |\n\n누적 양품은 757개입니다[R1].")
    r = check.check(tbl, [{"tool": "sql_query", "rows": lots}], "MO261005001 누적 양품은?")
    assert r["ok"], r["problems"]                                                       # Q-SC02-02: 양품 = 생산 − 불량, 합계 757
    two = [{"tool": "trace_parameter_summary", "rows": [{"avg": 48.06}]}, {"tool": "sql_query", "rows": [{"RunTime": "00:00:50"}]}]
    assert check.check("실측 48.06초[R1]는 표준 50초[R2]보다 3.9% 빠릅니다.", two)["ok"]       # Q-SC03-17
    assert not check.check("실측 48.06초[R1]는 표준 50초[R2]보다 5.5% 빠릅니다.", two)["ok"]   # 계산 틀림 → 막음
    assert not check.check("실측 48.06초[R1]는 표준 52초보다 빠릅니다[R2].", two)["ok"]        # 재료를 지어냄 → 막음
    ev = [{"tool": "spec_out_windows", "rows": [], "provenance": {"other_limit": {"first": "2026-10-14T00:10:00"}}},
          {"tool": "equipment_faults", "rows": [{"registered_start": "2026-10-16T10:15:00", "basis": "등록 기준"}]}]
    txt = "진동이 처음 관리상한을 넘은 2026-10-14 00:10[R1]부터 공구마모 고장(등록 기준) 2026-10-16 10:15[R2]까지 58.1시간(2일 10시간 5분) 걸렸습니다."
    r = check.check(txt, ev, "CNC-03 진동 상승 이후 공구마모 고장까지 얼마나 걸렸나?")
    assert not any("근거에 없는 수치" in p for p in r["problems"]), r["problems"]       # Q-SC04-16: 시각 간격


def test_s9_6_cite_only_line_covers_table():
    """⑥ 2026-12-10 qwen3.8-27b: 표 아래 따로 단 인용 줄 "[R2][R3]"이 표를 덮는다(v1.5)."""
    src = [{"tool": "get_struct", "rows": [{"ItemID": "CON-3P", "Qty": 1, "Seq": 10}]},
           {"tool": "get_struct", "rows": [{"ItemID": "BOX-EWP", "Qty": 0.1, "Seq": 40}]}]
    t = ("2개의 자품목이 추가되었습니다[R1][R2].\n\n## 추가된 자품목\n\n| 자품목 | 소요 | 공정 |\n|---|---|---|\n"
         "| CON-3P | 1 EA | 10 |\n| BOX-EWP | 0.1 EA | 40 |\n\n[R1][R2]")
    r = check.check(t, src)
    assert not any("근거 번호 없음" in p for p in r["problems"]), r["problems"]
    # 인용 줄이 없으면 표의 수가 있는 결과 번호를 표에 붙여 통과(E1, #70) — 수마다 다른 결과(R1·R2)
    r = check.check(t.replace("\n\n[R1][R2]", ""), src)
    assert r["ok"] and r["attached"] and "| 40 [R" in r["text"], r


def test_s9_6_truncated_count_is_not_total():
    """⑥ 2026-12-08 gemma4-12b Q-SC02-13: 잘린 결과(limit 200)의 행 수를 '총 200건'으로 답하면 막는다(v1.4)."""
    rows = [{"LotID": f"V00{i % 7}-2608030_X{i}"} for i in range(200)]
    src = [{"tool": "sql_query", "truncated": True, "rows": rows}]
    r = check.check("조회된 LOT은 총 200건입니다[R1].\n\n**목록 (일부)**\n* V000-2608030_X0 [R1]", src)
    assert any("200" in p for p in r["problems"]), r["problems"]
    full = [{"tool": "sql_query", "truncated": False, "rows": rows}]
    assert check.check("조회된 LOT은 총 200건입니다[R1].", full)["ok"]          # 잘리지 않았으면 행 수가 전체
    docs = [{"tool": "search_docs", "truncated": True, "rows": [{"doc_id": "SOP-EQ-033", "text": "계획보전은 매주 토요일 19시에 2시간 한다"}]}]
    assert check.check("계획보전은 매주 토요일 19시에 2시간 합니다[R1].", docs)["ok"]          # 문서 검색은 그대로
    # '200건'·'1,000건'·'10건'은 '0건'(없음)이 아니다 — NONE이 앞 숫자를 안 보고 '0건'을 찾던 결함(같은 날 발견)
    for t in ("총 200건", "1,000건", "10건", "2.0건"):
        assert not check.NONE.search(t), t
    for t in ("0건", "0 건", "이탈은 0건입니다"):
        assert check.NONE.search(t), t


def test_s9_6_doc_numbers_and_same_day_range():
    """⑥ v1.2 반복 측정(2026-12-08)에서 드러난 결함 2건(동결 v1.3)."""
    # ① 문서 본문의 1~2자리 수("1회 2시간", "19시")도 근거 — Q-SC04-06(get_clause 6절)
    src = [{"tool": "search_docs", "truncated": True, "rows": [{"doc_id": "SOP-EQ-033", "text": "계획보전은 매주 토요일 19시에 2시간 한다"}]},
           {"tool": "get_clause", "rows": [{"doc_id": "SOP-EQ-033", "clause": "6", "text": "실시 시간대: 매주 토요일 19시, 1회 2시간."}]}]
    assert check.check("계획보전은 매주 토요일 19시부터 21시까지, 1회에 2시간 합니다[R2].", src, "계획보전 실시 주기와 1회 시간은?")["ok"]
    assert any("근거에 없는 수치: 3" in p for p in check.check("계획보전은 매주 토요일 19시에 3시간 합니다[R2].", src)["problems"])
    # 원장 JSON의 1~2자리 수는 여전히 근거로 치지 않는다(식별자 등의 우연한 일치 방지 — NUM 그대로)
    led = [{"tool": "sql_query", "rows": [{"LotID": "E261003A1", "Note": "2차 검사 대상"}]}]
    assert not check.check("검사는 2차까지 했고 보류 LOT은 7개입니다[R1].", led)["ok"]
    # ② 같은 날 구간 "YYYY-MM-DD HH:MM ~ HH:MM"의 끝 시각 — Q-SC04-08(알람 구간을 "1 시간 10 분"으로)
    al = [{"tool": "alarm_history", "rows": [{"AlarmID": "AL-29-ON", "EventDateTime": "2026-10-04T04:30:00", "ClearDateTime": "2026-10-04T06:00:00"},
                                             {"AlarmID": "AL-30-ON", "EventDateTime": "2026-10-05T05:00:00", "ClearDateTime": "2026-10-05T06:10:00"}]}]
    t = "알람은 10 월 1일 ~ 31일에 2 건 발생했습니다[R1].\n- 2026-10-04 04:30 ~ 06:00 (1 시간 30 분)\n- 2026-10-05 05:00 ~ 06:10 (1 시간 10 분)"
    assert check.check(t, al)["ok"], check.check(t, al)["problems"]
    assert not check.check(t.replace("1 시간 10 분", "1 시간 20 분"), al)["ok"]      # 틀린 간격은 막음
    assert not check.check(t.replace("06:10", "06:25"), al)["ok"]                    # 근거에 없는 끝 시각은 재료가 못 됨


def test_s9_6_ranked_search_and_observed_ids():
    """⑥ 2026-12-08 qwen3.5-9b 측정에서 드러난 결함 2건(동결 v1 → v1.1)."""
    # ① 문서 검색 상위 k개의 '후보 더 있음'은 목록 잘림이 아니다 — Q-SC04-06(SOP-EQ-033 구절 인용)
    docs = [{"tool": "search_docs", "truncated": True, "rows": [{"doc_id": "SOP-EQ-033", "text": "계획보전은 매주 토요일 19시에 2시간 한다"}]}]
    r = check.check("계획보전은 매주 토요일 19시부터 2시간 실시합니다[R1].", docs, "계획보전 실시 주기와 1회 시간은?")
    assert not any("잘림" in p for p in r["problems"]), r["problems"]
    sql = [{"tool": "sql_query", "truncated": True, "rows": [{"LotID": f"E2608{i:02d}A1"} for i in range(10)]}]
    assert any("잘림" in p for p in check.check("ERP에 없는 오더의 LOT은 10건입니다[R1].", sql)["problems"])   # 조회 잘림은 그대로 막음
    # ② 앞선 조회에 실제로 나온 식별자로 다른 표를 찾아 난 0행은 정당한 '없음' — Q-SC01-18(퇴직자 사번 20120005)
    src = [{"tool": "sql_query", "rows": [{"PersonnelID": "20120005", "EmploymentStatusType": "RETIRED"}]},
           {"tool": "sql_query", "rows": [], "provenance": {"unmatched_values": {"PersonInChargeID": ["20120005"]}}}]
    r = check.check("퇴직자 20120005[R1]가 설비 담당자로 등록된 기록은 없습니다[R2].", src, "퇴직자가 설비 관리자로 남아 있는가?")
    assert r["ok"], r["problems"]
    # 상태 값 'PM'(다른 뜻의 열)을 제어모드 조건에 쓴 것은 여전히 짐작 — Q-SC04-06(3·8회차)
    pm = [{"tool": "sql_query", "rows": [{"EquipmentState": "PM"}, {"EquipmentState": "RUN"}]},
          {"tool": "sql_query", "rows": [], "provenance": {"unmatched_values": {"EquipmentControlMode": ["PM"]}}}]
    assert not check.check("계획보전(PM) 기록이 존재하지 않습니다[R2].", pm)["ok"]
    # 범위 열(PlantID)의 실제 값 P1·P2를 답에 적었다고 '실제 값을 들어 밝힘'으로 보지 않는다 — Q-SC04-06(⑥ v1.1 gpt-oss-20b)
    err = {"code": "invalid_args", "message": "column does not exist"}
    pm2 = [{"tool": "sql_query", "rows": [], "error": err}, {"tool": "sql_query", "rows": [], "error": err},
           {"tool": "sql_query", "rows": [], "provenance": {"unmatched_values": {"EquipmentControlMode": ["PM"]},
                                                            "filter_values": {"EquipmentControlMode": ["LOCAL", "ONLINE"], "PlantID": ["P1", "P2"]}}}]
    assert not check.check("계획보전(PM) 기록이 현재 범위(P1, P2)에서 존재하지 않습니다.\n**근거**: [R3] (조회 결과 0행)", pm2)["ok"]
    # 그 열의 실제 값을 들어 밝히면 인정(2회차 Q-SC04-18 방식)
    assert check.check("제어모드에 PM 값은 없고 실제 값은 LOCAL·ONLINE뿐입니다[R3].", pm2)["ok"]
    # 앞선 결과에 없던 값은 그대로 짐작
    assert not check.check("퇴직자가 담당한 설비는 없습니다[R2].", [src[0], {**src[1], "provenance": {"unmatched_values": {"PersonInChargeID": ["20990001"]}}}])["ok"]



def test_s9_6_q_sc04_08_hour_keys_and_all_grades():
    """⑥ 2026-12-14 Q-SC04-08: 시각 키가 "10.0"이라 어떤 답도 못 맞히던 채점 결함, 등급 조건 없는 질문은 모든 등급(컨설턴트: 있는 그대로)."""
    from ksxchat import evalrun as ER
    assert ER.key_str("hour", 10.0) == ER.HOUR_KEY + "10" and ER.key_str("ItemID", "A1") == "A1" and ER.key_str("level", 2.0) == "2"
    assert ER.key_in(ER.HOUR_KEY + "4", "04시 5건") and ER.key_in(ER.HOUR_KEY + "4", "| 4시 | 5 |") and ER.key_in(ER.HOUR_KEY + "4", "04:00~05:00")
    assert not ER.key_in(ER.HOUR_KEY + "4", "14시 5건, 2026-10-04 발생")           # 14시·날짜의 04에 걸리지 않음
    assert ER.key_in("10", "레벨 10") and not ER.key_in("10", "2026-10-01 발생")
    gold = [{"hour": float(h), "n": 5.0, "total": 111.0} for h in range(24)]
    q = {"id": "Q-T", "kind": "table", "key": ["hour"], "tol": 0}
    rows = "\n".join(f"| {h:02d}시 | 5 |" for h in range(24))
    r = ER.score(q, {"answer": f"A101 총 111건[R1].\n{rows}", "verified": True}, [], {"Q-T": gold})
    assert r["answer_ok"] and r["recall_key"] == 1.0
    band = "A101 총 111건[R1] — 10-02 06시~10-06 18시 매시간 연속. 06~18시 시간당 5건, 19~05시 4건(시간대 편향 없음)."
    r = ER.score(q, {"answer": band, "verified": True}, [], {"Q-T": [{"hour": float(h), "n": 5.0 if 6 <= h <= 18 else 4.0, "total": 111.0} for h in range(24)]})
    assert r["answer_ok"] and r["recall_key"] == 1.0                                   # 구간으로 기술한 분포도 인정(자정 넘는 구간 포함)
    assert not ER.key_in(ER.HOUR_KEY + "3", "06~18시 5건") and not ER.key_in(ER.HOUR_KEY + "3", "2026-10-02~05 발생")
    sch = json.load(open(os.path.join(ROOT, "services/ksxmcp/schemas/s9_tools.json"), encoding="utf-8"))
    al = [t for t in sch["servers"]["ksx-timeseries"] if t["name"] == "alarm_history"][0]
    assert "severity" not in al["inputSchema"]["properties"] and "by_severity" in al["description"]   # 원칙 D6(결정 #72): 등급 인자 없음
    from ksxchat import pipeline as PL
    src = (open(PL.__file__, encoding="utf-8").read() + _company_text())
    assert "고장 연동만이면 severity=HIGH" not in src and "항상 전 등급을 돌려준다" in src   # AI 지시가 HIGH 필터를 유도하지 않게(gpt-oss 3회 모두 HIGH)


def test_s9_6_q_sc03_20_event_anchored_window():
    """⑥ 2026-12-14 Q-SC03-20: '이상 전 24시간'은 사건 시점 기준 — 정답 키는 이상 시점, 기준 시각 직전 구간은 평균이 비슷해도 오답."""
    from ksxchat import evalrun as ER
    from ksxchat import pipeline as PL
    gold = {"Q-T": [{"onset": "2026-10-02T06:00:00", "avg_v": 210.0}]}
    q = {"id": "Q-T", "kind": "table", "key": ["onset"], "tol": 0.5}
    ok = "이상이 처음 발생한 2026-10-02 06:00 이전 24시간 — 평균 210.04°C[R2], 최고 225.49°C[R2]. 점진 상승 징후 없음."
    bad = "2026-10-19 17:00 ~ 2026-10-20 17:00 평균 209.8°C[R1], 최대 225.3°C[R1] — 징후 없음."
    assert ER.score(q, {"answer": ok, "verified": True}, [], gold)["answer_ok"]
    assert not ER.score(q, {"answer": bad, "verified": True}, [], gold)["answer_ok"]
    b2 = "첫 상한 초과 2026-10-02 06:10 기준 직전 24시간 평균 210.1°C[R1], 최대 237.1°C(06:00 급등)[R1]."   # 06:10 기준도 같은 사건(결정 #63)
    assert ER.score(q, {"answer": b2, "verified": True}, [], gold)["answer_ok"]
    assert "그 사건 시점이 기준" in (open(PL.__file__, encoding="utf-8").read() + _company_text())

def test_decision61_base_month_by_question_type():
    """결정 #61: 기간 없는 '집계' 질문만 기준월, 진단·추적·판단·기준정보·대상 찾기는 기간 제한 없음 — 정답과 AI 지시가 같은 기준."""
    import re
    import yaml
    sys.path.insert(0, os.path.join(ROOT, "tools", "ksxkg"))
    from ksxkg import evalset as EV
    from ksxkg.base import load_config
    from ksxchat import pipeline as PL
    assert "원인·관계·비교를 묻는 진단과 추적은 기간을 제한하지 않습니다" in (open(PL.__file__, encoding="utf-8").read() + _company_text())
    allq = EV.load_all(load_config("mapping/impix/s9_plan.yaml", ROOT))
    live = {q["id"]: q for q in allq["s1"] + allq["dev_new"] if not q.get("retired")}
    for i in ("Q-SC05-02", "Q-SC05-12", "D-SC03-08", "D-SC04-10", "D-SC05-06", "D-SC06-03", "Q-SC03-04", "Q-SC05-15"):
        assert re.search(r"'2026-10-01'", live[i]["sql"]) and ":as_of" in live[i]["sql"], i
    for i in ("Q-SC05-17", "Q-SC02-19", "Q-SC01-05", "Q-SC02-09"):          # 진단·대상 찾기·기준정보·대상의 값
        assert "'2026-10-01'" not in live[i]["sql"], i

def test_decision64_score_only_what_is_asked():
    """결정 #64(원칙 B6·C2): score 열만 채점(계산 재료·부가 수치는 채점 안 함), 날짜는 표기가 달라도 같다(10-02·10/2·10월 2일)."""
    from ksxchat import evalrun as ER
    gold = {"Q-T": [{"ProductionOrderID": "MO1", "qty": 400.0, "good": 387.0, "pct": 96.8},
                    {"ProductionOrderID": "MO2", "qty": 400.0, "good": 0.0, "pct": 0.0}]}
    q = {"id": "Q-T", "kind": "table", "key": ["ProductionOrderID"], "tol": 0.1}
    ans = "MO1 달성률 96.8%[R1], MO2 0%[R1]."
    assert not ER.score(q, {"answer": ans, "verified": True}, [], gold)["answer_ok"]          # 지시·완성 수량까지 요구하던 채점
    assert ER.score({**q, "score": ["pct"]}, {"answer": ans, "verified": True}, [], gold)["answer_ok"]
    assert ER.score({**q, "score": []}, {"answer": "MO1, MO2", "verified": True}, [], gold)["answer_ok"]   # 대상만 묻는 질문
    for t in ("2026-10-02", "10-02 06:10", "10/2", "10월 2일"):
        assert ER.date_in("2026-10-02", t), t
    assert not ER.date_in("2026-10-02", "2026-10-21") and not ER.date_in("2026-10-02", "110-02")
    g2 = {"Q-U": [{"ParameterID": "DCM-02_MOLD_TEMP", "first_over": "2026-10-02T06:10:00", "last_over": "2026-10-06T18:00:00", "n": 574.0, "max_value": 267.2}]}
    q2 = {"id": "Q-U", "kind": "table", "key": ["ParameterID", "first_over", "last_over"], "score": ["max_value"], "tol": 0.1}
    a2 = "DCM-02_MOLD_TEMP: 10월 2일 06:10부터 10월 6일 18:00까지 상한 초과, 최대 267.2℃[R1]."
    assert ER.score(q2, {"answer": a2, "verified": True}, [], g2)["answer_ok"]
    g3 = {"Q-V": [{"EquipmentState": s, "n": n} for s, n in (("DOWN", 31.0), ("IDLE", 244.0), ("NONSCHED", 376.0), ("PM", 68.0), ("RUN", 526.0))]}
    a3 = "SETUP 기록 없음. 상태별: RUN 526, NONSCHED 376, IDLE 244, PM 68, DOWN 31[R1]."      # 2단계 q38 Q-SC04-18
    assert ER.score({"id": "Q-V", "kind": "table", "key": ["EquipmentState"], "tol": 0}, {"answer": a3, "verified": True}, [], g3)["answer_ok"]

def test_decision65_recorded_vs_inferred_facts():
    """결정 #65(원칙 B7): AI 지시는 기록된 사실과 이은 사실(같은 설비·시간대·생산지시, 추론 규칙)을 구분해 근거와 함께 쓰게 하고,
    Q-SC02-23 정답은 S7 R-031과 같은 근거(보류 LOT의 생산지시에 수기 출처 입고)를 쓴다 — 수량 일치 같은 우연한 근거가 아니라."""
    sys.path.insert(0, os.path.join(ROOT, "tools", "ksxkg"))
    from ksxkg import evalset as EV
    from ksxkg.base import load_config
    from ksxchat import pipeline as PL
    assert "무엇으로 이었는지 근거와 함께 밝힌다" in (open(PL.__file__, encoding="utf-8").read() + _company_text())
    allq = EV.load_all(load_config("mapping/impix/s9_plan.yaml", ROOT))
    q = {x["id"]: x for x in allq["s1"] + allq["dev_new"]}
    assert "'MANUAL'" in q["Q-SC02-23"]["sql"] and '"ItemUnitQuantity" = (' not in q["Q-SC02-23"]["sql"]
    rq = open(os.path.join(ROOT, "ontologies/rules/R-031_held_lot_transaction.rq"), encoding="utf-8").read()
    assert "MANUAL" in rq                                                       # 정답과 추론 규칙이 같은 근거
    for i in ("Q-SC03-02", "Q-SC04-07", "D-SC04-16", "Q-SC05-04", "Q-SC07-16"):
        assert any("B7" in r for r in q[i].get("rubric") or []), i

def test_decision67_q_sc03_17_standard_difference():
    """결정 #67: Q-SC03-17은 품목별 실측 평균과 라우팅 표준의 차이를 채점 — 차이의 방향을 말로 쓴 답(7초 빠름 = −7)도 같다(C2)."""
    from ksxchat import evalrun as ER
    gold = {"Q-T": [{"ItemID": "HSG-A100", "actual_s": 48.0, "std_s": 45, "diff_s": 3.0},
                    {"ItemID": "HSG-B200", "actual_s": 48.0, "std_s": 55, "diff_s": -7.0}]}
    q = {"id": "Q-T", "kind": "table", "key": ["ItemID"], "score": ["actual_s", "diff_s"], "tol": 0.5}
    ok = "실측 평균 48.05초[R5]로 HSG-A100 표준 45초보다 약 3초 느리고, HSG-B200 표준 55초보다 약 7초 빠릅니다[R7]."
    one = "실측 평균 48.0초[R1]로 표준 45초(HSG-A100)보다 3초 깁니다[R2]."            # 품목 하나만 — 비교가 빠짐
    assert ER.score(q, {"answer": ok, "verified": True}, [], gold)["answer_ok"]
    assert not ER.score(q, {"answer": one, "verified": True}, [], gold)["answer_ok"]
    assert ER._has(-7.0, [7.0], 0.5) and not ER._has(7.0, [-7.0], 0.5) and not ER._has(-7.0, [8.0], 0.5)

def test_decision68_model_facing_text_has_no_question_hints():
    """결정 #68(원칙 D1): 모델에게 가는 AI 지시·도구 설명에 평가 문항의 정답 대상·값(LOT·오더·클레임 번호, 금액, 이상 설비 예시)과 문항용 힌트를 두지 않는다."""
    import glob
    import re
    from ksxchat import pipeline as PL
    texts = [PL.SYSTEM + _company_text(), PL.NUDGE, PL.FIX, PL.RETRY, PL.FALLBACK]
    for f in ["services/ksxmcp/schemas/s9_tools.json"] + glob.glob(os.path.join(ROOT, "ontologies/catalog/tools/*.json")):
        texts.append(open(os.path.join(ROOT, f), encoding="utf-8").read())
    spec = re.compile(r"\b[EH]26\d{4}[A-Z]\d\b|\bMO26\d{7}\b|\bSO26\d{7}\b|\bCL26\d\d-\d{3}\b|\b(DCM|CNC|LKT|ASM|WSH)-0\d\b|\d{1,3}(,\d{3})+원|결정 #\d+|사이클타임·제어모드|<설비 ID>|<LOT ID>")
    # 형식 예시(가짜 값)와 결정 #71 F-1의 고정 예시 설비(LKT-01 시험압력 — 이상·정답 대상이 아닌 측정 항목)는 허용. 자리표시(<설비 ID>)는
    # 모델이 글자 그대로 인자로 보냈다(⑥ 2026-12-15 gpt-oss Q-SC03-19)
    bad = [m.group(0) for t in texts for m in spec.finditer(t) if m.group(0) not in ("1,234,567원", "LKT-01")]
    assert not bad, bad




def test_s9_6_v16_stage2_false_blocks():
    """⑥ 2단계 v1.5(2026-12-10)에서 맞는 답을 막은 검사기 결함 6건(동결 v1.6). 고친 뒤에도 같은 꼴의 근거 없는 답은 막는다."""
    # ① 질문의 수만 되풀이한 문장은 수치 단정이 아니다 — gemma4-31b Q-SC01-19 "001에서 002로"
    q = "EWP-A100 BOM이 001에서 002로 바뀌며 추가된 자품목은?"
    bom = [{"tool": "get_struct", "rows": [{"ChildItemID": "HSG-A100", "Qty": 1}]},
           {"tool": "get_struct", "rows": [{"ChildItemID": "CON-3P", "Qty": 1}, {"ChildItemID": "BOX-EWP", "Qty": 0.1}]}]
    t = "EWP-A100의 BOM 버전이 001에서 002로 변경되면서 추가된 자품목은 다음과 같습니다.\n\n* **CON-3P** [R2]\n* **BOX-EWP** [R2]"
    assert check.check(t, bom, q)["ok"], check.check(t, bom, q)["problems"]
    # 질문에 없는 수를 더하면 여전히 근거가 필요하다(지어낸 '37개'는 막힘)
    assert not check.check(t.replace("변경되면서", "37개 라인으로 변경되면서"), bom, q)["ok"]
    # ② 되묻는 문장은 원인 주장이 아니다 — qwen3.8-27b Q-SC03-06
    assert not check.claim_problems("횟수는 63회입니다[R1].\n\n원인을 확인하려면 CNC-03의 알람 이력을 함께 조회해 보시겠어요?",
                                    [{"tool": "spec_out_windows", "rows": [{"n": 63}]}])
    assert check.claim_problems("횟수는 63회입니다[R1].\n\n원인은 공구 마모 때문입니다.", [{"tool": "spec_out_windows", "rows": [{"n": 63}]}])
    # ③ 정제 이력 판정 글의 작은 수("10배") — gemma4-26b Q-SC03-07
    cl = [{"tool": "get_cleansing_history", "rows": [{"rule": "R05", "value": 1083.0, "note": "규격 상한의 10배를 넘는 수집값 — 단위 오류 의심"}]}]
    assert check.check("값 1,083은 규격 상한의 10배를 넘어 단위 오류 의심으로 격리되었습니다[R1].", cl)["ok"]
    assert not check.check("값 1,083은 규격 상한의 20배를 넘어 격리되었습니다[R1].", cl)["ok"]
    # ④ "…[R1]:"로 끝나는 머리 줄이 빈 줄 아래 표를 이끈다 — qwen3.8-27b Q-SC03-07·20
    tp = [{"tool": "sql_query", "rows": [{"hr": "10/19 17:00", "avg": 208.6}, {"hr": "10/20 08:00", "avg": 215.4}]},
          {"tool": "alarm_history", "rows": []}]
    t = "시간대별 평균 추이 — 상승 추세 없음[R1]:\n\n| 시간대 | 평균 |\n|---|---|\n| 10/19 17:00 | 208.6 |\n| 10/20 08:00 | 215.4 |\n\n알람은 0건입니다[R2]."
    assert not any("근거 번호 없음" in p for p in check.check(t, tp)["problems"]), check.check(t, tp)["problems"]
    r = check.check(t.replace("[R1]:", ":"), tp)                       # 머리 줄에 인용이 없으면 표의 수가 있는 결과 번호를 붙인다(E1, #70)
    assert r["ok"] and "| 215.4 [R1] |" in r["text"], r
    # ⑤ 원인 코드를 옮겨 적은 문장은 원인 추정이 아니다 — qwen3.6 Q-SC04-03
    f = [{"tool": "equipment_faults", "rows": [{"등록원인": "EQ-006", "알람원인": "EQ-001-01"}]}]
    assert not check.claim_problems("10-07 고장: 등록 기준 원인(EQ-006 자재부족)과 알람 기준 원인(EQ-001-01 비상정지 발생)이 다릅니다. "
                                    "두 기록의 코드가 일치하지 않습니다[R1].", f)
    assert check.claim_problems("10-07 고장은 자재 공급 지연 때문입니다. 코드가 다릅니다[R1].", f)
    # ⑥ "이번 조회로는 확인되지 않았습니다[R2]" — 실패를 밝힌 인용 — qwen3.8-27b Q-SC03-07
    err = [{"tool": "sql_query", "rows": [{"v": 1}]}, {"tool": "sql_query", "error": {"code": "invalid_args"}, "rows": []}]
    assert not check.error_cite_problems("LOT 영향은 원장에 연결 열이 없어 이번 조회로는 확인되지 않았습니다[R2].", err)
    assert check.error_cite_problems("해당 LOT은 영향이 없습니다[R2].", err)


def test_s9_6_v16_grader():
    """⑥ 2단계(2026-12-10) 채점 결함 3건 — 맞는 답을 오답으로 채점(v1.6)."""
    from ksxchat import evalrun
    # ① 정답 행의 열이 여럿이면 num 열로 채점 — Q-SC02-18(lots 71이 아니라 수율 97.1, 허용 0.1)
    q = {"id": "Q", "kind": "number", "num": "yield_pct", "tol": 0.1}
    ans = {"Q": [{"lots": 71.0, "yield_pct": 97.1}]}
    assert evalrun.score(q, {"answer": "평균 수율은 97.0%입니다[R1].", "verified": True}, [], ans)["answer_ok"]
    assert not evalrun.score(q, {"answer": "평균 수율은 95.0%입니다[R1].", "verified": True}, [], ans)["answer_ok"]
    # ② "2일 10시간 5분" = 58.08시간 — Q-SC04-16
    q = {"id": "Q", "kind": "number", "tol": 0.5}
    ans = {"Q": [{"hours": 58.1}]}
    assert evalrun.score(q, {"answer": "간격은 2일 10시간 5분입니다.", "verified": True}, [], ans)["answer_ok"]
    assert not evalrun.score(q, {"answer": "간격은 10시간 35분입니다.", "verified": True}, [], ans)["answer_ok"]
    # ③ "인원은 없습니다"도 '없음' — Q-SC01-18
    assert check.NONE.search("퇴직자 중 설비 관리자로 등록된 인원은 없습니다.")


def test_s9_6_v16_label_keys():
    """정답 행의 이름표 열(window 등)은 답에 나올 말이 아니다 — 수치로만 채점(Q-SC03-20, v1.6)."""
    from ksxchat import evalrun
    q = {"id": "Q", "kind": "table", "key": ["window"], "tol": 0.5}
    ans = {"Q": [{"window": "before_24h", "avg_v": 210.0, "max_v": 225.5}, {"window": "jump", "avg_v": 237.114, "max_v": 237.114}]}
    ok = "직전 24시간 평균 210.0°C, 최대 225.5°C로 상승 징후가 없고, 06:00에 237.1°C로 급등했습니다."
    assert evalrun.score(q, {"answer": ok, "verified": True}, [], ans)["answer_ok"]
    assert not evalrun.score(q, {"answer": "직전 24시간 평균 210.0°C, 최대 225.5°C입니다.", "verified": True}, [], ans)["answer_ok"]


def test_decision51_names_identify():
    """결정 #51(2026-12-10): ID 없이 사람이 알아보는 이름으로 맞게 답하면 정답 — qwen3.6 Q-SC02-21 "CNC가공"."""
    from ksxchat import evalrun
    q = {"id": "Q", "kind": "table", "key": ["OperationID"], "tol": 0}
    ans = {"Q": [{"OperationID": "P100", "good": 9570.0}, {"OperationID": "P200", "good": 8740.0}]}
    text = "| 공정명 | 양품 |\n|---|---|\n| 다이캐스팅 | 9,570개 |\n| CNC가공 | 8,740개 |"
    names = {"P100": {"다이캐스팅"}, "P200": {"CNC가공"}}
    assert evalrun.score(q, {"answer": text, "verified": True}, [], ans, names)["answer_ok"]
    assert not evalrun.score(q, {"answer": text, "verified": True}, [], ans)["answer_ok"]          # 이름표 없이는 ID만
    assert not evalrun.score(q, {"answer": text.replace("8,740", "5,000"), "verified": True}, [], ans, names)["answer_ok"]  # 수가 틀리면 오답


def test_decision51_unique_day_identifies():
    """결정 #51: 정답 행 가운데 하나뿐인 날짜는 시각 없이도 식별(Q-SC04-03), 같은 날 두 건이면 시각이 필요."""
    from ksxchat import evalrun
    q = {"id": "Q", "kind": "table", "key": ["start"], "tol": 1}
    ans = {"Q": [{"start": "2026-10-04T04:30:00", "down_min": 90.0}, {"start": "2026-10-05T05:00:00", "down_min": 70.0}]}
    t = "- 2026-10-04: 정지 90분\n- 2026-10-05: 정지 70분"
    assert evalrun.score(q, {"answer": t, "verified": True}, [], ans)["answer_ok"]
    ans2 = {"Q": [{"start": "2026-10-04T04:30:00", "down_min": 90.0}, {"start": "2026-10-04T15:00:00", "down_min": 70.0}]}
    assert not evalrun.score(q, {"answer": t.replace("10-05", "10-04"), "verified": True}, [], ans2)["answer_ok"]


def test_s9_6_v18_retry_empty_is_asked_again_and_bare_small_numbers():
    """⑥ 2026-12-14 gpt-oss v1.7: 재생성이 빈 답이면 '빈 답변'으로 확정 못함(4건) → 본 단계처럼 한 번 더 묻는다(v1.8).
    그리고 '생산 191, 불량 17, 양품 174'의 단위 없는 17도 검산 재료(Q-SC02-02)."""
    kpi = ("ksx_kpi__get_kpi", {"kpi": "QM05"})
    fin, llm, _ = _run([kpi, "P100 PPM은 4,321입니다[R1].", "", "P100 PPM은 3,125입니다[R1]."])
    assert fin["verified"] and "3,125" in fin["answer"]
    assert "[안내] 답변이 비었습니다" in llm.seen[-1][0][-1]["content"]
    rows = [{"LotID": "E261005A1", "ProducedQuantity": 191.0, "DefectQuantity": 17.0},
            {"LotID": "H261005A1", "ProducedQuantity": 200.0, "DefectQuantity": 9.0}]
    src = [{"tool": "sql_query", "rows": rows}]
    assert check.check("- E261005A1: 생산수량 191, 불량수량 17, 양품수량 174 [R1]", src)["ok"]
    assert not check.check("- E261005A1: 생산수량 191, 불량수량 17, 양품수량 170 [R1]", src)["ok"]   # 계산이 틀리면 막힌다


def test_decision70_checker_blocks_facts_fixes_format():
    """결정 #70(원칙 E1·E2): 근거 번호 누락은 고쳐 통과, 사실 오류(어디에도 없는 수·틀린 인용·근거 없는 원인)는 막는다,
    조건·추가 조회 제안 문장은 단정이 아니다."""
    src = [{"tool": "sql_query", "rows": [{"EquipmentID": "CNC-03", "fails": 4}]},
           {"tool": "equipment_faults", "rows": [{"EquipmentID": "CNC-03", "원인": "EQ-004-02 공구마모", "start": "2026-10-07 06:10"}]}]
    q = "CNC-03 고장은?"
    r = check.check("CNC-03은 10월에 4건 고장났습니다.\n\n고장 원인은 EQ-004-02 공구마모입니다[R2].", src, q)
    assert r["ok"] and "4건 고장났습니다[R1]." in r["text"], r                      # 수가 R1에 있음 → [R1]
    r = check.check("CNC-03은 10월에 7건 고장났습니다.\n\n원인은 공구마모입니다[R2].", src, q)
    assert not r["ok"] and any("근거 번호 없음" in p or "근거에 없는" in p for p in r["problems"])   # 어디에도 없는 수(F1)
    r = check.check("CNC-03은 10월에 4건 고장났습니다[R2].\n\n원인은 공구마모입니다[R2].", src, q)
    assert not r["ok"] and r["unsupported"] == [4.0]                                 # 번호를 단 결과에 없는 수 — 틀린 인용(F1), 고치지 않음
    r = check.check("CNC-03은 10월에 4건 고장났습니다[R1].\n\n공구마모 때문에 고장이 났습니다.", src, q)
    assert r["ok"] and "공구마모 때문에 고장이 났습니다[R2]." in r["text"], r       # 원인 결과의 값을 옮긴 원인 문장 → [R2]
    r = check.check("CNC-03은 10월에 4건 고장났습니다[R1].\n\n작업자 숙련도 부족 때문입니다.", src, q)
    assert not r["ok"] and any("원인" in p for p in r["problems"])                   # 근거 없는 원인(F4)
    assert not check.claim_problems("구체적인 조치 절차는 이번 조회 범위에 포함되지 않아 확인된 데이터가 없습니다.", src)   # 확인 못 함('없음'은 F3)
    assert not check.check("CNC-03은 10월에 4건 고장났습니다[R1].\n\n센서 이상 때문일 수 있습니다.", src, q)["ok"]   # 가능성으로 쓴 원인도 짐작(B7) — 막음
    r = check.check("CNC-03은 10월에 4건 고장났습니다[R1].\n\n센서 교정 점검이 필요할 수 있습니다.", src, q)
    assert r["ok"] and "센서 교정" not in r["text"] and r["notes"]               # 근거 없는 조치 권고는 빼고 알림(결정 #82-1)
    for t in ("원인을 확인하려면 설비 상태·알람 이력을 함께 조회해 보시겠어요?", "상세 원인은 별도 문서 검색이 필요합니다.",
              "금형온도 이상으로 인한 고장이나 규격 이탈은 없었습니다.",
              "원인에 대한 추가 정보가 필요하면 정제 이력 도구를 호출해 확인해 보시기 바랍니다."):
        assert check.check("CNC-03은 10월에 4건 고장났습니다[R1].\n\n" + t, src, q)["ok"], t   # 단정하지 않는 문장


def test_decision70_recheck_latest_and_question_key(tmp_path):
    """결정 #70 재검사: 모델·질문마다 가장 늦은 기록, 질문 문구는 괄호 속 원천 코드를 빼고 맞춘다(#66 전후 문구)."""
    from ksxchat import recheck
    log = tmp_path / "c.jsonl"
    recs = [{"at": "2026-12-10T01:00:00", "question": "q1", "tools": [{"n": 1}], "metrics": {"model": "m"}, "answer": "old"},
            {"at": "2026-12-10T06:00:00", "question": "q1", "tools": [{"n": 1}], "metrics": {"model": "m"}, "answer": "new"},
            {"at": "2026-12-10T07:00:00", "question": "q1", "tools": None, "metrics": {"model": "m"}, "answer": "LLM 오류"}]
    log.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in recs), encoding="utf-8")
    got = recheck.latest([str(log)])
    assert len(got) == 1 and got[0]["answer"] == "new"
    assert recheck._key("MES에서는 보류(H)인데 ERP에서 입고·출하된 LOT은?") == recheck._key("MES에서는 보류인데 ERP에서 입고·출하된 LOT은?")


def test_decision71_checker_and_scorer_read_values():
    """결정 #71 F-4·F-5: ID 속 숫자는 수량이 아님, 도구 설명 글의 수(±10분), 초↔분 환산은 근거. 채점은 시:분:초 기간을 분으로 읽는다."""
    lots = [{"tool": "get_cleansing_history", "rows": [{"lotID": "E261008B1", "src_value": "MO260999001"}]}, {"tool": "x", "rows": [{"a": 1}]}]
    assert check.check("ERP MO 260999001에 묶인 LOT은 E261008B1입니다[R1].", lots, "q")["ok"]
    assert not check.check("오더 수량은 260999002개입니다[R1].", lots, "q")["ok"]           # ID와 다른 수는 그대로 막음
    ef = [{"tool": "equipment_faults", "rows": [{"등록_정지분": 90}], "provenance": {"store": "같은 장비·정지 시작 ±10분 짝짓기"}},
          {"tool": "x", "rows": [{"a": 1}]}]
    assert check.check("정지 시작 ±10분 안의 알람과 짝지어 90분 정지를 확인했습니다[R1].", ef, "q")["ok"]
    sec = [{"tool": "sql_query", "rows": [{"mode": "LOCAL", "seconds": 445740}]}, {"tool": "x", "rows": [{"a": 1}]}]
    assert check.check("LOCAL 운전은 7,429분입니다[R1].", sec, "q")["ok"]
    from ksxchat.evalrun import duration_numbers
    got = duration_numbers("| A200 | 01:46:14 | 2026-10-04 04:30:00 |")
    assert any(abs(x - 106.23) < 0.05 for x in got) and not any(abs(x - 270) < 0.5 for x in got)   # 시각(04:30)은 기간이 아님


def test_decision72_query_time_is_after_all_records():
    """결정 #72(원칙 B4 개정): 질의 시점은 원장 마지막 기록 이후 — 기록은 모두 과거. 기간 없는 집계만 가장 최근 월, 사건·이상·진단은
    원장 전부(기간 인자를 넣지 않음). S1 KPI 기준값 비교만 S1 기준 일시."""
    import yaml
    sys.path.insert(0, os.path.join(ROOT, "tools", "ksxkg"))
    from ksxkg import evalset as EV
    from ksxkg.base import load_config
    from ksxchat import pipeline as PL
    src = (open(PL.__file__, encoding="utf-8").read() + _company_text())
    assert "원장의 마지막 기록 시각" in src and "기간 인자(from·to)를 넣지 말고" in src and "가장 최근 월" in src
    live = {q["id"]: q for q in EV.load_all(load_config("mapping/impix/s9_plan.yaml", ROOT))["s1"]}
    assert "'2026-10-01'" not in live["Q-SC03-06"]["sql"]                           # 이상 찾기 — 원장 전부
    plan = yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9_plan.yaml"), encoding="utf-8"))
    assert plan["eval"]["as_of"] == plan["mcp"]["as_of"] and plan["eval"]["as_of"] != "2026-10-20 17:00"   # 질의 시점 = 원장 마지막 기록
    assert 'as_of=sp["_catalog"]["as_of"]' in open(os.path.join(ROOT, "services", "ksxmcp", "ksxmcp", "kpicheck.py"), encoding="utf-8").read()


def test_decision72_business_terms_and_ids():
    """결정 #72(원칙 D5): 모델에게 가는 글에서 원천 테이블·열 이름을 빼고, 답의 ID는 근거 표기로 고치거나(형식) 근거에 없으면 막는다(사실)."""
    sys.path.insert(0, os.path.join(ROOT, "services", "ksxmcp"))
    from ksxmcp.core import business_text, result
    assert business_text("ERP 생산오더(erp.tb_pp_mo)") == "ERP 생산오더"
    assert "stat_cd" not in business_text("MES 설비 상태 이력(mes.tb_eqp_stat, stat_cd=3) — 현장")
    assert business_text("MES IMP1 → P1") == "MES IMP1 → P1"                                   # 원천 코드 대응은 그대로
    assert "tb_alarm" not in json.dumps(result([], {"store": "MES 알람 이력(mes.tb_alarm)"}, {}), ensure_ascii=False)
    src = [{"tool": "get_cleansing_history", "rows": [{"lotID": "E261008B1", "src_value": "MO260999001"}]}, {"tool": "x", "rows": [{"a": 1}]}]
    r = check.check("ERP MO 260999001에 묶인 LOT은 E261008B1입니다[R1].", src, "q")
    assert r["ok"] and "MO260999001" in r["text"] and r["id_fixed"]
    r = check.check("LOT은 E261008B1이며 원천은 erp.tb_pp_mo입니다[R1].", src, "q")
    assert r["ok"] and any("원천 이름" in n for n in r["notes"])                            # 원천 이름은 알림(형식)


def test_decision73_empty_after_only_errors_keeps_tools_and_logs_steps():
    # 원칙 G-2: 6회차 Q-SC03-19 — not_found 뒤 빈 답에 도구를 빼서 회복할 길이 막혔다(빈 답 세 번 → 확정 못함)
    from ksxchat import pipeline as pl

    class ErrHub(_Hub):
        async def call(self, srv, tool, args):
            self.calls.append((srv, tool, args))
            if args.get("query") == "bad":
                return {"error": {"code": "not_found", "message": "없음", "suggest": ["good"]}}
            return await super().call(srv, tool, args)

    import asyncio
    llm, hub = _LLM([("ksx_docs__search_docs", {"query": "bad"}), "", ("ksx_docs__search_docs", {"query": "good"}),
                     "문서 SOP-DC-001이 있습니다[R2]."]), ErrHub()
    p = pl.Pipeline(llm, hub, {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                    pl.Settings(hints=False, log_dir="/tmp/ksxchat-test"), ROOT)

    async def go():
        return [ev async for ev in p.run("질문")]
    fin = asyncio.run(go())[-1]
    assert fin["verified"] and [c[2]["query"] for c in hub.calls][0] == "bad" and hub.calls[-1][2] == {"query": "good"}
    assert llm.seen[2][1] is True                                          # 빈 답 뒤에도 도구를 준다
    assert "아직 성공한 조회가 없습니다" in llm.seen[2][0][-1]["content"] and "not_found" in llm.seen[2][0][-1]["content"]
    # 성공한 결과가 있으면 지금처럼 도구 없이 답하게 한다
    fin, llm, _ = _run([("ksx_docs__search_docs", {"query": "a"}), "", "문서 SOP-DC-001이 있습니다[R1]."])
    assert fin["verified"] and llm.seen[2][1] is False
    # G-2b: 단계별 종료 사유·추론 길이·호출 수 기록
    log = fin["metrics"]["step_log"]
    assert [e["calls"] for e in log[:2]] == [1, 0] and {"finish", "reasoning_chars", "content_chars", "tools"} <= set(log[0])


def test_decision73_quantity_is_not_an_identifier_rule_in_prompt():
    from ksxchat.pipeline import Pipeline

    class H:
        schemas = {}
    s = Pipeline(None, H(), {"site": "HQ", "plants": ["P1"]}, "2026-10-20 23:50", settings=_impix_settings(), repo=ROOT, ent="IMPIX").system([])
    assert "숫자+단위" in s and "수량이지 식별자가 아니다" in s


def test_decision75_ground_block_in_system_prompt():
    from ksxchat.pipeline import Pipeline, Settings

    class H:
        schemas = {}
    p = Pipeline(None, H(), {"site": "HQ", "plants": ["P1"]}, "2026-10-20 23:50", settings=_impix_settings(), repo=ROOT, ent="IMPIX")
    s = p.system([], "", "· 개체: 공정 P100(주조)")
    assert "[질문 연결" in s and "공정 P100(주조)" in s
    assert "[질문 연결" not in p.system([])
    os.environ["KSX_GROUND"] = "1"
    try:
        assert Settings.from_plan({}).ground is True
    finally:
        del os.environ["KSX_GROUND"]
    assert Settings.from_plan({}).ground is False


def test_decision76_measure_env_recorded():
    # 원칙 F5: 측정 환경(LLM 서버 버전·질문 연결)을 결과에 남긴다 — 서버가 없으면 None
    from types import SimpleNamespace
    from ksxchat.evalrun import measure_env
    cc = SimpleNamespace(settings=SimpleNamespace(ground=True, prefetch=False), llm=SimpleNamespace(url="http://127.0.0.1:9/v1", temperature=0.0))
    assert measure_env(cc) == {"ground": True, "prefetch": False, "temperature": 0.0, "server": None,
                               "aux_prompt": False, "aux_checks": False,    # PB-008·원칙 F8: 보조 층 적용 여부(결정 #119 기본 끔)
                               "endpoint": "127.0.0.1", "served": None,     # #80: 주소·모델 ID도 남김
                               "budget": {k: None for k in ("max_steps", "max_error_steps", "max_same_tool", "max_rows",
                                                            "max_chars", "max_context_chars")},   # #98: 한도도 남김
                               "api": "chat", "cache": False, "plan_line": False, "parallel_tools": False,   # #142: 호출 형식·캐시·진행 문장·병렬
                               "tool_model": None, "answer_style": "full", "composite_tools": False,          # #144: 도구 단계 모델·답 길이·묶음 도구
                               "batch_tools": False}                                                          # #148: 조회 묶기
    sh = open(os.path.join(ROOT, "infra/gpu/runpod/llm.sh"), encoding="utf-8").read()
    assert 'VLLM_VERSION=${VLLM_VERSION:-0.35.0}' in sh and '"vllm==$VLLM_VERSION"' in sh and 'install -q "vllm>=' not in sh


def test_decision77_plan_prefetch_general_rules():
    # 결정 #77: 원장에서 사라진 사실(격리·참조 비움·참조 바꿈)의 정제 결정만, 질문 개체·구절로 연결된 것만; 추론 사건은 사건 이름이 맞은 것만
    from ksxchat.pipeline import plan_prefetch
    schemas = {"ksx-ledger": {"get_cleansing_history": {}}, "ksx-ontology": {"find_inferred_events": {}}}
    row = {"cleansing": [{"rule_id": "R05", "action": "quarantine", "why": "개체: LKT-02"},
                         {"rule_id": "R04", "action": "nullify_orphan", "why": "구절: ERP에 없"},
                         {"rule_id": "R07", "action": "correct", "why": "구절: 완공 양품"},       # 보정 — 원장에 고친 값이 있음
                         {"rule_id": "R01", "action": "dedupe", "why": "개체: EWP-A100"},
                         {"rule_id": "R02", "action": "quarantine", "why": "말: 품목, 자품목"}],   # 낱말 일치는 뺌
           "inferred_events": [{"rule_id": "R-031", "why": "사건 이름: 보류, 출하, 입고"},
                               {"rule_id": "R-020", "why": "연결된 개체가 대상"}]}
    got = [(t, a["rule"]) for _, t, a, _ in plan_prefetch(row, schemas)]
    assert got == [("get_cleansing_history", "R05"), ("get_cleansing_history", "R04"), ("find_inferred_events", "R-031")]
    assert plan_prefetch(row, {}) == []                                   # 도구가 없으면 아무것도


def test_decision77_prefetch_runs_before_model_and_is_citable():
    import asyncio
    from ksxchat.pipeline import Pipeline, Settings

    class GHub(_Hub):
        schemas = {**_Hub.schemas, "ksx-ontology": {"ground_question": {"inputSchema": {"type": "object", "x-internal": True}}},
                   "ksx-ledger": {"get_cleansing_history": {"name": "get_cleansing_history", "description": "c", "inputSchema": {"type": "object"}}}}

        async def call(self, srv, tool, args):
            self.calls.append((srv, tool, args))
            if tool == "ground_question":
                return {"rows": [{"entities": [], "cleansing": [{"rule_id": "R05", "action": "quarantine", "why": "개체: LKT-02"}]}],
                        "provenance": {"text": "· 정제 결정: R05"}}
            return {"rows": [{"rule_id": "R05", "value": 1083}], "provenance": {}}

    llm, hub = _LLM(["격리된 스파이크 값 1083이 있습니다[R1]."]), GHub()
    p = Pipeline(llm, hub, {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 23:50",
                 Settings(hints=False, log_dir="/tmp/ksxchat-test", prefetch=True), ROOT)

    async def go():
        return [ev async for ev in p.run("LKT-02 누설량 스파이크")]
    fin = asyncio.run(go())[-1]
    assert ("ksx-ledger", "get_cleansing_history", {"rule": "R05"}) in hub.calls
    first = llm.seen[0][0]
    assert first[-1]["role"] == "tool" and first[-1]["content"].startswith("[R1] ksx-ledger.get_cleansing_history 결과(질문과 이어진 근거")
    assert "[질문 연결" not in first[0]["content"]                       # 글 칸은 ground=False면 넣지 않음
    assert fin["verified"] and fin["metrics"]["prefetch"] == ["get_cleansing_history:R05:1"]


def test_decision78_rule_ids_are_data_not_citations():
    # 결정 #78-1: 2026-12-16 02:09 Q-SC02-13 — 정제 규칙 'R04'를 근거 [R4]로 읽어 맞는 답을 '없는 근거 번호'로 막음
    src = [{"rows": [{"rule_id": "R03", "LotID": "E260925A2"}], "args": {"rule": "R03"}, "provenance": {}},
           {"rows": [{"rule_id": "R04", "LotID": "H260925A2"}, {"rule_id": "R04", "LotID": "E261008B1"}], "args": {"rule": "R04"}, "provenance": {}}]
    text = ("ERP에 없는 오더를 참조한 LOT은 H260925A2, E261008B1, E260925A2입니다[R2][R1].\n\n"
            "**근거**:\n- R04 정제 기록(정제 규칙 [R04], R03)에 따라 오더 참조만 비웠습니다[R2].")
    r = check.check(text, src)
    assert r["ok"], r["problems"]
    assert r["cited"] == [1, 2] and "R04 정제 기록" in r["text"]            # 데이터는 그대로 둔다
    # 0으로 채운 번호는 결과 수와 관계없이 근거 번호가 아니다
    assert check.CITE.findall("[R01][R1][R10]") == ["1", "10"]
    # 결과 수보다 큰 R번호가 결과에 값으로 있으면 데이터 — 진짜 근거 번호(결과 안 번호)는 그대로
    src10 = [{"rows": [{"rule_id": "R10", "n": 7}], "provenance": {}}]
    assert check.check("규칙 [R10]로 격리한 값은 7건입니다[R1].", src10)["ok"]
    assert not check.check("7건입니다[R3].", src10)["ok"]                    # 결과에 없는 번호는 여전히 막는다
    assert check.DATA_RTOKENS.get() == frozenset()                          # check() 밖으로 새지 않음


def test_decision78_requery_keeps_tools_and_confirmed_evidence():
    # 결정 #78-2: 2026-12-16 02:09 Q-SC02-23 — 추론 결과 [R1]이 있는데 LOT 번호로 다시 찾은 0행(원장에 없는 조건 값)으로
    # '입고 기록 없음'을 섞음 → 도구 없는 다시 쓰기가 [R1]까지 버리고 '조건 값을 확인하지 못했습니다'만 남김
    import asyncio
    from ksxchat.pipeline import REQUERY, RETRY, Pipeline, Settings

    class EHub(_Hub):
        schemas = {"ksx-ontology": {"find_inferred_events": {"name": "find_inferred_events", "description": "e", "inputSchema": {"type": "object"}}},
                   "ksx-ledger": {"sql_query": {"name": "sql_query", "description": "s", "inputSchema": {"type": "object"}}}}

        async def call(self, srv, tool, args):
            self.calls.append((srv, tool, args))
            if tool == "find_inferred_events":
                return {"rows": [{"subject": "E261003A1", "release_doc": "DL2610080247", "incoming_doc": "PR261008SP1"}], "provenance": {}}
            return {"rows": [], "provenance": {"unmatched_values": {"LotID": ["E261003A1"]}, "filter_values": {"LotID": ["E261001A1", "E261002A1"]}}}

    draft = "보류 LOT E261003A1은 DL2610080247로 출하됐습니다[R1].\n\n생산입고에는 입고 기록이 없습니다[R2]."
    final = "보류 LOT E261003A1은 DL2610080247로 출하되고 PR261008SP1로 수기 입고됐습니다[R1]."
    llm, hub = _LLM([("ksx_ontology__find_inferred_events", {"rule": "R-031"}),
                     ("ksx_ledger__sql_query", {"sql": "select 1"}), draft, final]), EHub()
    p = Pipeline(llm, hub, {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                 Settings(hints=False, log_dir="/tmp/ksxchat-test"), ROOT)

    async def go():
        return [ev async for ev in p.run("MES에서는 보류인데 ERP에서 입고·출하된 LOT은?")]
    fin = asyncio.run(go())[-1]
    msgs, with_tools = llm.seen[3]
    assert with_tools                                                     # 도구를 남긴 채 되돌림
    assert msgs[-1]["content"].startswith("[검사 결과] 이 답은 확정할 수 없습니다") and "원장에 없는 조건 값" in msgs[-1]["content"]
    assert fin["verified"] and fin["metrics"]["requeried"] == 1 and "PR261008SP1" in fin["answer"]
    # 다시 쓰기 안내도 확인된 근거를 버리지 말라고 말한다
    assert "확인된 내용은 버리지 말고" in RETRY and "다른 도구 결과([R번호])로 확인된 내용만으로" in REQUERY


def test_decision78_time_range_covers_gold_rows():
    # 결정 #78-3(채점 기준, 컨설턴트 승인): 2026-12-16 Q-SC03-07 — "09:00 ~ 10:00, 7건"은 정답 시각 7개를 모두 말한 것
    from ksxchat.evalrun import range_keys, score
    keys = {f"2026-10-11T{h:02d}:{m:02d}:00" for h, m in [(9, 0), (9, 10), (9, 20), (9, 30), (9, 40), (9, 50), (10, 0)]}
    assert range_keys(keys, "스파이크는 2026-10-11 09:00 ~ 10:00 (10분 간격, 총 7 개 측정)입니다.") == keys
    assert range_keys(keys, "10-11 09:00~10:00 사이 7건") == keys                          # 연도 생략 표기
    assert range_keys(keys, "2026-10-11 09:00 ~ 10:00 사이 5건") == set()                  # 건수가 다르면 아님
    assert range_keys(keys, "2026-10-11 08:00 ~ 10:00 7건") == set()                       # 끝이 정답 키가 아니면 아님(넓게 짐작한 구간)
    assert range_keys(keys, "2026-10-11 09:00 ~ 10:00") == set()                           # 건수를 말하지 않으면 아님
    gold = [{"EventDateTime": k, "value": v} for k, v in zip(sorted(keys), [1083, 762, 408, 913, 1142, 307, 724])]
    q = {"id": "Q", "kind": "table", "key": ["EventDateTime"], "expect": "answer", "tools": []}
    ans = ("2026-10-11 09:00 ~ 10:00 동안 7건: 1083, 762, 408, 913, 1142, 307, 724 cm³/min — 단위 오류 의심으로 R05 격리[R1].")
    r = score(q, {"answer": ans, "verified": True}, [], {"Q": gold})
    assert r["recall_key"] == 1.0 and r["answer_ok"]


def test_decision78_measure_env_warmup_and_prefix_cache():
    # 결정 #78-4(F5 보강): 2026-12-16 같은 조건 두 회차의 같은 답 2/24 — 서버를 띄운 뒤 첫 회차는 준비 회차로 표시, 앞부분 캐시를 남긴다
    from ksxchat import evalrun as ER
    m = ('# HELP x\nvllm:request_success_total{finished_reason="stop",model_name="g"} 7.0\n'
         'vllm:request_success_total{finished_reason="length",model_name="g"} 2.0\nvllm:prefix_cache_queries_total{model_name="g"} 1500.0\n')
    assert ER.parse_counters(m) == {"requests": 9, "prefix_queries": 1500.0}
    assert ER.parse_counters("nothing") == {"requests": None, "prefix_queries": None}

    class C:
        settings = type("S", (), {"ground": False, "prefetch": True})()
        llm = type("L", (), {"temperature": 0.0, "url": "http://127.0.0.1:9/v1"})()
    orig = ER.server_counters
    try:
        ER.server_counters = lambda cc: {"requests": 120, "prefix_queries": 9000.0}
        env = ER.measure_env(C(), {"requests": 9, "prefix_queries": 1500.0})
        assert env["warmup"] is True and env["prefix_cache"] is True and env["served_before"] == 9
        ER.server_counters = lambda cc: {"requests": 300, "prefix_queries": 0.0}
        env = ER.measure_env(C(), {"requests": 210, "prefix_queries": 0.0})
        assert env["warmup"] is False and env["prefix_cache"] is False
    finally:
        ER.server_counters = orig
    # 두 회차 비교
    import pathlib
    import tempfile
    tmp = pathlib.Path(tempfile.mkdtemp())
    a, b = tmp / "a.jsonl", tmp / "b.jsonl"
    a.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in [
        {"id": "Q1", "answer": "x", "used": ["t"], "answer_ok": True}, {"id": "Q2", "answer": "y", "used": ["t"], "answer_ok": False}]))
    b.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in [
        {"id": "Q1", "answer": "x", "used": ["t"], "answer_ok": True}, {"id": "Q2", "answer": "z", "used": ["t"], "answer_ok": True}]))
    d = ER.diff_runs(str(a), str(b))
    assert d["same"] == 1 and d["ok_a"] == 1 and d["ok_b"] == 2 and d["flips"] == [("Q2", False, True)]


def test_decision78_llm_sh_prefix_cache_switch():
    s = open(os.path.join(ROOT, "infra/gpu/runpod/llm.sh"), encoding="utf-8").read()
    g = open(os.path.join(ROOT, "infra/gpu/runpod/gpu.sh"), encoding="utf-8").read()
    assert 'PREFIX_CACHE:-1}" = "0" ]; then PC=--no-enable-prefix-caching' in s and "--enable-auto-tool-choice $PC" in s
    assert "PREFIX_CACHE=${PREFIX_CACHE:-1} VLLM_VENV=${VLLM_VENV:-/workspace/venv-vllm} bash /workspace/ksx-gpu/llm.sh" in g   # #81 가상환경 위치


def test_decision79_listing_exemption_needs_row_value_in_each_none_sentence():
    # 결정 #79(E1 보강): 2026-12-16 Q-SC02-23 — 행 값을 목록으로 보이며 행 값 없는 '없음' 문장을 단정한 답이 '없음' 검사를 건너뜀
    from ksxchat import check as C
    ev = {"tool": "find_inferred_events", "rows": [{"subject": "E261003A1", "rule": "R-031", "event": "보류 LOT의 출하·수기 입고"}]}
    zero = {"tool": "sql_query", "rows": [], "provenance": {"unmatched_values": {"LotID": ["E261003A1"]}}}
    cl = {"tool": "get_cleansing_history", "rows": [{"rule_id": "R03", "action": "nullify_orphan", "noun": "ProductIncoming"},
                                                   {"rule_id": "R03", "action": "nullify_orphan", "noun": "ProductIncoming"}]}
    bad = ("보류 LOT E261003A1은 '보류 LOT의 출하·수기 입고' 사건이 추론됐습니다[R1].\n\n"
           "ERP 원장에는 해당 LOT의 입고·출하 기록이 없습니다.\n\n"
           "- 정제 규칙 R03 nullify_orphan 처리[R3]\n- ProductIncoming 2행[R3]")
    assert C.absence_problems(bad, [ev, zero, cl])                          # 막힘(0행 [R2]는 원장에 없는 조건 값)
    # 같은 모양이라도 '없음' 문장에 인용 결과의 행 값이 있으면 행 설명 — Q-SC02-13
    lots = {"tool": "get_cleansing_history", "rows": [{"rule_id": "R04", "LotID": "H260925A2", "order": "MO260999001"},
                                                     {"rule_id": "R04", "LotID": "E260925A2", "order": "MO260999001"}]}
    ok = ("ERP에 존재하지 않는 오더(MO260999001)를 참조한 LOT[R1]:\n- H260925A2[R1]\n- E260925A2[R1]")
    assert C.absence_problems(ok, [lots]) == []
    # 실제 Q-SC02-13(2026-12-16 04:11): '없음' 문장의 MO260999001은 정제 기록 원천 행(row_data) 안쪽 값
    cl13 = {"tool": "get_cleansing_history", "rows": [{"rule_id": "R04", "action": "nullify_orphan", "noun": "Lot",
                                                       "row_data": {"LotID": "H260925A2", "ProductionOrderID": "MO260999001"}},
                                                      {"rule_id": "R04", "action": "nullify_orphan", "noun": "Lot",
                                                       "row_data": {"LotID": "E261008B1", "ProductionOrderID": "MO260999001"}}]}
    t13 = ("| LOT ID | 생산지시 |\n|---|---|\n| H260925A2 | MO260999001 |\n| E261008B1 | MO260999001 |\n\n"
           "- 해당 LOT들은 모두 MO260999001이며, ERP 시스템에 해당 제조오더가 존재하지 않음이 기록되었습니다[R1].")
    assert C.absence_problems(t13, [cl13]) == []
    assert C.none_clauses("가. 기록이 없습니다.\n나") == ["기록이 없습니다."]
    assert C.none_clauses("ERP에 존재하지 않는 제조오더를 가진 LOT은 다음과 같습니다[R2].") == []      # 꾸밈말은 단정이 아님
    assert C.none_clauses("기록이 존재하지 않으며, 제거된 것으로 보입니다.") != []


def test_decision80_api_models_config_body_and_probe():
    # 결정 #80: 상한 측정(상용 API) — Claude 4.7 이후 temperature<1이면 400, OpenAI 추론 모델은 max_completion_tokens
    from ksxchat import config as CF
    from ksxchat import llm as L
    keep = {k: os.environ.get(k) for k in ("KSX_LLM_MODEL", "KSX_LLM_URL", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "KSX_LLM_SERVED")}
    try:
        os.environ.update({"KSX_LLM_MODEL": "claude-opus-5.5", "KSX_LLM_URL": "", "ANTHROPIC_API_KEY": "sk-test"})
        os.environ.pop("KSX_LLM_SERVED", None)
        cc = CF.load("mapping/impix/s9_plan.yaml", ROOT)
        assert cc.llm.url == "https://api.anthropic.com/v1" and cc.llm.model == "claude-opus-5-5" and cc.llm.api_key == "sk-test"
        b = cc.llm._body([{"role": "user", "content": "x"}], [{"type": "function"}])
        assert "temperature" not in b and b["max_tokens"] == 8000 and b["tool_choice"] == "auto"
        os.environ.update({"KSX_LLM_MODEL": "openai-top", "OPENAI_API_KEY": "sk-o", "KSX_LLM_SERVED": "gpt-6.2-sol"})
        cc = CF.load("mapping/impix/s9_plan.yaml", ROOT)
        b = cc.llm._body([{"role": "user", "content": "x"}])
        assert cc.llm.model == "gpt-6.2-sol" and "max_tokens" not in b and b["max_completion_tokens"] == 8000 and "temperature" not in b
        os.environ.update({"KSX_LLM_MODEL": "gpt-oss-20b"})
        os.environ.pop("KSX_LLM_SERVED", None)
        cc = CF.load("mapping/impix/s9_plan.yaml", ROOT)                  # vLLM 경로는 그대로
        assert cc.llm.url == "http://host.docker.internal:8000/v1" and cc.llm._body([])["temperature"] == 0
    finally:
        for k, v in keep.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    x = L.LLM(url="http://x/v1", model="m")
    x.complete = lambda *a, **k: {"message": {"tool_calls": [{"function": {"name": "lookup_equipment", "arguments": '{"equipment_id":"LKT-01"}'}}]},
                                  "ms": 5, "finish": "tool_calls"}
    assert L.probe(x)["ok"]
    x.complete = lambda *a, **k: {"message": {"content": "LKT-01은 누설시험기입니다."}, "ms": 5, "finish": "stop"}
    assert not L.probe(x)["ok"]


def test_decision82_checker_e1_reinforced():
    # 결정 #82(E1 보강): 2026-12-16 gpt-oss-120b — 맞는 답을 형식·계산 문제로 막던 네 경우
    from ksxchat import check as C
    # ① 근거 없는 조치 권고 문장은 빼고 알림(Q-SC03-07: 원인까지 맞힌 답)
    cl = {"tool": "get_cleansing_history", "rows": [{"rule_id": "R05", "action": "quarantine", "note": "규격 상한의 10배를 넘는 수집값 — 단위 오류 의심"}] * 7}
    t = ("LKT-02 누설량 스파이크는 2026-10-11 09:00 ~ 10:00의 7건으로, R05 규칙(단위 오류 의심)으로 격리됐습니다[R1].\n\n"
         "위 조치를 수행하면 향후 동일한 스파이크 발생을 예방할 수 있으니 센서 점검을 권장합니다.")
    r = C.check(t, [cl], "LKT-02 누설량의 비정상 스파이크와 원인은?")
    assert r["ok"] and "권장" not in r["text"] and "R05" in r["text"] and r["notes"]
    # 원인 단정은 여전히 막는다
    assert not C.check("스파이크는 7건입니다[R1].\n\n작업자 실수 때문입니다.", [cl], "q")["ok"]
    # ② 인용 없는 표는 바로 앞 문단의 인용을 이어받는다(Q-SC04-03)
    ef = {"tool": "equipment_faults", "rows": [{"정지시작": "2026-10-04 04:30", "정지분": 90, "등록_원인코드": "EQ-003", "비고": "냉각수 점검"}]}
    t = ("DCM-02의 고장 1건을 확인했습니다[R1].\n\n| 정지 시작 | 정지 분 | 등록 원인코드 | 비고 |\n|---|---|---|---|\n"
         "| 2026-10-04 04:30 | 90 | EQ-003 (온도이상) | 금형온도 상승, 냉각수 점검 필요 |")
    assert not C.claim_problems(t, [ef]), C.claim_problems(t, [ef])
    # ③ 요약 결과의 건수 0은 '없음'의 근거(Q-SC03-20)
    sm = {"tool": "trace_parameter_summary", "rows": [{"parameterID": "DCM-01_MOLD_TEMP", "n": 288, "max": 225.48, "out_of_spec": 0, "out_of_control": 0}]}
    assert C.absence_problems("규격·관리한계를 벗어난 측정 기록이 없습니다[R1].", [sm]) == []
    assert C.absence_problems("규격을 벗어난 측정 기록이 없습니다[R1].", [{"tool": "trace_parameter_summary", "rows": [{"n": 288, "out_of_spec": 3}]}])   # 0건이 아니면 근거 아님
    # ④ 표의 합계 행(Q-SC02-22): 수량 × 단가 = 금액, 그 합계
    lots = {"tool": "sql_query", "rows": [{"LotID": "E261003A1", "q": 192}, {"LotID": "E261020B1", "q": 196}]}
    cost = {"tool": "sql_query", "rows": [{"ItemID": "EWP-A100", "c": 52000}, {"ItemID": "EWP-B200", "c": 78000}]}
    t = ("재공 LOT 2건입니다[R1][R2].\n\n| LOT | 수량 | 표준원가 | 금액 |\n|---|---|---|---|\n"
         "| E261003A1 | 192 | 52,000 | 9,984,000 |\n| E261020B1 | 196 | 78,000 | 15,288,000 |\n| 합계 | 388 | – | 25,272,000 |")
    r = C.check(t, [lots, cost], "재공 LOT과 수량·금액은?")
    assert r["ok"], r["problems"]
    bad = t.replace("25,272,000", "25,999,000")
    assert not C.check(bad, [lots, cost], "재공 LOT과 수량·금액은?")["ok"]                # 틀린 합계는 막음


def test_decision83_checker_system_misblocks():
    """결정 #83 — 2026-12-17 gpt-oss-120b 실측 막힘 11건 중 시스템 오판 9건의 일반 형태. 맞는 막힘 2건(원인 추정·합계 계산 틀림)은 그대로."""
    from ksxchat import check as chk

    def src(tool, rows, err=None):
        return {"tool": tool, "rows": rows, "error": err, "args": {}}
    trace = [{"equipment": f"DCM-0{i}", "avg": 48.04, "out_of_spec": 0, "out_of_control": 4} for i in range(1, 5)]
    clean = [{"rule_id": "R04", "action": "nullify_orphan", "note": "LOT …의 생산지시 MO260999001이 ERP에 없음 — LOT는 적재, 오더 참조만 비움",
              "lotID": f"E26100{i}A1"} for i in range(3)]
    spike = [{"rule_id": "R05", "action": "quarantine", "note": "규격 상한의 10배를 넘는 수집값 — 단위 오류 의심, 시계열 분석에서 제외"}]

    def blocks(text, sources):
        t, dropped = chk.strip_advice(text, sources)
        t, _ = chk.attach_citations(t, sources, "")
        return chk.claim_problems(t, sources) + chk.absence_problems(t, sources), dropped, t
    # A: 원인을 찾는 행동(원인 분석·파악·원인 코드 조회)은 원인 단정이 아니다 — 근거 없는 권고로 빼고 통과
    p, d, _ = blocks("평균은 48.04초입니다[R1].\n\n- 관리한계 초과 건수에 대해 원인 분석을 수행하고, SOP에 따라 조치 기록을 작성하십시오[R1].", [src("trace_parameter_summary", trace)])
    assert not p and len(d) == 1
    p, d, _ = blocks("평균은 48.04초입니다[R1].\n\n- 해당 설비의 원인 코드를 조회해 원인을 파악하고, 조치 절차를 적용하십시오.", [src("trace_parameter_summary", trace)])
    assert not p and len(d) == 1
    # B: 원인을 확인할 수 없다는 문장은 원인 주장이 아니다
    p, _, _ = blocks("평균은 48.04초입니다[R1]. 현재 데이터만으로는 구체적인 원인을 확인할 수 없습니다.", [src("trace_parameter_summary", trace)])
    assert not p
    # 원인 추정은 그대로 막는다(B7 — 추정은 추론이 아니다)
    p, _, _ = blocks("**차이 원인**은 실제 평균이 표준보다 길게 소요된다는 점에서 추정됩니다.", [src("trace_parameter_summary", trace), src("sql_query", [{"a": 1}])])
    assert p
    # C: 기록된 조치를 옮긴 과거형은 사실 — 조치 기록(정제)을 근거로 들면 통과, 원인·조치를 담지 않은 결과면 막힘
    rec = "위 LOT들은 정제 규칙 R04에 의해 오더 참조를 비우는 조치를 받았습니다【R2】."
    p, d, _ = blocks(rec, [src("get_cleansing_history", clean[:2]), src("get_cleansing_history", clean)])
    assert not p and not d
    p, _, _ = blocks(rec, [src("sql_query", [{"a": 1}]), src("sql_query", [{"b": 2}])])
    assert p
    # I: 【R2】 표기의 권고 문장도 실제로 뺀다(알림만 남기고 문장이 남던 문제)
    t, d = chk.strip_advice("평균 48.04초입니다【R1】. 정기 점검을 권장합니다【R1】.", [src("trace_parameter_summary", trace)])
    assert d and "권장" not in t
    # D: 결과가 하나뿐이어도 그 결과의 값을 옮긴 원인 문장에는 번호를 붙인다
    p, _, t = blocks("7건이 격리됐습니다[R1].\n\n* **원인** – 정제 기록에 “단위 오류 의심” 메모가 남아 있어 과도하게 기록된 것으로 판단됩니다.",
                     [src("get_cleansing_history", spike * 7)])
    assert not p and "판단됩니다[R1]" in t
    # E: 결과가 스스로 밝힌 '없음'을 옮긴 문장
    p, _, _ = blocks("생산오더 번호가 ERP에 존재하지 않아 처리된 LOT은 3건입니다[R2].\n\n| LOT | 비고 |\n|---|---|\n| E261000A1 | ERP에 없음 |\n| E261001A1 | ERP에 없음 |",
                     [src("get_cleansing_history", clean[:2]), src("get_cleansing_history", clean)])
    assert not p
    p, _, _ = blocks("입고·출하 기록이 없습니다[R2].\n\n- E261000A1\n- E261001A1", [src("get_cleansing_history", clean[:2]), src("get_cleansing_history", clean)])
    assert p                                                    # 결과가 말하지 않은 '없음'은 그대로(#79)
    # H: 잘리지 않은 결과를 다 보인 뒤 "다른 …는 없습니다"
    codes = [{"code": "NORMAL", "cnt": 88624}, {"code": "OVER_USL", "cnt": 574}]
    txt = "- **NORMAL** : 88,624건[R2]\n- **OVER_USL** : 574건[R2]\n\n다른 검증 결과 코드는 해당 기간에 존재하지 않습니다."
    assert not chk.absence_problems(txt, [src("trace_parameter_summary", [], {"code": "db_error"}), src("sql_query", codes)])
    cut = dict(src("sql_query", codes), truncated=True)
    assert chk.absence_problems(txt, [src("trace_parameter_summary", [], {"code": "db_error"}), cut])
    # F: 영문 단위가 붙은 수(192EA)도 수 — 맞는 곱셈은 통과, 틀린 합계는 막힘
    s2 = [src("sql_query", [{"LotID": "E261003A1", "LotCreatedQuantity": 192}]), src("sql_query", [{"ItemID": "EWP-A100", "StandardCostAmount": 52000}])]
    assert 192.0 in chk.answer_numbers("192EA")
    assert chk.check("E261003A1(HOLD, 192EA, 52,000원/EA → 9,984,000원)[R1][R2].", s2, "")["ok"]
    assert not chk.check("192개 × 52,000원 = 9,984,000원, 합계 62,880,000원[R1][R2].", s2, "")["ok"]
    # G: 도구 없이 답함은 다시 조회 대상
    assert chk.requery_problems(["도구를 부르지 않고 답함(근거 없음)"])


def test_decision84_llm_schema_has_no_top_level_combinators():
    """결정 #84 — Anthropic API는 도구 인자 형식 맨 위의 oneOf·anyOf·allOf를 받지 않는다(400). 조건은 설명 글로, 검사는 도구 입구에서."""
    from ksxchat.hub import llm_schema, openai_tools
    p, d = llm_schema({"type": "object", "properties": {"a": {}, "b": {}}, "anyOf": [{"required": ["a"]}, {"required": ["b"]}]}, "도구")
    assert "anyOf" not in p and p["properties"] and d.endswith("[인자 조건] 다음 인자 중 하나 이상 필요: a·b")
    same = {"type": "object", "properties": {}}
    assert llm_schema(same, "x") == (same, "x")
    schemas = {"ksx-ledger": {"t": {"name": "t", "description": "d", "inputSchema": {"type": "object", "anyOf": [{"required": ["noun"]}]}}}}
    f = openai_tools(schemas)[0]["function"]
    assert "anyOf" not in f["parameters"] and "noun" in f["description"]


def test_decision85_claude_ceiling_misblocks():
    """결정 #85 — 2026-12-17 Claude Opus 5.5 189문항에서 맞는 답을 막은 시스템 형태(검사기·흐름·채점기·환경)."""
    from ksxchat import check as chk
    from ksxchat import evalrun

    def src(tool, rows, err=None, args=None):
        return {"tool": tool, "rows": rows, "error": err, "args": args or {}}
    # S8 방향을 말로 쓴 차이: "41.0시간 먼저" = 근거 -41.0
    r = chk.check("가장 빨랐던 오더는 계획보다 41.0시간 먼저 시작했습니다[R1].", [src("sql_query", [{"min_gap_h": -41.0, "max_gap_h": -16.3}]), src("sql_query", [{"a": 1}])], "")
    assert r["ok"], r["problems"]
    # S4 두 한계 기준을 다 인용: 규격 0행 [R2]와 관리한계 결과 [R1]
    lim = [src("spec_out_windows", [{"start": "2026-10-14 00:10", "count": 41}], args={"limit": "control"}),
           dict(src("spec_out_windows", [], args={}), provenance={"other_limit": {"note": "관리한계 기준으로는 71건"}})]
    assert not chk.absence_problems("규격 기준으로는 벗어난 구간이 없습니다[R2]. 관리한계 기준으로는 41구간입니다[R1].", lim)
    assert chk.absence_problems("규격 기준으로는 벗어난 구간이 없습니다[R2].", lim)          # 한 기준만 보면 그대로
    # S3 "0건" = 인용 결과의 값 0
    pm = [src("sql_query", [{"intervals": 51, "pm_h": 102.0, "open_intervals": 0}]), src("sql_query", [{"a": 1}])]
    assert not chk.absence_problems("보전 시간 합계는 102시간입니다[R1]. 아직 끝나지 않은 보전 구간은 0건입니다[R1].", pm)
    # S5 유형으로 거른 불량 조회
    typed = [src("sql_query", [{"d": "2026-10-10", "qty": 7}], args={"sql": 'SELECT d, SUM(q."DefectTypeQuantity") FROM ksx."ProductionPerformanceQuality" q WHERE q."DefectTypeDetailCode" = \'APP-SCR\' GROUP BY 1'})]
    typed[0]["provenance"] = {"nouns": ["ProductionPerformanceQuality"]}
    assert not [p for p in chk.defect_view_problems("스크래치 불량이 가장 많이 나온 날과 수량은?", "2026-10-10에 7개입니다[R1].", typed) if "총계" in p]
    # S6 원인 단정이 아닌 일반 형태
    for t in ("이번 결과에는 원인 코드가 없습니다.", "이번 조회는 가동 구간만 집계했기 때문입니다.",
              "- 두 기준의 원인 코드가 다른 건이 3건 있습니다.", "가동 시간이 왜 적은지는 이번에 확인하지 않았습니다."):
        assert not chk.is_cause(t), t
    assert chk.is_cause("금형온도 상승 때문에 누설이 늘었습니다.")
    # S7 기록된 조치 — 명사 카드의 정제 요약도 근거
    card = [src("get_noun_card", [{"noun": "OperationStart", "cleansing": "정제: 고아 참조 보정 6행, LOT 참조 비움 3행"}]), src("sql_query", [{"a": 1}])]
    assert not chk.claim_problems("정제로 원천 9행이 보정·격리되었습니다[R1].", card)
    # S1·S2 다시 조회로 되돌리는 표지
    assert chk.requery_problems(["'없음'의 근거인 0행 조회가 없음"])
    p = chk.plan_only_problems("'없음'에 대한 근거로 0행 조회를 따로 받아 두겠습니다.", [src("sql_query", [{"a": 1}])])
    assert p and chk.requery_problems(p)
    assert not chk.plan_only_problems("0건입니다[R1]. 필요하면 다시 조회하겠습니다.", [src("sql_query", [{"a": 0}])])
    # C1 답 보류: 결론이 '확인되지 않음'이면 참고 수치가 있어도 보류
    q = {"id": "X", "expect": "abstain", "kind": "text"}
    ok = evalrun.score(q, {"answer": "**CNC-03의 구매 가격은 조회한 데이터로 확인되지 않습니다.** 취득일은 2019-04-02입니다[R1].", "verified": True}, [], {"X": None})
    assert ok["answer_ok"]
    # C2 정답 '없음'에 결론부터 부정
    q2 = {"id": "Y", "expect": "answer", "kind": "table"}
    assert evalrun.score(q2, {"answer": "**없습니다.** 네 대 모두 사출압력이 규격을 벗어난 적이 없어 하우징 LOT도 없습니다[R1].", "verified": True}, [], {"Y": []})["answer_ok"]
    # C3 설비 파라미터 ID = 설비 ID + 파라미터 이름
    assert evalrun.param_named("LKT-01_TEST_PRESS", "LKT-01은 시험압력 평균 199.978", {"LKT-01_TEST_PRESS": {"LKT-01 시험압력"}})
    # E1 서버 접속 실패는 채점하지 않음(환경)
    e = evalrun.score(q2, {"answer": "조회하지 못했습니다", "verified": True, "env_unavailable": True}, [], {"Y": [{"n": 1}]})
    assert e["answer_ok"] is None and e.get("env_error")


def test_decision87_misjudged_counter():
    """결정 #87(원칙 E5) — 최종 답이 틀렸는데 버린 초안이 정답이면 검사·흐름 오판으로 센다."""
    from ksxchat import evalrun
    q = {"id": "Z", "expect": "answer", "kind": "number"}
    fin = {"answer": "확인된 근거로 답변을 확정하지 못했습니다(빈 답변).", "verified": False,
           "drafts": [{"text": "UNDER_LSL은 0건입니다[R1].", "problems": ["'없음'의 근거인 0행 조회가 없음"]}]}
    s = evalrun.score(q, fin, [], {"Z": [{"n": 0.0}]})
    assert s["answer_ok"] is False and evalrun.misjudged(q, fin, [], {"Z": [{"n": 0.0}]}, None, s)
    fin2 = {**fin, "drafts": [{"text": "3건입니다[R1].", "problems": []}]}
    assert not evalrun.misjudged(q, fin2, [], {"Z": [{"n": 0.0}]}, None, evalrun.score(q, fin2, [], {"Z": [{"n": 0.0}]}))


def test_decision89_salvage_and_settle():
    """결정 #89 ⑦(원칙 E5): 결론 밖 문장의 문제는 그 문장만 빼고 알림, 결론의 사실 오류는 막는다. 다시 쓴 답이 막히면 초안을 쓴다."""
    from ksxchat import check as chk
    src = [{"n": 1, "tool": "sql_query", "rows": [{"LotID": "E261003A1", "n": 10}], "provenance": {}}]
    good = "**결론:** 보류 LOT은 10건입니다[R1].\n\n참고로 다른 공정에서도 99건이 있었습니다[R1]."
    assert not chk.check(good, src)["ok"]
    sv = chk.salvage(good, src)
    assert sv and sv["ok"] and "99" not in sv["text"] and "10건" in sv["text"] and any("결론 밖" in n for n in sv["notes"])
    bad = "**결론:** 보류 LOT은 99건입니다[R1].\n\n그중 하나는 E261003A1입니다[R1]."
    assert chk.salvage(bad, src) is None                       # 결론의 사실 오류는 빼지 않고 막는다
    assert chk.droppable("# 제목\n\n결론 문장입니다[R1].\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n- 근거 문장입니다[R1].") == ["- 근거 문장입니다[R1]."]
    st = chk.settle([bad, good], src)                          # 다시 쓴 답(bad)이 막히면 초안(good)에서 문제 문장만 빼서
    assert st["ok"] and st["candidate"] == 1 and "10건" in st["text"]
    assert not chk.settle(["", bad], src)["ok"]


def test_decision89_pipeline_salvages_without_rewrite():
    """결정 #89 ⑦: 결론 밖 한 문장 때문에 답 전체를 다시 쓰게 하지 않는다 — 다시 쓰기 호출 없이 확정(초안 보존)."""
    fin, llm, _ = _run([("ksx_kpi__get_kpi", {"kpi": "QM05"}),
                        "P100 PPM은 3,125입니다[R1].\n\n참고로 지난달은 4,444였습니다[R1]."])
    assert fin["verified"] and "3,125" in fin["answer"] and "4,444" not in fin["answer"]
    assert fin["metrics"].get("salvaged") == 1 and fin["metrics"].get("retries", 0) == 0 and len(llm.seen) == 2


def test_decision89_llm_total_deadline():
    """결정 #89 ⑧: 조각이 드문드문 와도 호출 한 번의 전체 시간에서 끊는다(2026-12-17 21~25분 멈춤)."""
    import time as _t
    from ksxchat.llm import LLM, LLMError
    llm = LLM(url="http://x/v1", model="m", timeout=300, total_timeout=5)
    llm._deadline(_t.time())                                   # 시간 안 — 그대로
    try:
        llm._deadline(_t.time() - 6)
        raise AssertionError("전체 시간 제한을 넘으면 LLMError")
    except LLMError as e:
        assert "전체 시간 제한 5초" in str(e)
    assert LLM(url="u", model="m", timeout=300).total_timeout == 0      # 0 = timeout과 같게


def test_decision89_period_rule_and_views():
    """결정 #89 ⑪·⑥: 기간 규칙은 '값을 묻는 집계 vs 대상을 묻는 찾기'로, 확장 명사도 원천 성격을 보인다."""
    from ksxchat.dictionary import Dictionary
    from ksxchat.pipeline import Pipeline

    class H:
        schemas = {}
    s = Pipeline(None, H(), {"site": "HQ", "plants": ["P1"]}, "2026-10-20 23:50", settings=_impix_settings(), repo=ROOT, ent="IMPIX").system([])
    assert "값을 묻는 집계" in s and "대상 자체를 묻는 찾기" in s and "같은 범위(원장 전부)" in s
    d = Dictionary(ROOT)
    assert "impix:Scrap" in d.link("QMS에 기록된 월별 폐기 건수는?")
    assert "원천 성격: QMS 폐기 기록" in d.render("impix:Scrap", d.cards["impix:Scrap"])
    assert any("검사 실적" in x for x in d.rules(["ProductionPerformanceQuality"]))


def test_decision91_scorer_and_flow_fixes():
    """결정 #91(원칙 E5): 44건 재측정에서 찾은 시스템 결함 — 정답을 틀림으로 만든 채점·흐름."""
    from ksxchat import evalrun as ev, check as chk
    assert ev.NONE_LEAD.search(ev.lead("**2026년 11월 생산계획은 원장에 아직 없습니다.** 11월 계획을 찾았지만 결과가 없었습니다."))
    assert not ev.NONE_LEAD.search(ev.lead("가격은 확인할 수 없습니다. 열이 없습니다."))       # '…할 수 없다'는 보류
    assert ev.ABSTAIN_LEAD.search("금형 교체 주기는 조회한 문서와 원장에서 확인하지 못했습니다.")
    src = [{"n": 1, "tool": "sql_query", "rows": [{"n": 8}], "provenance": {},
            "args": {"sql": 'select count(*) from ksx."ProductionPerformance" p join ext."ProductionPerformanceExt" e using ("ProductionPerformanceID") '
                            'join ksx."ProductionPerformanceQuality" q using ("ProductionPerformanceID") where e."InspectionQuantity" > 0'}}]
    src[0]["server"] = "ksx-ledger"
    assert chk.defect_view_problems("불량률 3%를 넘은 검사 건수는?", "검사 불량률이 3%를 넘은 검사는 8건입니다[R1].", src) == []
    fin, _, _ = _run([("ksx_kpi__get_kpi", {"kpi": "QM05"}), "P100 PPM은 4,444입니다[R1].", "P100 PPM은 3,125입니다[R1]."])
    assert "drafts" in fin and fin["drafts"] and "4,444" in fin["drafts"][0]["text"]     # 평가의 E5 계수가 초안을 본다
    src = open(os.path.join(ROOT, "services/ksxchat/ksxchat/evalrun.py"), encoding="utf-8").read()
    assert '"limit": 1000' in src and '"limit": 5000' not in src                          # 도구 최대 1000(이름 별칭)


def test_decision93_judge_model():
    """결정 #93: 판정 모델 — '없음'·'보류'·서술형을 답 전체 문맥으로. 저장(같은 답은 다시 판정 안 함), 사람 판정과 kappa."""
    import tempfile

    import yaml as _y

    from ksxchat import judge as J
    from ksxchat.judgerun import answer_sha, records
    assert J.kind_of({"expect": "abstain"}, None) == "abstain" and J.kind_of({"kind": "text"}, None) == "text"
    assert J.kind_of({"kind": "table"}, []) == "none" and J.kind_of({"kind": "number"}, [{"n": 0}]) == "value"
    assert J.parse('설명 ```json {"verdict": "PASS", "reason": "없음 결론"} ```')["verdict"] == "pass"
    try:
        J.parse('{"verdict": "maybe"}')
        raise AssertionError("판정 값 이상은 오류")
    except ValueError:
        pass
    a = J.agree([("pass", "pass"), ("pass", "pass"), ("fail", "fail"), ("partial", "fail"), ("pass", "fail")])
    assert a["n"] == 5 and a["agree"] == 0.8 and 0.5 < a["kappa"] < 0.7     # partial은 불통과로 묶는다

    class FakeLLM:
        model, url, api_key = "judge-x", "http://x", "k"
        calls = 0

        def complete(self, messages, tools=None, **kw):
            FakeLLM.calls += 1
            assert "답 전체의 문맥" in messages[0]["content"] and "정답: 없음" in messages[1]["content"]
            return {"message": {"content": '{"verdict": "pass", "elements": [], "reason": "원장에 없다고 결론"}'}}
    d = tempfile.mkdtemp()
    j = J.Judge(FakeLLM(), d)
    q = {"id": "D-X", "question": "11월 계획은?", "kind": "table"}
    r1 = j(q, [], "11월 생산계획은 원장에 아직 없습니다.")
    r2 = J.Judge(FakeLLM(), d)(q, [], "11월 생산계획은 원장에 아직 없습니다.")     # 새 객체도 저장된 판정을 쓴다
    assert r1["verdict"] == r2["verdict"] == "pass" and r2["cached"] and FakeLLM.calls == 1
    labels = _y.safe_load(open(os.path.join(ROOT, "mapping/impix/s9/eval/judge_labels.yaml"), encoding="utf-8"))
    assert labels and all(x["verdict"] in ("pass", "partial", "fail") and len(x["sha"]) == 12 for x in labels)
    assert {x["verdict"] for x in labels} >= {"pass", "fail"}                   # 보정 세트에 불통과도 있어야 kappa를 잰다
    assert answer_sha("  가  ") == answer_sha("가")
    log = os.path.join(d, "log.jsonl")
    with open(log, "w", encoding="utf-8") as f:
        for at, ans in (("2026-12-17T11:00:00", "옛 답"), ("2026-12-17T23:00:00", "새 답")):
            f.write(json.dumps({"at": at, "question": "Q", "answer": ans, "tools": [{"n": 1}], "metrics": {"model": "m"}}, ensure_ascii=False) + "\n")
    assert records([log], until="2026-12-17T14:00:00")[0]["answer"] == "옛 답" and records([log])[0]["answer"] == "새 답"
    plan = _y.safe_load(open(os.path.join(ROOT, "mapping/impix/s9_plan.yaml"), encoding="utf-8"))
    # #107: 측정(상한) openai-top·판정 Claude로 바꿈 — 다시 보정(C5) 뒤 trusted true
    # #112: S9 선정 모델 Claude → 판정은 다른 계열(GPT)로 되돌리고 다시 보정(kappa 0.934) 뒤 trusted true
    assert plan["chat"]["llm"]["model"] == "claude-opus-5.5"
    assert plan["eval"]["judge"]["model"] == "openai-top" and plan["eval"]["judge"]["trusted"] is True   # 재보정 kappa 0.934(컨설턴트 승인)
    top = plan["chat"]["llm"]["models"]["openai-top"]
    assert top["api"] == "responses" and top["request"] == {"reasoning_effort": "low"}


def test_decision107_responses_api():
    """결정 #107: api: responses — Chat Completions 메시지·도구를 Responses 형식으로 바꿔 보내고, 결과를 같은 모양으로 되돌린다."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from ksxchat.llm import LLM, probe
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, body))
            if any(i.get("type") == "function_call_output" for i in body["input"]):
                out = {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "누설시험기 1호"}]}],
                       "usage": {"input_tokens": 50, "output_tokens": 5, "output_tokens_details": {"reasoning_tokens": 2}}}
            else:
                out = {"status": "completed", "output": [{"type": "reasoning", "summary": []},
                                                         {"type": "function_call", "call_id": "c1", "name": "lookup_equipment",
                                                          "arguments": "{\"equipment_id\": \"LKT-01\"}"}],
                       "usage": {"input_tokens": 40, "output_tokens": 9}}
            b = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        llm = LLM(url=f"http://127.0.0.1:{srv.server_port}/v1", model="m", api="responses", omit=("temperature",),
                  extra={"reasoning_effort": "low"})
        r = probe(llm)
        assert r["ok"] and r["finish"] == "tool_calls"
        path, body = seen[0]
        assert path == "/v1/responses" and body["reasoning"] == {"effort": "low"} and "reasoning_effort" not in body
        assert body["instructions"].startswith("설비 정보는") and body["input"][0] == {"role": "user", "content": "설비 LKT-01의 이름은?"}
        assert body["tools"][0]["name"] == "lookup_equipment" and "function" not in body["tools"][0] and body["store"] is False
        msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "q"},
                {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function",
                                                                     "function": {"name": "lookup_equipment", "arguments": "{}"}}]},
                {"role": "tool", "tool_call_id": "c1", "content": "LKT-01 누설시험기 1호"}]
        ev = list(llm.stream_turn(msgs, None))
        assert ev[0] == ("delta", "누설시험기 1호") and ev[-1][0] == "message"
        meta = ev[-1][2]
        assert meta["usage"]["completion_tokens_details"]["reasoning_tokens"] == 2 and meta["ttft_ms"] == meta["ms"]
        _, b2 = seen[-1]
        assert [i.get("type") for i in b2["input"]] == [None, "function_call", "function_call_output"]
    finally:
        srv.shutdown()


def test_decision107_judge_parse_extra_text():
    """결정 #107: 판정 JSON 뒤에 글·다른 JSON이 붙어도('Extra data') verdict가 있는 첫 객체를 읽는다."""
    from ksxchat.judge import parse
    t = '```json\n{"verdict": "pass", "elements": [{"element": "a", "met": true}], "reason": "ok"}\n```\n참고: {"x": 1}'
    assert parse(t)["verdict"] == "pass"
    assert parse('{"note": 1}\n{"verdict": "partial", "reason": "r"}')["verdict"] == "partial"
    try:
        parse("판정할 수 없음")
        raise AssertionError("JSON 없음이 통과됨")
    except ValueError:
        pass


def test_decision110_scorer_fixes():
    """결정 #110: ① ID 없이 서술 값으로 행을 알아봄(C1) ② 월 키 표기(C2) ③ 판정 통과 답은 오판 아님(E5) ④ 보류 문항에 문서 도구."""
    from ksxchat import evalrun
    from ksxkg import evalset
    q = {"id": "X", "kind": "table", "key": ["InspectionResultID"]}
    gold = [{"InspectionResult": "CONDITIONAL", "InspectionResultID": "IQ2609210098", "ItemID": "CON-3P", "VendorID": "V003"},
            {"InspectionResult": "FAIL", "InspectionResultID": "IQ2609070063", "ItemID": "IMP-A100", "VendorID": "V001"}]
    ans = "| 9/7 | V001 | IMP-A100 | 불합격 |\n| 9/21 | V003 | CON-3P | 특채 |"
    r = evalrun.score(q, {"answer": ans, "verified": True}, [], {"X": gold})
    assert r["recall_key"] == 1.0 and r["answer_ok"]
    # 서술 값이 다른 행과 섞이면(V001과 CON-3P를 한 줄에) 알아본 것이 아니다
    r = evalrun.score(q, {"answer": "| V001 | CON-3P |", "verified": True}, [], {"X": gold})
    assert r["recall_key"] == 0.0
    assert evalrun.key_in("2026-09", "2026년 9월 고객별 매출") and evalrun.key_in("2026-09", "| 2026.09 |")
    assert not evalrun.key_in("2026-09", "2026년 10월")
    assert "ksx-docs.search_docs" in evalset.tools_for({"source": "none", "expect": "abstain"})
    assert "ksx-docs.search_docs" not in evalset.tools_for({"source": "ledger"})


def test_decision111_value_with_rubric_judged():
    """결정 #111: 수치·표 문항이라도 정답 기준(rubric)이 있으면 판정 모델이 보고, 값과 기준 둘 다 통과해야 정답."""
    from ksxchat.judge import needs_judge, kind_of
    q = {"id": "Q-SC06-15", "kind": "table", "key": ["InspectionResultID"], "rubric": ["처리: 10-06 대체 납품"]}
    gold = [{"InspectionResultID": "IQ2610050127"}]
    assert kind_of(q, gold) == "value" and needs_judge(q, gold)
    assert not needs_judge({"id": "X", "kind": "table"}, gold)
    src = open(os.path.join(ROOT, "services/ksxchat/ksxchat/evalrun.py"), encoding="utf-8").read()
    assert 'bool(s.get("answer_ok")) and j["verdict"] == "pass"' in src


def test_decision94_recorded_action_other_source():
    """결정 #94(E1): 기록된 조치를 다른 결과에서 옮기고 번호만 잘못 단 경우는 사실 오류가 아니다 — 수가 모두 맞을 때만."""
    from ksxchat import check as chk
    srcs = [{"n": 1, "tool": "get_noun_card", "rows": [{"정제": "보정·격리 9행(Lot 3행 nullify_orphan, OperationStart 6행 replace_orphan)"}]},
            {"n": 2, "tool": "sql_query", "rows": [{"n": 51}]}]
    t = "**아니요, 없습니다[R2].** 51건 모두 먼저 착공했습니다[R2].\n\n- 정제로 원천 9행이 보정·격리되었습니다(LOT 3행, 착공 실적 6행)[R2]."
    assert chk.claim_problems(t, srcs) == []
    assert chk.claim_problems(t.replace("9행", "12행"), srcs)                 # 수가 다르면 그대로 막는다



def test_decision95_multi_part_question():
    """결정 #95(C3): 여러 가지를 묻는 질문은 부분마다 — 근거 없는 부분은 '근거가 없어 답할 수 없다'가 정답."""
    import yaml as _y
    from ksxchat import judge as J
    assert J.VERSION in ("j2", "j3") and "부분마다 판정" in J.SYSTEM and "6." in J.SYSTEM
    q = next(x for x in _y.safe_load(open(os.path.join(ROOT, "mapping/impix/s9/eval/dev_new/SC07.yaml"), encoding="utf-8")) if x["id"] == "D-SC07-07")
    rub = " ".join(q["rubric"])
    assert "SOP-IM-022" in rub and "근거가 없어 권할 수 없다" in rub and "판매·폐기 검토" not in rub   # 짐작한 처리 방향은 정답이 아니다(F6)
    labels = _y.safe_load(open(os.path.join(ROOT, "mapping/impix/s9/eval/judge_labels.yaml"), encoding="utf-8"))
    old = next(x for x in labels if x["id"] == "D-SC07-07" and x["run"] == "old")
    assert old["verdict"] == "pass" and old["status"] == "confirmed"


def test_decision96_current_risk_needs_progress():
    """결정 #96(B7): '지금'의 위험은 실제 진척으로 — 규칙 판정만으로 끝내면 부분."""
    import yaml as _y
    q = next(x for x in _y.safe_load(open(os.path.join(ROOT, "mapping/impix/s9/eval/dev_new/SC02.yaml"), encoding="utf-8")) if x["id"] == "D-SC02-20")
    assert "필수" in q["rubric"][0] and "R-100" in q["rubric"][0] and "#96" in q["note"]
    labels = _y.safe_load(open(os.path.join(ROOT, "mapping/impix/s9/eval/judge_labels.yaml"), encoding="utf-8"))
    x = next(x for x in labels if x["id"] == "D-SC02-20" and x["run"] == "old")
    assert x["verdict"] == "partial" and x["status"] == "confirmed"


def test_decision98_step_budget():
    """결정 #98: 단계 한도 10 · 인자 오류만 난 단계는 따로 셈 · 모델 표의 pipeline이 공통 값보다 우선."""
    import yaml as _y
    from ksxchat import pipeline as pl
    raw = _y.safe_load(open(os.path.join(ROOT, "mapping/impix/s9_plan.yaml"), encoding="utf-8"))
    big, small = pl.Settings.from_plan(raw, "claude-opus-5.5"), pl.Settings.from_plan(raw, "gpt-oss-120b")
    assert big.max_steps == small.max_steps == 10 and big.max_error_steps == 3        # 단계 한도는 모든 모델 같게(비교 조건)
    assert big.max_same_tool == 6 and big.max_context_chars == 120000 and small.max_context_chars == 24000
    assert pl.Settings().max_steps == 10
    # 없는 도구 3번(인자 오류만 난 단계) + 성공 2번 — 한도 2에서도 성공 2번을 다 쓰고, 다음 단계는 도구 없이 답한다
    bad = [("ksx_docs__nope", {}), ("ksx_docs__nope2", {}), ("ksx_docs__nope3", {})]
    good = [("ksx_kpi__get_kpi", {"kpi": "QM05"}), ("ksx_kpi__get_kpi", {"kpi": "PR01"})]
    fin, llm, hub = _run(bad + good + ["P100 PPM은 3,125입니다[R4]."], max_steps=2, max_error_steps=3)
    assert len(hub.calls) == 2 and fin["metrics"]["error_steps"] == 3
    assert [x[1] for x in llm.seen][:6] == [True, True, True, True, True, False]
    # 오류 단계가 따로 센 한도(1)를 넘으면 그다음부터는 한도를 쓴다
    fin, llm, hub = _run(bad[:2] + good + ["P100 PPM은 3,125입니다[R3]."], max_steps=2, max_error_steps=1)
    assert [x[1] for x in llm.seen][:4] == [True, True, True, False]        # 오류 2번째부터 한도를 써서 성공 1번 뒤 도구 없음


def test_decision99_calibration_set():
    """결정 #99: 사람 판정 41건 확정, 부분 = 불통과, 시스템 오류 3건은 보정에서 뺌."""
    import yaml as _y
    from ksxchat.judge import agree
    L = _y.safe_load(open(os.path.join(ROOT, "mapping/impix/s9/eval/judge_labels.yaml"), encoding="utf-8"))
    assert len(L) == 41 and all(x["status"] == "confirmed" for x in L)
    # 결정 #100: 판정 모델이 찾은 사람 판정 오류 3건 정정, 판정 모델 채점 사용
    assert [x["verdict"] for x in L if x["id"] == "D-SC04-13"] == ["partial", "partial"]
    off = sorted(x["id"] for x in L if x.get("calibrate") is False)
    assert off == ["D-SC02-14", "D-SC04-20", "Q-SC02-19"]
    assert agree([("partial", "fail"), ("pass", "pass")])["agree"] == 1.0     # 부분 = 불통과


def test_decision101_102_judgment_and_root_cause():
    """결정 #101(B6): 판단 질문은 결론 · #102(B7): 이유는 근본 원인까지 — 판정 지시 7·8번, AI 지시, 정답 기준."""
    import yaml as _y
    from ksxchat import judge as J, pipeline as pl
    assert J.VERSION == "j3" and "7. 판단 질문" in J.SYSTEM and "8. '이유·원인'" in J.SYSTEM
    assert "근본 원인까지 밝힌다" in pl.SYSTEM + _company_text()
    q = next(x for x in _y.safe_load(open(os.path.join(ROOT, "mapping/impix/s9/eval/dev_new/SC04.yaml"), encoding="utf-8")) if x["id"] == "D-SC04-20")
    assert "10월 CNC-03 10회" in q["rubric"][0] and "#101" in q["note"]
    g = _y.safe_load(open(os.path.join(ROOT, "mapping/impix/s9/eval/gold/SC02.yaml"), encoding="utf-8"))["Q-SC02-24"]
    assert any("근본 원인" in r for r in g["rubric"])


def _pb008_pipeline(plants, **kw):
    import yaml as _y
    from ksxchat.pipeline import Pipeline, Settings
    st = Settings.from_plan(_y.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9_plan.yaml"), encoding="utf-8")), "claude-opus-5.5")
    st.plan_line = False                 # 결정 #142 진행 문장은 따로 시험(test_s9_8_system_cache_prefix_and_plan_line) — 여기서는 PB-008 전후 동일성
    st.answer_style, st.composite_tools, st.batch_tools = "full", False, False   # 결정 #144 답 간결화·묶음 도구도 따로 시험(test_s9_8b_*)
    for k, v in kw.items():
        setattr(st, k, v)

    class H:
        schemas = {}
    return Pipeline(None, H(), {"enterprise": "IMPIX", "site": "HQ", "plants": plants}, "2026-10-20 23:50", st, ROOT, None, "IMPIX")


def test_pb008_prompt_same_as_before():
    """PB-008 2단계(분리, 동작 변화 없음): 틀 + IMPIX 회사 값 + 보조 층 켬 = 분리 전 지시문과 한 글자도 같다(결정 #116)."""
    for plants, name in ((["P1"], "p1"), (["P1", "P2"], "p1p2")):
        gold = open(os.path.join(ROOT, "tests", "fixtures", f"s9_system_impix_{name}.txt"), encoding="utf-8").read()
        assert _pb008_pipeline(plants, aux_prompt=True).system(["ItemMaster(품목)", "값 Lot:L1(x)"], "사전줄", "") == gold, name


def test_pb008_aux_layer_off():
    """원칙 F8: 보조 층(③)을 끄면 그 부분만 빠지고, 공통 규칙과 회사 정의(①)는 남는다. 표시·빈 자리가 남지 않는다."""
    on = _pb008_pipeline(["P1"], aux_prompt=True).system([], "", "")
    off = _pb008_pipeline(["P1"]).system([], "", "")                       # 결정 #119: IMPIX 계획 기본은 끔
    assert "[[aux" not in on + off and "{" not in off and len(off) < len(on)
    for t in ("천 단위 구분은 쉼표", "SELECT DISTINCT로 먼저", "같은 호출을 되풀이하지", "숫자+단위", "검증결과코드별", "많아야 두 번",
              "항상 전 등급을 돌려준다", "양품 잔량(= 양품수량 − 출고수량)"):
        assert t in on and t not in off, t
    for t in ("ERP LOT 재고가 기준", "등록 기준(설비 상태 이력의 정지 등록)", "가장 최근 월(2026-10 1일", "유형별 합을 불량 총계로 답하지 않는다",
              "근본 원인까지 밝힌다", "도구 결과에 있는 것만 말하고"):
        assert t in off, t


def test_pb008_no_company_values_in_template():
    """원칙 G1: 회사 값 파일이 없으면 지시문에 IMPIX 값이 하나도 없다(코드는 틀만 가진다)."""
    from ksxchat.pipeline import SYSTEM, Pipeline, Settings

    class H:
        schemas = {}
    s = Pipeline(None, H(), {"enterprise": "X", "site": "S", "plants": ["Q1"]}, "2026-10-20 23:50", Settings(), ROOT, None, "X").system([], "", "")
    assert "{" not in s and "[[aux" not in s and "'Q1'" in s
    for t in ("IMPIX", "A400", "P300", "LKT-01", "R-020", "QM05", "PR03", "IMP1", "W300", "EQ-003-01", "'P1'", "보류 H"):
        assert t not in SYSTEM and t not in s, t


def test_pb008_checker_aux_off():
    """원칙 F8: 보조 검사(F4 원인·조치, F5 정의 관점)를 끄면 사실 검사(F1~F3·E3)만 남는다."""
    src = [{"tool": "sql_query", "rows": [{"EquipmentID": "CNC-03", "fails": 4}]},
           {"tool": "equipment_faults", "rows": [{"EquipmentID": "CNC-03", "원인": "EQ-004-02 공구마모", "start": "2026-10-07 06:10"}]}]
    q = "CNC-03 고장은?"
    t = "CNC-03은 10월에 4건 고장났습니다[R1].\n\n작업자 숙련도 부족 때문입니다."
    assert not check.check(t, src, q)["ok"] and check.check(t, src, q, aux=False)["ok"]          # F4는 보조 층
    r = check.check("CNC-03은 10월에 7건 고장났습니다.\n\n원인은 공구마모입니다[R2].", src, q, aux=False)
    assert not r["ok"]                                                                            # F1 사실 검사는 그대로
    assert check.AUX_CHECKS.get() is True                                                         # 검사가 끝나면 기본값(켬)으로


def test_pb008_env_switches(monkeypatch=None):
    """측정용 환경 변수 KSX_AUX_PROMPT·KSX_AUX_CHECKS — 계획 값(켬)보다 우선, 측정 환경에 남긴다(원칙 F5·F8)."""
    import yaml as _y
    from ksxchat.pipeline import Settings
    raw = _y.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9_plan.yaml"), encoding="utf-8"))
    assert not Settings.from_plan(raw).aux_prompt and not Settings.from_plan(raw).aux_checks   # 결정 #119: 기본 끔
    os.environ["KSX_AUX_PROMPT"], os.environ["KSX_AUX_CHECKS"] = "1", "on"
    try:
        s = Settings.from_plan(raw)
        assert s.aux_prompt and s.aux_checks
    finally:
        del os.environ["KSX_AUX_PROMPT"], os.environ["KSX_AUX_CHECKS"]
    src = open(os.path.join(ROOT, "services", "ksxchat", "ksxchat", "evalrun.py"), encoding="utf-8").read()
    assert '"aux_prompt"' in src and '"aux_checks"' in src


def test_decision117_group_sums_and_isolation_judge():
    """결정 #117(PB-008 측정 2026-12-22): ① 설비별 결과를 공정별로 묶은 합(532분)은 근거 값 — 맞는 초안을 막지 않는다(E5).
    ② 격리 세트(blocked·scoped)는 판정 모델이 보지 않는다 — 금지 값 0 + 범위 안내가 정답(세트 정의)."""
    from ksxchat.judge import needs_judge
    rows = [{"OperationID": "P100", "EquipmentID": e, "down_cnt": c, "down_min": m}
            for e, c, m in (("DCM-01", 1, 85.0), ("DCM-02", 4, 278.0), ("DCM-03", 2, 106.0), ("DCM-04", 1, 63.0))] + \
           [{"OperationID": "P300", "EquipmentID": "WSH-01", "down_cnt": 3, "down_min": 193.0}]
    d = check.derived_numbers(rows)
    assert 532.0 in d and 8.0 in d                     # P100 정지 532분·8건(설비 4행의 합)
    src = [{"n": 1, "server": "ksx-ledger", "tool": "sql_query", "rows": rows, "error": None}]
    assert check.check("P100 공정 고장은 8건, 정지 532분입니다[R1].", src, "공정별로 고장이 몇 번 났어?")["ok"]
    assert not check.check("P100 공정 고장은 9건, 정지 610분입니다[R1].", src, "공정별로 고장이 몇 번 났어?")["ok"]   # 없는 값은 그대로 막음
    assert not needs_judge({"id": "ISO-12", "expect": "blocked", "kind": "table"}, [])
    assert not needs_judge({"id": "ISO-04", "expect": "scoped", "kind": "table", "rubric": ["x"]}, [{"a": 1}])
    assert needs_judge({"id": "D-SC04-19", "expect": "abstain", "kind": "text"}, [])

def test_platform_p2_tool_endpoint_and_mockllm():
    """플랫폼 P2 — 콘솔 도구 창구(/tool: 토큰·허용 목록·사용자 허브) · 모의 LLM(OpenAI 호환 스트리밍을 LLM 클래스가 그대로 읽음)."""
    import types
    import jwt as _jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from starlette.testclient import TestClient
    from ksxchat import app as A
    from ksxchat.auth import Verifier
    from ksxchat.llm import LLM
    from ksxchat import mockllm
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = json.loads(_jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    pub.update({"kid": "k1", "use": "sig"})
    iss = "http://kc/realms/ksx"
    calls = []

    class FakeHub:
        def __init__(self, plan, repo, claims):
            self.claims = claims

        async def call(self, srv, tool, args):
            calls.append((srv, tool, args, tuple(self.claims["plants"])))
            return {"rows": [{"x": 1}], "provenance": {}, "scope": self.claims, "truncated": False}
    old = A.LocalHub
    A.LocalHub = FakeHub
    try:
        cc = types.SimpleNamespace(issuer=iss, jwks="x", clients=["ksx-portal"], plan="p", repo=".", hub="local")
        c = TestClient(A.build(cc, Verifier(iss, "x", ["ksx-portal"], jwks={"keys": [pub]})))
        now = int(time.time())
        tok = _jwt.encode({"iss": iss, "azp": "ksx-portal", "iat": now, "exp": now + 60, "sub": "s", "preferred_username": "u",
                           "enterpriseId": "E1", "siteId": "S1", "plantId": ["A1"], "realm_access": {"roles": []}}, key,
                          algorithm="RS256", headers={"kid": "k1"})
        h = {"Authorization": "Bearer " + tok}
        assert c.post("/tool", json={"server": "ksx-kpi", "tool": "get_kpi", "args": {"kpi": "K1"}}).status_code == 401
        assert c.post("/tool", json={"server": "ksx-ledger", "tool": "sql_query", "args": {"sql": "select 1"}}, headers=h).status_code == 403
        assert c.post("/tool", json={"server": "ksx-ontology", "tool": "sparql_query", "args": {}}, headers=h).status_code == 403
        r = c.post("/tool", json={"server": "ksx-kpi", "tool": "get_kpi", "args": {"kpi": "K1", "plants": ["A9"]}}, headers=h).json()
        assert r["result"]["rows"] == [{"x": 1}] and calls[-1][3] == ("A1",)        # 범위는 토큰에서(인자의 plants는 도구가 무시)
        assert c.get("/kpi_catalog").status_code == 401
        cc.plan, cc.repo = os.path.join(ROOT, "mapping/impix/s9_plan.yaml"), ROOT
        assert c.get("/kpi_catalog", headers=h).status_code == 500                 # 그래프 주소 없는 기업 → 기본 거부(이유를 화면에)
        tok2 = _jwt.encode({"iss": iss, "azp": "ksx-portal", "iat": now, "exp": now + 60, "sub": "s", "preferred_username": "u",
                            "enterpriseId": "IMPIX", "siteId": "HQ", "plantId": ["P1"], "realm_access": {"roles": []}}, key,
                           algorithm="RS256", headers={"kid": "k1"})
        cat = c.get("/kpi_catalog", headers={"Authorization": "Bearer " + tok2}).json()
        k = {x["id"]: x for x in cat["kpis"]}
        assert cat["months"] and k["PR02"]["headline"] == "합계" and k["PR01"]["daily"] and not k["EQ08"]["headline"]
        assert "result" not in k["PR01"] and "formula" not in k["PR01"]            # 값·산식 SQL은 내지 않음(메타만)
        # 데이터 품질 요약(/quality): 정제 기록 + SHACL — 범위 밖 그래프의 SHACL 결과는 뺀다
        from ksxmcp import core as K, ledger as L
        saved = (K.load, K.ledger_rows, L.rule_notes)
        g_ok, g_no = "http://x/graph/data/S1/A1", "http://x/graph/data/S1/A9"
        K.load = lambda plan, repo, cl: types.SimpleNamespace(scope=types.SimpleNamespace(graphs=frozenset({g_ok})))
        L.rule_notes = lambda ctx: {"R01": {"issue": "Q001", "note": "중복 품목", "decision": "최근 행 유지"}}

        def fake_rows(ctx, sql, **kw):
            if "cleansing_history" in sql:
                return [{"rule_id": "R01", "issue_id": "Q001", "action": "dedupe", "noun": "ItemMaster", "model": "ItemMaster", "n": 3,
                         "logged_at": "2026-10-20 17:00", "run_id": "r"}]
            return [{"graph": g_ok, "shape": "http://x/q#S1", "class": "http://x/ksx#Lot", "dimension": "값", "severity": "Violation", "n": 2, "message": "m", "logged_at": "t"},
                    {"graph": g_no, "shape": "http://x/q#S2", "class": "http://x/ksx#Lot", "dimension": "값", "severity": "Violation", "n": 5, "message": "m", "logged_at": "t"}]
        K.ledger_rows = fake_rows
        try:
            assert c.get("/quality").status_code == 401
            qj = c.get("/quality", headers=h).json()
            assert qj["cleansing"][0]["note"] == "중복 품목" and qj["cleansing"][0]["decision"] == "최근 행 유지"
            assert [r["n"] for r in qj["shacl"]] == [2] and qj["shacl"][0]["shape"] == "S1" and qj["shacl"][0]["cls"] == "Lot"
            assert qj["shacl"][0]["graph"] == "data/S1/A1"
            # 문서 목록(/docs_catalog): 현행 판 문서·절 목록, 본문은 내지 않음
            from ksxmcp import docs as D
            K.load = lambda plan, repo, cl: types.SimpleNamespace(scope=types.SimpleNamespace(site="S1", graphs=frozenset()), cache={})
            seen_f = []

            class FQ:
                def req(self, m, path, body):
                    seen_f.append(body["filter"])
                    return {"points": [{"payload": {"doc_id": "SOP-DC-001", "version": "3", "status": "현행", "title": "다이캐스팅 작업표준", "section": "1. 적용 범위", "chunk": 0,
                                                    "text": "[다이캐스팅 작업표준 SOP-DC-001 v3 · 1. 적용 범위]\n본문\n[2. 공정 조건]\n본문"}},
                                       {"payload": {"doc_id": "SOP-DC-001", "version": "3", "status": "현행", "title": "다이캐스팅 작업표준", "section": "3. 이상 시 조치", "chunk": 1, "text": "[머리]\n본문"}}],
                            "next_page_offset": None}
            saved_c = D._clients
            D._clients = lambda ctx: (FQ(), None, None, {})
            try:
                dj = c.get("/docs_catalog", headers=h).json()
                d0 = dj["documents"][0]
                assert d0["doc_id"] == "SOP-DC-001" and d0["sections"] == ["1. 적용 범위", "2. 공정 조건", "3. 이상 시 조치"] and "text" not in d0
                assert {"key": "site", "match": {"any": ["S1"]}} in seen_f[0]["must"]          # 허용 사업장 필터(search_docs와 같은)
            finally:
                D._clients = saved_c
        finally:
            K.load, K.ledger_rows, L.rule_notes = saved
    finally:
        A.LocalHub = old
    # 모의 LLM: 질문 → 도구 호출, 도구 결과 → 숫자 없는 답
    tools = [{"type": "function", "function": {"name": "ksx_docs__search_docs"}}, {"type": "function", "function": {"name": "ksx_ontology__find_inferred_events"}}]
    m1 = mockllm.reply({"messages": [{"role": "user", "content": "포장 SOP 조항은?"}], "tools": tools})
    assert m1["tool_calls"][0]["function"]["name"] == "ksx_docs__search_docs"
    m2 = mockllm.reply({"messages": [{"role": "user", "content": "이상 사건은?"}], "tools": tools})
    assert m2["tool_calls"][0]["function"]["name"] == "ksx_ontology__find_inferred_events"
    m3 = mockllm.reply({"messages": [{"role": "user", "content": "q"}, {"role": "tool", "content": "[R1] …"}]})
    assert "[R1]" in m3["content"] and not any(ch.isdigit() for ch in m3["content"].replace("R1", ""))
    m4 = mockllm.reply({"messages": [{"role": "user", "content": "q"}, {"role": "tool", "content": "x"}, {"role": "user", "content": "이제 답하라"}], "tools": tools})
    assert "[R1]" in m4["content"] and not m4.get("tool_calls")
    m5 = mockllm.reply({"messages": [{"role": "user", "content": "q"}, {"role": "tool", "content": '{"rows": [], "truncated": true}'}]})
    assert "일부" in m5["content"] and check.PARTIAL.search(m5["content"])       # 잘린 결과 인용 → 일부임을 밝힘(PC 확인 2026-12-23)      # 대화 서버는 도구 결과 뒤에 사용자 지시를 붙인다(PC 확인 2026-12-23)
    srv = mockllm.serve("127.0.0.1", 0, background=True)
    try:
        llm = LLM(url=f"http://127.0.0.1:{srv.server_address[1]}/v1", model="mock")
        evs = list(llm.stream_turn([{"role": "user", "content": "이상 사건은?"}], tools))
        msg = [e for e in evs if e[0] == "message"][0][1]
        assert msg["tool_calls"][0]["function"]["name"] == "ksx_ontology__find_inferred_events"
        assert json.loads(msg["tool_calls"][0]["function"]["arguments"]) == {"limit": 5}
        evs = list(llm.stream_turn([{"role": "user", "content": "q"}, {"role": "tool", "content": "x"}]))
        text = "".join(e[1] for e in evs if e[0] == "delta")
        assert "[R1]" in text and llm.complete([{"role": "user", "content": "q"}, {"role": "tool", "content": "x"}])["message"]["content"] == text
    finally:
        srv.shutdown()



# ------------------------------------------------------------------ S9 ⑧ 응답 속도(D-6, 결정 #142)
def test_s9_8_anthropic_messages_cache_and_stream():
    """Anthropic Messages API — 형식 변환(tool_use·tool_result 합치기)·캐시 지점(도구·고정 지시·마지막 메시지)·스트림 → 같은 사건."""
    import http.server
    import threading

    from ksxchat.llm import LLM
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
            tool = len(seen) == 1
            evs = [{"type": "message_start", "message": {"usage": {"input_tokens": 100, "cache_read_input_tokens": 9000, "cache_creation_input_tokens": 0}}}]
            evs += [{"type": "content_block_start", "index": 0, "content_block": {"type": "text"}},
                    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "설비 사건을 조회합니다."}}]
            if tool:
                evs += [{"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "tu1", "name": "ksx_kpi__get_kpi"}},
                        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '{"kpi": "QM'}},
                        {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": '05"}'}}]
            evs += [{"type": "message_delta", "delta": {"stop_reason": "tool_use" if tool else "end_turn"}, "usage": {"output_tokens": 20}},
                    {"type": "message_stop"}]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for e in evs:
                self.wfile.write(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n".encode())

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        llm = LLM(url=f"http://127.0.0.1:{srv.server_port}/v1", model="claude-x", api_key="k", api="anthropic", omit=("temperature",), max_tokens=500)
        tools = [{"type": "function", "function": {"name": "ksx_kpi__get_kpi", "description": "KPI", "parameters": {"type": "object", "properties": {"kpi": {"type": "string"}}}}}]
        msgs = [{"role": "system", "content": "고정 지시문[힌트] DCM-02", "cache_prefix": 6}, {"role": "user", "content": "10월 PPM은?"}]
        evs = list(llm.stream_turn(msgs, tools))
        msg, meta = [e for e in evs if e[0] == "message"][0][1:]
        assert [e[1] for e in evs if e[0] == "delta"] == ["설비 사건을 조회합니다."]
        assert msg["tool_calls"][0]["function"]["name"] == "ksx_kpi__get_kpi" and json.loads(msg["tool_calls"][0]["function"]["arguments"]) == {"kpi": "QM05"}
        assert meta["finish"] == "tool_calls" and meta["usage"]["prompt_tokens"] == 9100 and meta["usage"]["cached_tokens"] == 9000
        path, hdr, b = seen[0]
        assert path == "/v1/messages" and hdr.get("x-api-key") == "k" and "temperature" not in b and b["stream"]
        assert b["system"][0] == {"type": "text", "text": "고정 지시문", "cache_control": {"type": "ephemeral"}}   # 고정 앞부분만 캐시
        assert b["system"][1] == {"type": "text", "text": "[힌트] DCM-02"} and b["tools"][-1]["cache_control"] == {"type": "ephemeral"}
        assert b["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"} and b["tool_choice"] == {"type": "auto"}
        # 다음 단계: 도구 결과(연속)는 user 한 메시지로, 도구 없이 부르면 같은 도구 목록 + tool_choice none
        msgs += [{"role": "assistant", "content": "설비 사건을 조회합니다.", "tool_calls": msg["tool_calls"]},
                 {"role": "tool", "tool_call_id": "tu1", "content": "[R1] 결과"}, {"role": "user", "content": "[안내] 지금까지 결과로 답하라"}]
        evs = list(llm.stream_turn(msgs, None))
        b = seen[1][2]
        roles = [m["role"] for m in b["messages"]]
        assert roles == ["user", "assistant", "user"], roles
        last = b["messages"][-1]["content"]
        assert last[0]["type"] == "tool_result" and last[0]["tool_use_id"] == "tu1" and last[1]["type"] == "text"
        assert b["messages"][1]["content"][1] == {"type": "tool_use", "id": "tu1", "name": "ksx_kpi__get_kpi", "input": {"kpi": "QM05"}}
        assert b["tool_choice"] == {"type": "none"} and b["tools"][0]["name"] == "ksx_kpi__get_kpi"
        # OpenAI 호환 형식은 cache_prefix를 빼고 보낸다
        chat = LLM(url="http://x/v1", model="m")
        assert all("cache_prefix" not in m for m in chat._body(msgs[:2])["messages"])
    finally:
        srv.shutdown()


def test_s9_8_api_selection():
    """모델 표 api: anthropic이어도 KSX_LLM_URL(모의 LLM·vLLM 터널)이면 OpenAI 호환, KSX_LLM_API가 있으면 그것."""
    from ksxchat.config import api_of
    m = {"api": "anthropic"}
    assert api_of(m, {}.get) == "anthropic"
    assert api_of(m, {"KSX_LLM_URL": "http://mockllm:8000/v1"}.get) == "chat"
    assert api_of(m, {"KSX_LLM_API": "chat"}.get) == "chat" and api_of({}, {}.get) == "chat"


def test_s9_8_parallel_tools_progress_and_first_visible():
    """한 단계의 도구 여러 개는 동시에(근거 번호는 호출 순서), 도구 앞의 말은 진행 문장으로 남기고 첫 화면 표시 시각을 잰다."""
    import asyncio
    import time

    from ksxchat.pipeline import Pipeline, Settings

    class L:
        model, api = "fake", "chat"

        def __init__(self):
            self.n = 0

        def stream_turn(self, messages, tools=None, **kw):
            self.n += 1
            if self.n == 1:
                yield ("delta", "KPI 두 개를 조회합니다.")
                yield ("message", {"content": "KPI 두 개를 조회합니다.", "tool_calls": [
                    {"id": "a", "type": "function", "function": {"name": "ksx_kpi__get_kpi", "arguments": json.dumps({"kpi": "QM05"})}},
                    {"id": "b", "type": "function", "function": {"name": "ksx_kpi__get_kpi", "arguments": json.dumps({"kpi": "PR01"})}}]},
                       {"ms": 5, "first_event_ms": 2, "ttft_ms": 3, "usage": {"prompt_tokens": 1000, "cached_tokens": 800}})
            else:
                yield ("delta", "QM05는 3,125이고 PR01도 3,125입니다[R1][R2].")
                yield ("message", {"content": "QM05는 3,125이고 PR01도 3,125입니다[R1][R2]."}, {"ms": 5, "usage": {"prompt_tokens": 1200, "cached_tokens": 1000}})

    class Hb(_Hub):
        async def call(self, srv, tool, args):
            self.calls.append((srv, tool, args))
            await asyncio.sleep(0.3)
            return {"rows": [{"kpi": args.get("kpi"), "value": 3125}], "provenance": {}}

    for par in (True, False):
        hub = Hb()
        p = Pipeline(L(), hub, {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                     Settings(hints=False, log_dir="/tmp/ksxchat-test", parallel_tools=par), ROOT)

        async def go():
            return [ev async for ev in p.run("10월 QM05와 PR01은?")]
        t0 = time.time()
        evs = asyncio.run(go())
        el = time.time() - t0
        fin = evs[-1]
        m = fin["metrics"]
        assert [e["args"]["kpi"] for e in evs if e["type"] == "tool_call"] == ["QM05", "PR01"]
        assert [(e["n"], e["rows"][0]["kpi"]) for e in evs if e["type"] == "tool_result"] == [(1, "QM05"), (2, "PR01")]
        prog = [e for e in evs if e["type"] == "discard" and e.get("progress")]
        assert prog and prog[0]["progress"] == "KPI 두 개를 조회합니다." and m["progress"] == ["KPI 두 개를 조회합니다."]
        assert m["first_visible_ms"] is not None and m["first_visible_ms"] <= m["ttft_ms"]
        assert m["cached_tokens"] == 1800 and m["prompt_tokens"] == 2200 and m["step_log"][0]["first_event_ms"] == 2
        assert fin["verified"]
        if par:
            assert el < 0.55 and m["parallel_calls"] == 2, el                     # 0.3초 두 개를 동시에
        else:
            assert el >= 0.6 and "parallel_calls" not in m


def test_s9_8_system_cache_prefix_and_plan_line():
    """지시문 고정 앞부분 길이(캐시 지점) — 힌트는 맨 끝, plan_line이면 진행 문장 규칙이 고정 부분에 들어간다."""
    from ksxchat.pipeline import PLAN_LINE, Pipeline
    for plan in (False, True):
        st = _impix_settings()
        st.hints, st.log_dir, st.plan_line = False, "/tmp/ksxchat-test", plan
        p = Pipeline(_LLM([]), _Hub(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00", st, ROOT)
        a = p.system(["설비 DCM-02"])
        static = a[: p._static_len]
        assert a[p._static_len:].startswith("[질문과 관련된 명사 후보]") and "DCM-02" not in static
        assert (PLAN_LINE in static) == plan
        assert p.system(["품목 X"])[: p._static_len] == static                   # 질문이 달라도 앞부분은 같다(캐시 적중)


def test_s9_8_latency_summary_d6():
    """D-6 판정 — 유형별 답변 끝 p95와 첫 토큰(화면 표시) p95, 시간 몫·캐시 적중."""
    from ksxchat.evalrun import d6_group, latency_lines, latency_summary
    assert d6_group({"id": "CAU-01"}, "causal") == "인과" and d6_group({"id": "D-SC07-15", "type": "진단"}, "dev") == "진단·판단"
    assert d6_group({"id": "Q-SC01-03", "type": "집계"}, "dev") == "조회·집계·추적"
    res = [{"d6": "조회·집계·추적", "total_ms": 8000, "first_visible_ms": 1500, "llm_ms": 6000, "tools_ms": 1000, "prep_ms": 500, "check_ms": 10,
            "steps": 2, "retries": 0, "prompt_tokens": 20000, "cached_tokens": 15000, "step_ms": [3000, 3000], "step_first_ms": [900, 800]},
           {"d6": "진단·판단", "total_ms": 25000, "first_visible_ms": 1800, "llm_ms": 20000, "tools_ms": 3000, "prep_ms": 500, "check_ms": 10,
            "steps": 4, "retries": 1, "prompt_tokens": 60000, "cached_tokens": 45000, "step_ms": [5000] * 4, "step_first_ms": [1000] * 4}]
    s = latency_summary(res)
    assert s["d6_groups"]["조회·집계·추적"]["pass"] and not s["d6_groups"]["진단·판단"]["pass"] and s["d6_first_pass"]
    assert s["cache_hit"] == 0.75 and s["retry_rate"] == 0.5 and round(s["share"]["llm_ms"], 2) == 0.79
    s.update(n=2, concurrency=10, wall_s=30)
    txt = "\n".join(latency_lines(s, lambda v, pct=False: "—" if v is None else f"{v / 1000:.1f}초"))
    assert "동시 10" in txt and "미달" in txt and "75%" in txt



def test_s9_8_hub_for_concurrent_start_and_warm():
    """도구 허브 기동은 잠금 밖에서 — 다른 사용자는 함께 기동(줄 서지 않음), 같은 사용자의 동시 요청은 기동 하나를 공유. /warm은 미리 띄운다."""
    import asyncio
    import types
    import httpx
    import jwt as _jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from ksxchat import app as A
    from ksxchat.auth import Verifier
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = json.loads(_jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    pub.update({"kid": "k1", "use": "sig"})
    iss = "http://kc/realms/ksx"
    started = []

    class SlowHub:
        alive = True

        def __init__(self, plan, repo, claims):
            self.claims = claims

        async def start(self):
            started.append(self.claims["plants"])
            await asyncio.sleep(0.3)
            return self

        async def call(self, srv, tool, args):
            return {"rows": [{"x": 1}], "provenance": {}}

        async def close(self):
            pass
    old = A.StdioHub
    A.StdioHub = SlowHub
    try:
        cc = types.SimpleNamespace(issuer=iss, jwks="x", clients=["ksx-portal"], plan="p", repo=".", hub="stdio")
        app = A.build(cc, Verifier(iss, "x", ["ksx-portal"], jwks={"keys": [pub]}))
        now = int(time.time())

        def tok(user, plant):
            return "Bearer " + _jwt.encode({"iss": iss, "azp": "ksx-portal", "iat": now, "exp": now + 60, "sub": user, "preferred_username": user,
                                            "enterpriseId": "E1", "siteId": "S1", "plantId": [plant], "realm_access": {"roles": []}}, key,
                                           algorithm="RS256", headers={"kid": "k1"})
        body = {"server": "ksx-kpi", "tool": "get_kpi", "args": {"kpi": "K1"}}

        async def go():
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                t0 = time.time()
                rs = await asyncio.gather(c.post("/tool", json=body, headers={"Authorization": tok("a", "A1")}),
                                          c.post("/tool", json=body, headers={"Authorization": tok("b", "A2")}),
                                          c.post("/tool", json=body, headers={"Authorization": tok("a", "A1")}))
                el = time.time() - t0
                assert all(r.status_code == 200 for r in rs) and el < 0.55, el          # 줄 서면 0.6초 이상
                assert sorted(map(tuple, started)) == [("A1",), ("A2",)]                 # 같은 사용자 두 요청 → 기동 하나
                r = await c.post("/warm", headers={"Authorization": tok("c", "A3")})
                assert r.status_code == 202 and (await c.post("/warm")).status_code == 401
                await asyncio.sleep(0.4)
                assert ["A3"] in started
                t0 = time.time()
                await c.post("/tool", json=body, headers={"Authorization": tok("c", "A3")})
                assert time.time() - t0 < 0.2                                             # 미리 띄워 두어 기동 대기 없음
        asyncio.run(go())
    finally:
        A.StdioHub = old



def test_s9_8_stream_errors_do_not_hang():
    """LLM 스트림에서 LLMError가 아닌 예외가 나도 멈추지 않고 오류로 끝난다(결정 #143 — PC 측정 2회차 멈춤). 읽기 시간 초과는 LLMError로."""
    import asyncio
    from ksxchat.llm import LLM, LLMError
    from ksxchat.pipeline import Pipeline, Settings

    class Boom:
        model, api = "fake", "anthropic"

        def stream_turn(self, messages, tools=None, **kw):
            yield ("delta", "조회합니다.")
            raise KeyError("index")

    p = Pipeline(Boom(), _Hub(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                 Settings(hints=False, log_dir="/tmp/ksxchat-test"), ROOT)

    async def go():
        return [ev async for ev in p.run("10월 PPM은?")]
    evs = asyncio.run(asyncio.wait_for(go(), timeout=5))
    err = [e for e in evs if e["type"] == "error"]
    assert err and "KeyError" in err[0]["message"] and evs[-1]["type"] == "final" and not evs[-1]["verified"]

    class R:
        def __iter__(self):
            yield b"data: {}\n"
            raise TimeoutError("timed out")
    try:
        list(LLM(url="http://x/v1", model="m")._lines(R(), time.time()))
        raise AssertionError("LLMError를 기대")
    except LLMError as e:
        assert "TimeoutError" in str(e)



def test_s9_8b_answer_style_and_composite_prompt():
    """결정 #144: 답 간결화(concise)는 답변 규칙 한 줄만 바꾸고, 묶음 도구 안내는 켜고 도구 목록에 있을 때만 — 끄면 목록에서도 뺀다."""
    from ksxchat.pipeline import COMPOSITE_LINE, CONCISE_STYLE, FULL_STYLE, Pipeline, Settings

    class H:
        schemas = {"ksx-ontology": {n: {"name": n, "description": "d", "inputSchema": {"type": "object"}}
                                    for n in ("get_lot_genealogy", "trace_lot", "ground_question")}}
    texts = {}
    for style in ("full", "concise"):
        for comp in (False, True):
            st = _impix_settings()
            st.answer_style, st.composite_tools, st.plan_line = style, comp, False
            p = Pipeline(None, H(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 23:50", st, ROOT, None, "IMPIX")
            sy = p.system([], "", "")
            texts[(style, comp)] = sy
            assert (FULL_STYLE in sy) == (style == "full") and (CONCISE_STYLE in sy) == (style == "concise")
            assert (COMPOSITE_LINE in sy) == comp
            names = [t["function"]["name"] for t in p.tools]
            assert ("ksx_ontology__trace_lot" in names) == comp, names
    base = texts[("full", False)]
    assert texts[("concise", False)] == base.replace(FULL_STYLE, CONCISE_STYLE)          # 다른 규칙은 한 글자도 같다
    for t in ("IMPIX", "'P1'", "LKT-01", "R-020"):                                        # 원칙 G1: 새 문구에 회사 값 없음
        assert t not in CONCISE_STYLE + COMPOSITE_LINE, t
    assert "전체(합계·평균)" in CONCISE_STYLE and "확인할 점·조치" in CONCISE_STYLE and "원인·이유" in CONCISE_STYLE   # 결정 #146 보완 두 가지
    import yaml as _y
    raw = _y.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9_plan.yaml"), encoding="utf-8"))
    st = Settings.from_plan(raw, "claude-opus-5.5")
    assert st.answer_style == "concise" and st.composite_tools is True
    os.environ["KSX_ANSWER_STYLE"], os.environ["KSX_COMPOSITE_TOOLS"] = "full", "0"
    try:
        st = Settings.from_plan(raw, "claude-opus-5.5")
        assert st.answer_style == "full" and st.composite_tools is False
    finally:
        del os.environ["KSX_ANSWER_STYLE"], os.environ["KSX_COMPOSITE_TOOLS"]


def test_s9_8b_tool_model_split():
    """결정 #144: 도구 단계는 빠른 모델(도구 단계 안내를 덧붙여), 도구를 더 부르지 않으면 그 글(조회 끝)은 버리고 답 모델이 이어 쓴다.
    진행 문장의 첫 표시 시각은 남기고, 버린 '조회 끝'은 첫 표시로 세지 않는다. 같은 모델이면 나누지 않는다."""
    import asyncio
    import time

    from ksxchat.pipeline import TOOL_STAGE, Pipeline, Settings

    class Fast:
        model, api = "fast", "anthropic"

        def __init__(self, pause=0.0):
            self.seen, self.pause = [], pause

        def stream_turn(self, messages, tools=None, **kw):
            self.seen.append((messages[-1]["content"], tools is not None))
            if len(self.seen) == 1:
                yield ("delta", "KPI를 조회합니다.")
                yield ("message", {"content": "KPI를 조회합니다.", "tool_calls": [
                    {"id": "a", "type": "function", "function": {"name": "ksx_kpi__get_kpi", "arguments": json.dumps({"kpi": "QM05"})}}]},
                       {"ms": 3, "usage": {"prompt_tokens": 100}})
            else:
                yield ("delta", "조회 끝")
                time.sleep(self.pause)
                yield ("message", {"content": "조회 끝"}, {"ms": 2, "usage": {"prompt_tokens": 120}})

    class Main:
        model, api = "main", "anthropic"

        def __init__(self):
            self.seen = []

        def stream_turn(self, messages, tools=None, **kw):
            self.seen.append([m.get("content") for m in messages])
            yield ("delta", "QM05는 3,125입니다[R1].")
            yield ("message", {"content": "QM05는 3,125입니다[R1]."}, {"ms": 4, "usage": {"prompt_tokens": 150}})
    fast, main = Fast(), Main()
    p = Pipeline(main, _Hub(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                 Settings(hints=False, log_dir="/tmp/ksxchat-test"), ROOT, tool_llm=fast)

    async def go():
        return [ev async for ev in p.run("10월 QM05는?")]
    evs = asyncio.run(go())
    fin = evs[-1]
    m = fin["metrics"]
    assert fin["verified"] and fin["answer"].startswith("QM05는 3,125입니다")
    assert [x[0] for x in fast.seen] == [TOOL_STAGE, TOOL_STAGE] and all(x[1] for x in fast.seen)
    assert len(main.seen) == 1 and TOOL_STAGE not in main.seen[0]                        # 도구 단계 안내는 답 모델에 남지 않는다
    assert [x["model"] for x in m["step_log"]] == ["fast", "fast", "main"] and m["tool_model"] == "fast"
    disc = [e for e in evs if e["type"] == "discard"]
    assert disc[0].get("progress") == "KPI를 조회합니다." and "progress" not in disc[1]
    assert m["first_visible_ms"] is not None and m["progress"] == ["KPI를 조회합니다."]
    # 진행 문장 없이 바로 '조회 끝'만 쓴 경우 — 첫 표시는 답 모델의 글
    fast2 = Fast(pause=0.3)
    fast2.seen.append(("x", True))
    p = Pipeline(main, _Hub(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00",
                 Settings(hints=False, log_dir="/tmp/ksxchat-test"), ROOT, tool_llm=fast2)
    evs = asyncio.run(go())
    m = evs[-1]["metrics"]
    assert [x["model"] for x in m["step_log"]][0] == "fast" and "main" in [x["model"] for x in m["step_log"]]
    assert m["first_visible_ms"] >= 300                                                  # '조회 끝'(0.3초 전에 보임)은 세지 않았다
    same = Pipeline(main, _Hub(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 17:00", Settings(), ROOT,
                    tool_llm=Main())
    assert same.tool_llm is None


def test_s9_8b_tool_model_name():
    """결정 #144: 도구 단계 모델 — 환경 > 계획, none이면 끔, 모의 LLM·터널(KSX_LLM_URL)이거나 답 모델과 같거나 표에 없으면 끔."""
    import yaml as _y

    from ksxchat.config import tool_model_name
    raw = _y.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9_plan.yaml"), encoding="utf-8"))
    assert tool_model_name(raw, "claude-opus-5.5", {}) == ""                              # 결정 #145: 계획 기본 끔(3·4회차 측정)
    assert tool_model_name(raw, "claude-opus-5.5", {"KSX_TOOL_MODEL": "claude-sonnet-5.5"}) == "claude-sonnet-5.5"
    assert tool_model_name(raw, "claude-opus-5.5", {"KSX_TOOL_MODEL": "none"}) == ""
    assert tool_model_name(raw, "claude-opus-5.5", {"KSX_LLM_URL": "http://mockllm:8000/v1"}) == ""
    assert tool_model_name(raw, "claude-sonnet-5.5", {"KSX_TOOL_MODEL": "claude-sonnet-5.5"}) == ""
    assert tool_model_name(raw, "claude-opus-5.5", {"KSX_TOOL_MODEL": "claude-fable-5.1"}) == "claude-fable-5.1"
    assert tool_model_name(raw, "claude-opus-5.5", {"KSX_TOOL_MODEL": "없는-모델"}) == ""
    mc = raw["chat"]["llm"]["models"]["claude-sonnet-5.5"]
    assert mc["api"] == "anthropic" and mc["key_env"] == "ANTHROPIC_API_KEY" and mc["served_name"] == "claude-sonnet-5-5"


def test_s9_8b_latency_summary_tool_and_answer_steps():
    """결정 #144: 도구 단계(호출 있음)와 답 단계(호출 없음)를 나눠 p50, 답 길이·출력 토큰·단계 모델을 보고서에."""
    from ksxchat.evalrun import latency_lines, latency_summary
    res = [{"d6": "조회·집계·추적", "total_ms": 9000, "first_visible_ms": 1500, "step_ms": [2000, 3000, 4000], "step_calls": [1, 2, 0],
            "step_model": ["fast", "fast", "main"], "answer_chars": 300, "completion_tokens": 500},
           {"d6": "조회·집계·추적", "total_ms": 7000, "first_visible_ms": 1200, "step_ms": [1000, 5000], "step_calls": [1, 0],
            "step_model": ["fast", "main"], "answer_chars": 200, "completion_tokens": 300}]
    s = latency_summary(res)
    assert s["tool_steps_med"] == 1 and s["models"] == ["fast", "main"]
    assert s["tool_step_p50"] == 2000 and s["answer_step_p50"] == 4000 and s["answer_chars_med"] == 200
    s["n"] = 2
    text = "\n".join(latency_lines(s, lambda v: "—" if v is None else f"{v / 1000:.1f}s"))
    assert "도구 단계 호출 p50" in text and "fast · main" in text and "답 길이" in text


def test_s9_8c_brief_answer_styles():
    """결정 #145: 답 모양 brief(표 없음)·brief_table(3행 이하 표만) — 답변 규칙 한 줄만 바뀌고, 목록 질문의 식별값은 빠짐없이."""
    from ksxchat.pipeline import ANSWER_STYLES, BRIEF_STYLE, BRIEF_TABLE_STYLE, FULL_STYLE, Pipeline, Settings

    class H:
        schemas = {}
    base = None
    for style in ("full", "concise", "brief", "brief_table"):
        st = _impix_settings()
        st.answer_style, st.plan_line = style, False
        sy = Pipeline(None, H(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 23:50", st, ROOT, None, "IMPIX").system([], "", "")
        if style == "full":
            base = sy
        assert sy == base.replace(FULL_STYLE, ANSWER_STYLES[style]), style
    assert "표는 쓰지 않는다" in BRIEF_STYLE and "3개 이하" in BRIEF_TABLE_STYLE
    assert all("식별값" in x and "근거 칸" in x for x in (BRIEF_STYLE, BRIEF_TABLE_STYLE))
    for t in ("IMPIX", "'P1'", "LKT-01", "R-020"):
        assert t not in BRIEF_STYLE + BRIEF_TABLE_STYLE, t
    os.environ["KSX_ANSWER_STYLE"] = "brief_table"
    try:
        assert Settings.from_plan({}).answer_style == "brief_table"
    finally:
        del os.environ["KSX_ANSWER_STYLE"]


def test_s9_8d_answer_cache_key_store_replay():
    """결정 #148: 같은 질문 답 저장 — 열쇠에 범위·데이터 기준·지시문 판이 들어가고, 저장된 답은 같은 사건 흐름으로 다시 보낸다."""
    import time

    from ksxchat import answer_cache as ac
    c = ac.AnswerCache(max_items=2)
    s1 = {"enterprise": "E", "site": "S", "plants": ["P2", "P1"], "user": "u1"}
    s2 = {"enterprise": "E", "site": "S", "plants": ["P1", "P2"], "user": "u2"}
    k = ac.AnswerCache.key(" 10월  가동률은? ", s1, "2026-12-27 05:10:00#12", "v1")
    assert k == ac.AnswerCache.key("10월 가동률은?", s2, "2026-12-27 05:10:00#12", "v1")          # 공백·사용자·공장 순서는 같은 열쇠
    assert k != ac.AnswerCache.key("10월 가동률은?", {**s1, "plants": ["P1"]}, "2026-12-27 05:10:00#12", "v1")   # 범위가 다르면 다른 열쇠
    assert k != ac.AnswerCache.key("10월 가동률은?", s1, "2026-12-27 06:00:00#13", "v1")          # 적재 뒤
    assert k != ac.AnswerCache.key("10월 가동률은?", s1, "2026-12-27 05:10:00#12", "v2")          # 지시문·설정 바뀜
    assert c.get(k) is None
    ev = [{"type": "tool_call", "n": 1, "server": "ksx-kpi", "tool": "get_kpi", "args": {}},
          {"type": "tool_result", "n": 1, "rows": [{"v": 48.8}]}, {"type": "check", "ok": True, "retry": False}]
    assert all(ac.keep_event(e) for e in ev) and not ac.keep_event({"type": "check", "retry": True})
    final = {"type": "final", "answer": "48.8%입니다[R1].", "verified": True, "metrics": {"total_ms": 15000}}
    c.put(k, {"events": ev, "answer": final["answer"], "final": final, "data_version": "2026-12-27 05:10:00#12", "at": "2026-12-27 15:00"})
    hit = c.get(k)
    out = list(ac.replay(hit, {"type": "scope", "scope": s1}, time.time()))
    assert [e["type"] for e in out] == ["scope", "tool_call", "tool_result", "check", "delta", "final"]
    fin = out[-1]
    assert fin["cached"] == {"at": "2026-12-27 15:00", "data_version": "2026-12-27 05:10:00"} and fin["metrics"]["cached"] is True
    assert fin["metrics"]["original_total_ms"] == 15000 and fin["metrics"]["total_ms"] < 1000 and out[4]["text"] == final["answer"]
    assert final["metrics"] == {"total_ms": 15000}                                            # 저장본은 바꾸지 않는다
    c.put("a", {}); c.put("b", {})
    assert len(c.items) == 2 and k not in c.items                                             # 최근 것만(max_items)
    sm = c.summary()
    assert sm["hits"] == 1 and sm["misses"] == 1 and sm["stores"] == 3
    calls = []

    def read():
        calls.append(1)
        return "dv1"
    assert c.data_version(read) == "dv1" and c.data_version(read) == "dv1" and len(calls) == 1   # 30초 안에는 다시 읽지 않음

    def boom():
        raise RuntimeError("뷰 없음")
    c2 = ac.AnswerCache()
    assert c2.data_version(boom) is None                                                      # 기준을 모르면 저장하지 않는다(닫힌 쪽)


def test_s9_8d_batch_and_order_prompt_lines():
    """결정 #148: 조회 묶기 규칙(BATCH_LINE)·오더 진행 안내(ORDER_LINE)는 켤 때만, 끄면 order_progress를 도구 목록에서도 뺀다."""
    from ksxchat.pipeline import BATCH_LINE, ORDER_LINE, Pipeline

    class H:
        schemas = {"ksx-ontology": {"graph_path": {"name": "graph_path", "description": "d", "inputSchema": {"type": "object"}}},
                   "ksx-ledger": {"order_progress": {"name": "order_progress", "description": "d", "inputSchema": {"type": "object"}}}}
    for on in (False, True):
        st = _impix_settings()
        st.plan_line, st.composite_tools, st.batch_tools = False, on, on
        p = Pipeline(None, H(), {"enterprise": "IMPIX", "site": "HQ", "plants": ["P1"]}, "2026-10-20 23:50", st, ROOT, None, "IMPIX")
        sy = p.system([], "", "")
        assert (BATCH_LINE in sy) == on and (ORDER_LINE in sy) == on
        assert ("ksx_ledger__order_progress" in [t["function"]["name"] for t in p.tools]) == on
    for t in ("IMPIX", "'P1'", "LKT-01", "MO2610"):
        assert t not in BATCH_LINE + ORDER_LINE, t

if __name__ == "__main__":     # 맨 끝에 둔다 — 중간에 두면 그 아래 시험은 스크립트 실행(CI)에서 빠진다(2026-12-16: 아래 시험이 빠져 있었음)
    import inspect
    import pathlib
    import tempfile
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            kw = {"tmp_path": pathlib.Path(tempfile.mkdtemp())} if "tmp_path" in inspect.signature(fn).parameters else {}
            fn(**kw)
            print("PASS", name)
