"""ksxmcp(S9 ③ MCP 도구) 회귀 시험 — 저장소 없이 도는 부분: 범위(클레임 → 허용 그래프·세션), 생성 질의 사전 검사,
KPI 차원 규칙, 정제 기록 열 이름, 물질화 교체 기준. pytest 또는 python으로 실행.
저장소가 필요한 시험(도구 계약 35건·KPI 원장 대조·stdio 기동)은 CI s3-load 단계에서 돈다."""
import json
import os
import sys
from types import SimpleNamespace
import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "ksxkg"))
sys.path.insert(0, os.path.join(ROOT, "services", "ksxmcp"))

from ksxmcp import core, kpi, ledger, ontology  # noqa: E402
from ksxmcp.core import Scope, ToolError  # noqa: E402

BASE = {"IMPIX": "https://data.impix.co.kr/graph/"}
G = BASE["IMPIX"]


def _ctx(plants):
    scope = Scope.from_claims({"enterpriseId": "IMPIX", "siteId": "HQ", "plants": plants}, BASE)
    cfg = SimpleNamespace(repo=ROOT, ent="IMPIX", data_ns="https://data.impix.co.kr/")
    m = yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9_plan.yaml"), encoding="utf-8"))["mcp"]
    return core.Context(cfg, {"as_of": "2026-10-20 17:00", **{k: m[k] for k in ("company_values", "source_codes")}}, scope)


def _code(fn, *a, **k):
    try:
        fn(*a, **k)
    except ToolError as e:
        return e.code
    return None


def test_scope_same_as_opa_policy():
    """OPA ksx.authz와 같은 규칙: 어휘 그래프 + 기업 공통·사업장 공통·허용 공장 데이터·품질 그래프, 추론은 접두 한 단계."""
    s = _ctx(["P1"]).scope
    assert s.keys == ("IMPIX", "IMPIX/HQ/HQ", "IMPIX/HQ/P1")
    for g in ("tbox/ksx9101", "tbox/inference", "shapes", "codelist", "tbox/ext/IMPIX", "IMPIX", "IMPIX/HQ/HQ", "IMPIX/HQ/P1",
              "quality/IMPIX/HQ/P1", "inferred/IMPIX/HQ/P1/R-001", "inferred/IMPIX/R-002"):
        assert s.allow_graph(G + g), g
    for g in ("IMPIX/HQ/P2", "quality/IMPIX/HQ/P2", "inferred/IMPIX/HQ/P2/R-001", "inferred/IMPIX/HQ/P1/R-001/x",
              "inferred/IMPIX/HQ/", "bod/X", "OTHER/HQ/P1"):
        assert not s.allow_graph(G + g), g
    assert s.session == {"app.enterprise_id": "IMPIX", "app.site_id": "HQ", "app.plant_ids": "P1"}
    assert _ctx(["P2", "P1"]).scope.session["app.plant_ids"] == "P1,P2"
    a = Scope.from_claims({"enterpriseId": "IMPIX", "siteId": "HQ", "plantId": "P2", "roles": ["auditor"]}, BASE, auditor_role="auditor")
    assert a.plants == ("P2",) and a.allow_graph(G + "bod/BOD-1")
    for bad in ({"siteId": "HQ", "plants": ["P1"]}, {"enterpriseId": "IMPIX", "siteId": "HQ"}, {"enterpriseId": "ACME", "siteId": "HQ", "plants": ["P1"]}):
        assert _code(Scope.from_claims, bad, BASE) == "scope_denied", bad


def test_sql_guards_before_execution():
    """원장에 닿기 전에 거른다: 쓰기·여러 문장·세션 함수(RLS 우회)·원천 스키마."""
    ctx = _ctx(["P1"])
    assert _code(ledger.check_sql, ctx, 'update ksx."Lot" set "Note" = $$x$$ where false') == "write_denied"
    assert _code(ledger.check_sql, ctx, 'with x as (delete from ksx."Lot" returning 1) select * from x') == "write_denied"
    assert _code(ledger.check_sql, ctx, 'select 1; select 2') == "invalid_args"
    assert _code(ledger.check_sql, ctx, "select set_config('app.plant_ids', 'P1,P2', false)") == "scope_denied"
    assert _code(ledger.check_sql, ctx, "select pg_read_file('/etc/passwd')") == "scope_denied"
    assert _code(ledger.check_sql, ctx, 'select * from stg."mes__tb_lot"') == "scope_denied"
    assert _code(ledger.check_sql, ctx, 'select * from ksx."Lot" l join xfm."Lot" x using ("LotID")') == "scope_denied"
    assert _code(ledger.check_sql, ctx, 'select * from audit.quarantine') == "scope_denied"
    assert _code(ledger.check_sql, ctx, 'select * from ksx."Lot" for update') == "write_denied"
    assert ledger._strip("select 'update x' as a -- delete from y") .count("update") == 0


def test_sparql_guards():
    """갱신·SERVICE 거부, 허용 밖 그래프 지정 거부, 온톨로지에 없는 어휘는 유사 이름과 함께 거부, LIMIT 상한."""
    ctx = _ctx(["P1"])
    assert _code(ontology.check_sparql, ctx, "INSERT DATA { <urn:x> <urn:y> <urn:z> }", 200) == "write_denied"
    assert _code(ontology.check_sparql, ctx, "DELETE WHERE { ?s ?p ?o }", 200) == "write_denied"
    assert _code(ontology.check_sparql, ctx, "SELECT * WHERE { SERVICE <http://x/sparql> { ?s ?p ?o } }", 200) == "scope_denied"
    q = f"SELECT (COUNT(*) AS ?n) WHERE {{ GRAPH <{G}IMPIX/HQ/P2> {{ ?s a <https://ontology.impix.co.kr/ksx9101/1.0/Lot> }} }}"
    assert _code(ontology.check_sparql, ctx, q, 200) == "scope_denied"
    try:
        ontology.check_sparql(ctx, "PREFIX ksx: <https://ontology.impix.co.kr/ksx9101/1.0/> SELECT ?l WHERE { ?l a ksx:Lott }", 200)
        raise AssertionError("어휘 검사 없음")
    except ToolError as e:
        assert e.code == "invalid_args" and "Lot" in json.dumps(e.detail["suggest"])
    q, sel = ontology.check_sparql(ctx, f"SELECT ?l FROM NAMED <{G}IMPIX/HQ/P1> WHERE {{ ?l a <https://ontology.impix.co.kr/ksx9101/1.0/Lot> }}", 200)
    assert sel and q.rstrip().endswith("LIMIT 201") and "FROM NAMED" not in q          # 데이터셋은 도구가 정한다
    q, _ = ontology.check_sparql(ctx, "SELECT ?s WHERE { ?s ?p ?o } LIMIT 5000", 1000)
    assert q.rstrip().endswith("LIMIT 1001")
    q, sel = ontology.check_sparql(ctx, "ASK { ?s ?p ?o }", 200)
    assert not sel and "LIMIT" not in q


def test_kpi_rules():
    """카탈로그에 없는 KPI는 unknown_kpi, 산식의 첫 차원이 아닌 분석은 invalid_args(지원 차원을 알려 준다)."""
    ctx = _ctx(["P1", "P2"])
    ctx.mcp["kpi"] = "mapping/impix/s9/kpi_ledger.yaml"
    assert _code(kpi.kpi_def, ctx, "XX99") == "unknown_kpi"
    assert kpi.kpi_def(ctx, "QM05")["name"].startswith("공정 불량률")
    try:
        kpi.kpi_breakdown(ctx, "QM05", "equipment", "2026-10")
        raise AssertionError("차원 검사 없음")
    except ToolError as e:
        assert e.code == "invalid_args" and e.detail["supported"] == ["operation"]
    sp = kpi.spec(ctx)
    used = set()
    for k in sp["_catalog"]["kpis"]:
        for name in sp["_catalog"]["datasets"]:
            if name in k["result"]:
                used.add(name)
    for v in sp["_catalog"]["views"]:
        for name in sp["_catalog"]["datasets"]:
            if name in v:
                used.add(name)
    assert used <= set(sp["datasets"]), f"원장 데이터셋 없음: {sorted(used - set(sp['datasets']))}"
    assert set(sp["expected_diff"]) <= {k["id"] for k in sp["_catalog"]["kpis"]}
    cols, rows = kpi._code_rows(ctx, sp, {"grp_cd": "DEFECT_CD", "system": "MES"})
    m = {(g, c): n for g, c, n in rows}
    assert m[("DEFECT_CD", "D-LEAK")] == m[("DEFECT_STD", "FUNC-LEK")] == "누설" and ("DEFECT_STD", "미상") in m


def test_cleansing_columns_and_view():
    assert ledger._camel("LotID") == "lotID" and ledger._camel("OperationEndTime") == "operationEndTime"
    assert ledger._camel("EventDateTime") == "eventDateTime" and ledger._camel("BOMID") == "bomid"
    sys.path.insert(0, os.path.join(ROOT, "tools", "ksxload"))
    from ksxload.rls import cleansing_view_sql
    v = cleansing_view_sql({"ItemMaster"})
    assert "security_barrier" in v and "app.plant_ids" in v and "grant select on audit.cleansing_history to ksx_reader" in v
    assert "grant select on audit.quarantine" not in v                      # 원본 표는 조회 계정에 열지 않는다


def test_materialize_delete_limit():
    from ksxkg import materialize as M
    assert M.delete_limit(0) == 2000 and M.delete_limit(122_078) == 2441 and M.delete_limit(1_000_000) == 20000


def test_tool_schemas_match_contract():
    """스키마(S4 + S9) 25종 = 구현 = 도구 계약에 나오는 도구, 모든 도구 설명에 범위 주입 문구."""
    sch = {}
    for p in ("ontologies/catalog/tools/ksx-ontology.json", "ontologies/catalog/tools/ksx-ledger.json"):
        d = json.load(open(os.path.join(ROOT, p), encoding="utf-8"))
        sch.setdefault(d["server"], {}).update({t["name"]: t for t in d["tools"]})
    for s, ts in json.load(open(os.path.join(ROOT, "services/ksxmcp/schemas/s9_tools.json"), encoding="utf-8"))["servers"].items():
        sch.setdefault(s, {}).update({t["name"]: t for t in ts})
    assert sum(len(v) for v in sch.values()) == 25                                     # + equipment_faults·production_output·lot_quantity·defect_breakdown·lot_yield(2026-12-03~04) + find_inferred_events(#69) + ground_question(#75)
    import yaml
    used = {q["tool"] for q in yaml.safe_load(open(os.path.join(ROOT, "mapping/impix/s9/eval/tool_contract.yaml"), encoding="utf-8"))}
    assert used == {f"{s}.{n}" for s, ts in sch.items() for n in ts}, used ^ {f"{s}.{n}" for s, ts in sch.items() for n in ts}
    for s, ts in sch.items():
        for n, t in ts.items():
            assert "토큰 클레임에서 주입" in t["description"], n
            props = t["inputSchema"].get("properties", {})
            assert not {"enterpriseId", "siteId", "plantId", "plants"} & set(props), n



def test_kpi_column_names():
    # 행 키는 도구 계약 그대로, 화면 이름만 S1 KPI 정의서(dims·단위·분자/분모)에서
    k = {"name": "공정 불량률(공정 PPM)", "unit": "PPM", "dims": ["공정", "품목"], "num_label": "불량", "den_label": "처리수량"}
    assert kpi.columns(k) == {"period": "기간", "dim": "공정", "value": "공정 불량률(PPM)", "num": "불량", "den": "처리수량", "note": "비고"}
    assert kpi.columns({"name": "비가동 — MTBF(평균 고장 간격)", "unit": "시간", "dims": []})["value"] == "MTBF(시간)"
    assert kpi.columns({"name": "품질 비용", "unit": "원"})["dim"] == "구분"


def test_sql_identifier_case_fix():
    # 실측(gpt-oss-20b): ksx.Lot·LotID처럼 따옴표 없이 써서 소문자로 접혀 "relation does not exist"가 질문당 4~6번
    cat = {"ksx.Lot": ["LotID", "LotState", "PlantID"], "ksx.Equipment": ["EquipmentID", "UseIndicator"],
           "ext.EquipmentExt": ["EquipmentID", "Manufacturer"], "ksx.OperationEnd": ["LotID", "EventDateTime", "Date"]}
    f = ledger.fix_idents
    assert f("SELECT LotID FROM ksx.Lot WHERE LotState='W' AND PlantID IN ('P1')", cat) == \
        'SELECT "LotID" FROM ksx."Lot" WHERE "LotState"=\'W\' AND "PlantID" IN (\'P1\')'
    assert f("select e.equipmentid from Equipment e join ext.EquipmentExt x using (EquipmentID)", cat) == \
        'select e."EquipmentID" from "Equipment" e join ext."EquipmentExt" x using ("EquipmentID")'
    assert f('select "LotID", \'LotID\' from "Lot" -- LotID', cat) == 'select "LotID", \'LotID\' from "Lot" -- LotID'   # 따옴표·문자열·주석
    assert f("select max(EventDateTime)::date from ksx.OperationEnd where EventDateTime >= date '2026-10-01'", cat) == \
        'select max("EventDateTime")::date from ksx."OperationEnd" where "EventDateTime" >= date \'2026-10-01\''   # 예약어·형 변환
    ctx = _ctx(["P1"])
    ctx.cache["ledger_catalog"] = cat
    assert ledger.table_columns(ctx, 'select x from ksx."Lot" l join EquipmentExt e on true') == \
        {'ksx."Lot"': ["LotID", "LotState", "PlantID"], 'ext."EquipmentExt"': ["EquipmentID", "Manufacturer"]}



def test_sql_identifier_resolution_layer():
    """1-3 근본 조치(B안, 2026-12-03): 이름 표기를 모델이 정확히 알 필요가 없게 — 지금까지 실패하던 경우."""
    cat = {"ksx.Lot": ["LotID", "LotState", "PlantID", "ProducedQuantity"], "ksx.Equipment": ["EquipmentID", "UseIndicator"],
           "ksx.Alarm": ["AlarmID", "EquipmentID", "ErrorCode", "EventDateTime"], "ext.LotExt": ["LotID", "Total"]}
    r = ledger.resolve_idents
    # 따옴표는 붙였는데 대소문자가 틀림, 스키마 대문자
    assert r('select "LotId", "lotstate" from KSX."lot"', cat)[0] == 'select "LotID", "LotState" from ksx."Lot"'
    # 별칭(열·테이블·CTE·부분 질의)은 그대로 — 열 이름과 같아도
    q, fx = r("select l.lotstate as LotState, count(*) as total from ksx.Lot l group by 1 order by total", cat)
    assert q == 'select l."LotState" as LotState, count(*) as total from ksx."Lot" l group by 1 order by total' and len(fx) == 2
    assert r("with x as (select lotid from ksx.lot) select x.lotid from x", cat)[0] == \
        'with x as (select "LotID" from ksx."Lot") select x."LotID" from x'
    assert r("select s.n from (select count(*) n from ksx.alarm) s", cat)[0] == 'select s.n from (select count(*) n from ksx."Alarm") s'
    # 쓴 테이블의 열에서만 — 다른 테이블의 열(UseIndicator)은 고치지 않아 DB 오류의 열 목록 안내로 간다
    assert r("select useindicator from ksx.lot", cat)[0] == 'select useindicator from ksx."Lot"'
    # FROM a, b 목록·함수·문자열·주석·형 변환
    assert r("select a.errorcode, date_trunc('month', a.eventdatetime)::date from ksx.alarm a, ksx.equipment e "
             "where a.equipmentid = e.equipmentid and a.errorcode = 'LotID' -- lotid", cat)[0] == \
        ('select a."ErrorCode", date_trunc(\'month\', a."EventDateTime")::date from ksx."Alarm" a, ksx."Equipment" e '
         'where a."EquipmentID" = e."EquipmentID" and a."ErrorCode" = \'LotID\' -- lotid')
    # 이미 맞는 SQL은 그대로(고친 목록 없음)
    good = 'select "LotID" from ksx."Lot" where "PlantID" = \'P1\''
    assert r(good, cat) == (good, [])


def test_sparql_prefix_fix():
    # 실측: ':ItemMaster'(선언 없음)·impix: <http://example.com/...>(틀린 IRI) — 이 온톨로지 IRI로 바로잡는다
    q = ontology.fix_prefixes("SELECT ?i WHERE { ?i a :Lot }")
    assert q.startswith(f"PREFIX : <{ontology.KSX}>")
    ext = yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9", "company_values.yaml"), encoding="utf-8"))["ontology"]["ext_prefix"]
    q = ontology.fix_prefixes('PREFIX impix: <http://example.com/impix#>\nSELECT ?i WHERE { ?i a impix:X . FILTER(?x = "a:b") }', ext)
    assert "example.com" not in q and f"PREFIX impix: <{ext['impix']}>" in q and "PREFIX a:" not in q
    assert "PREFIX impix: <http://example.com/impix#>" in ontology.fix_prefixes("PREFIX impix: <http://example.com/impix#>\nSELECT * WHERE { ?s impix:x ?o }")   # 회사 값 없으면 모르는 접두어
    q = ontology.fix_prefixes("PREFIX d: <https://data.impix.co.kr/>\nSELECT * WHERE { ?s ksx:lotID ?o ; d:x ?y }")
    assert q.startswith("PREFIX d: <https://data.impix.co.kr/>")      # 모르는 접두어는 그대로, ksx는 도구가 붙인다


def test_filter_value_columns():
    # 0행일 때 조건 열의 실제 값을 붙이는 대상 — 문자 값 비교만
    sql = 'select * from ksx."Lot" l where l."LotState" = \'H\' and "PlantID" in (\'P1\') and "LotSize" = 200 and "ItemID" like \'HSG%\''
    assert [m.group(2) for m in ledger.COND.finditer(sql)] == ["LotState", "PlantID", "ItemID"]


def test_code_map_source_to_standard():
    # 질문의 현장 코드(보류 H, 알람 A101) ↔ 원장의 표준 코드(S2 코드 매핑) — 명사 카드 code_values의 '←' 부분
    cm = ontology.code_map(_ctx(["P1"]))
    assert cm["LotState"]["HOLD"] == ["MES LOT_STAT H"]                                        # 원천 코드는 시스템·그룹과 함께
    assert cm["EquipmentErrorCode"]["EQ-003"] == ["MES ERR_CD E03(온도이상)"]                      # 2026-12-02 컨설턴트: 금형온도 경보는 하위 코드로 분리
    assert cm["EquipmentErrorCode"]["EQ-003-01"] == ["MES ALM_CD A101(금형온도 상한 초과)"]
    assert cm["EquipmentState"]["DOWN"] == ["MES EQP_STAT 3(고장)"] and "MES EQP_GRP DCM(다이캐스팅기)" in cm["EquipmentLargeClass"]["CST"]
    lab = ontology.code_labels(_ctx(["P1"]))     # 코드 이름 — S2 공통코드 확정본(회사 이름)이 단일 근거(D-13 ④ 2026-12-05), 없는 그룹만 SKOS
    assert lab["EquipmentState"]["DOWN"] == "고장" and lab["LotState"]["HOLD"] == "보류" and lab["EquipmentLargeClass"]["CST"] == "주조기"
    assert lab["ProductIncomingOriginType"]["MANUAL"] == "수기 입력(예외)" and "PRS" not in lab["EquipmentLargeClass"]   # 회사 적용 코드만


def test_alarm_error_code_resolution():
    """알람 코드: 원천 코드(A101) → 원장 표준 코드(EQ-003-01), 상위 코드(EQ-003) → 하위 포함, 없는 코드 → not_found(행 0 대신).
    2026-12-03 PC: 모델이 errorCode=A101로 불러 0행 → '한 번도 발생 안 함' 오답."""
    from ksxmcp import core, timeseries as T
    keep = T._rows
    T._rows = lambda ctx, sql: [{"ErrorCode": c, "msg": ""} for c in ("EQ-001-01", "EQ-003-01", "EQ-004-01", "EQ-004-02", "EQ-008")]
    try:
        ctx = _ctx(["P1"])
        assert T._error_codes(ctx, "A101") == (["EQ-003-01"], "원천 코드 A101(MES ALM_CD) → 원장 표준 코드 EQ-003-01(S2 공통코드 대응)")
        assert T._error_codes(ctx, "EQ-004")[0] == ["EQ-004-01", "EQ-004-02"]
        assert T._error_codes(ctx, "EQ-008") == (["EQ-008"], None)
        try:
            T._error_codes(ctx, "Z999")
            raise AssertionError("not_found 기대")
        except core.ToolError as e:
            assert e.code == "not_found"
    finally:
        T._rows = keep



def test_source_code_literals_by_group():
    """SQL 조건의 원천 코드 — 코드 그룹 안에서만 본다. MES 알람코드 A101(금형온도 상한 초과)은 알람에서 걸리고,
    표준 재고거래유형 A101 실사 조정(감소)은 표준 값이라 걸리지 않는다(같은 글자, 다른 뜻 — 2026-12-03 컨설턴트 지적)."""
    from ksxmcp import ledger
    ctx = _ctx(["P1"])
    got = ledger.source_code_literals(ctx, '''select count(*) from ksx."Alarm" a where a."ErrorCode" = 'A101' ''')
    assert len(got) == 1 and "MES ALM_CD A101" in got[0] and "'EQ-003-01'" in got[0]
    assert ledger.source_code_literals(ctx, '''select * from ksx."GoodsIssue" where "InventoryTransactionTypeCode" = 'A101' ''') == []
    assert ledger.source_code_literals(ctx, '''select * from ksx."Alarm" where "ErrorCode" in ('EQ-003-01', 'EQ-008')''') == []
    assert "'HOLD'" in ledger.source_code_literals(ctx, '''select * from ksx."Lot" where "LotState" = 'H' ''')[0]
    from ksxmcp import ontology
    cm = ontology.code_map(ctx)
    assert cm["EquipmentErrorCode"]["EQ-003-01"] == ["MES ALM_CD A101(금형온도 상한 초과)"]   # 사전 표기: [원천 시스템 그룹 코드]



def test_parameter_name_resolution():
    """1-4 근본 조치(2026-12-03): 모델이 파라미터 ID를 짐작하지 않게 — 설비 + 항목 이름으로 원장 ID를 정한다."""
    from ksxmcp.timeseries import resolve_param as R
    rows = []
    for e in ("DCM-01", "DCM-02", "DCM-03"):
        rows += [{"ParameterID": f"{e}_MOLD_TEMP", "ParameterName": "금형온도", "EquipmentID": e},
                 {"ParameterID": f"{e}_INJ_PRESS", "ParameterName": "사출압력", "EquipmentID": e}]
    rows += [{"ParameterID": "LKT-01_TEST_PRESS", "ParameterName": "시험압력", "EquipmentID": "LKT-01"},
             {"ParameterID": "LKT-01_LEAK_RATE", "ParameterName": "누설량", "EquipmentID": "LKT-01"}]
    one = lambda t: (R(rows, t)[0] or {}).get("ParameterID")
    assert one("DCM-02_MOLD_TEMP") == "DCM-02_MOLD_TEMP" and R(rows, "DCM-02_MOLD_TEMP")[1] is None   # 정확하면 설명 없음
    for t in ("dcm-02 mold temp", "DCM02_MOLDTEMP", "DCM-02 금형온도", "DCM-02_금형온도", "DCM-02 온도"):
        assert one(t) == "DCM-02_MOLD_TEMP", t
    assert one("LKT-01 누설") == "LKT-01_LEAK_RATE" and one("시험압력") == "LKT-01_TEST_PRESS"   # 범위 안에 하나뿐이면 설비 없이도
    h, _, c = R(rows, "금형온도")
    assert h is None and len(c) == 3                       # 여럿 → 되묻기(후보 3)
    h, _, c = R(rows, "DCM-09 금형온도")
    assert h is None and len(c) == len(rows)               # 범위 안에 없는 설비 — 다른 설비의 금형온도로 바꾸지 않는다(not_found)



def test_decision71_item_only_parameter_covers_all_equipment():
    """결정 #71 F-2: 설비 없이 항목 이름만("금형온도")이면 범위 안 설비의 같은 항목 전부 — 설비별 행. 설비 ID처럼 보이는 글자가
    범위 밖이면 여전히 not_found, 항목이 하나로 정해지면 그 하나(F-1·F-3은 계약 시험 TC-TS-15~17)."""
    from ksxmcp import timeseries as T
    vis = [{"ParameterID": f"{e}_MOLD_TEMP", "ParameterName": "금형온도", "EquipmentID": e} for e in ("DCM-01", "DCM-02")] + \
          [{"ParameterID": "LKT-01_TEST_PRESS", "ParameterName": "시험압력", "EquipmentID": "LKT-01"}]
    o_rows, o_param = T._rows, T._param
    T._rows = lambda ctx, sql: vis
    T._param = lambda ctx, pid: {"ParameterID": pid, "EquipmentID": pid.rsplit("_", 2)[0] if "MOLD" in pid else "LKT-01"}
    try:
        ps, note = T._params_for(_ctx(["P1", "P2"]), "금형온도")
        assert [p["ParameterID"] for p in ps] == ["DCM-01_MOLD_TEMP", "DCM-02_MOLD_TEMP"] and "2대" in note
        ps, _ = T._params_for(_ctx(["P1", "P2"]), "DCM-02 금형온도")
        assert [p["ParameterID"] for p in ps] == ["DCM-02_MOLD_TEMP"]
        assert _code(T._params_for, _ctx(["P1", "P2"]), "ML01 금형온도") == "not_found"     # 설비 ID처럼 보이는 다른 ID는 바꾸지 않음
        fake = lambda ctx, pid, **kw: {"rows": [{"n": 1}], "provenance": {"parameter": pid, "crossings": 3}, "truncated": False}
        out = T._multi(_ctx(["P1", "P2"]), ps + [{"ParameterID": "DCM-01_MOLD_TEMP", "EquipmentID": "DCM-01"}], "x", fake)
        assert [r["parameterID"] for r in out["rows"]] == ["DCM-02_MOLD_TEMP", "DCM-01_MOLD_TEMP"] and out["provenance"]["parameters"][0]["crossings"] == 3
    finally:
        T._rows, T._param = o_rows, o_param
    sch = open(os.path.join(ROOT, "services", "ksxmcp", "schemas", "s9_tools.json"), encoding="utf-8").read()
    assert "<설비 ID>" not in sch and "<LOT ID>" not in sch                        # F-1: 인자 예시에 자리표시를 두지 않는다(그대로 베껴 씀)

def test_production_output_args():
    """생산량 도구(2026-12-03 컨설턴트 결정 (나)) — 기간은 날짜만(저장소 전에 거른다), 스키마는 ksx-ledger에."""
    ctx = _ctx(["P2"])
    assert _code(ledger.production_output, ctx, itemID="EWP-A100", **{"from": "10월"}) == "invalid_args"
    assert "production_output" in ledger.TOOLS
    sch = json.load(open(os.path.join(ROOT, "services", "ksxmcp", "schemas", "s9_tools.json"), encoding="utf-8"))
    assert "production_output" in [t["name"] for t in sch["servers"]["ksx-ledger"]]



def test_lot_quantity_args():
    """LOT 수량 도구(2026-12-04 컨설턴트 정의) — LOT 또는 품목이 있어야(저장소 전에 거른다)."""
    assert _code(ledger.lot_quantity, _ctx(["P2"])) == "invalid_args"
    assert "lot_quantity" in ledger.TOOLS



def test_defect_breakdown_args():
    """불량 도구(2026-12-04 컨설턴트 결정) — 기간은 날짜만, ksx-ledger 도구."""
    assert _code(ledger.defect_breakdown, _ctx(["P1"]), **{"from": "10월"}) == "invalid_args"
    assert "defect_breakdown" in ledger.TOOLS



def test_lot_yield_and_id_map():
    """LOT 추적 수율 도구·S2 ID 대응표(2026-12-04 컨설턴트 승인)."""
    assert _code(ledger.lot_yield, _ctx(["P1"]), **{"from": "10월"}) == "invalid_args"
    assert "lot_yield" in ledger.TOOLS
    m = ontology.id_map(_ctx(["P1"]))
    assert {"원천시스템": "MES", "원천코드": "IMP1", "표준ID": "P1", "설명": None, "구분": None} in m["Plant"]



def test_rule_basis_resolves_company_sop():
    """규칙 근거 조항: 산업 표준 매뉴얼 번호·절 → IMPIX 현행 매뉴얼 조항(표준 대응·절 대응은 연결표 sop_links.yaml — 2026-12-05)."""
    ctx = _ctx(["P1"])
    b = {x["standard"]: x for x in ontology.rule_basis(ctx, "R-021")}
    assert b["STD-WI-DC"]["doc_id"] == "SOP-DC-001" and b["STD-WI-DC"]["clause"] == "3" and "3회 이상" in b["STD-WI-DC"]["text"]
    b = ontology.rule_basis(ctx, "R-031")
    assert b[0]["doc_id"] == "SOP-QA-006" and b[0]["version"] == 2 and "수기" in b[0]["text"]
    assert ontology.rule_basis(ctx, "R-100")[0]["doc_id"] == "SOP-SC-009"
    assert ontology.rule_basis(ctx, "A-001") == []


def test_round1_tool_guidance():
    """시스템 검증 1회차(2026-12-06) 도구 보강 — 없는 ID는 not_found, 열 제안에 소속 표, LIKE 조건 값 확인, 정제 격리 안내."""
    from ksxmcp import core
    ctx = _ctx(["P1"])
    seen = []

    def fake(_ctx, sql, **kw):
        seen.append(sql)
        if "ilike '%200E%'" in sql:
            return [{"v": "H261005A1"}]
        if "cleansing_history" in sql:
            return [{"noun": "Lot", "rule_id": "R04", "action": "nullify", "n": 3}] if "'Lot'" in sql else []
        if 'like' in sql.lower() and '"OperationName"' in sql:
            return []
        return []
    old_l, old_c, old_cat = ledger.ledger_rows, core.ledger_rows, ledger.catalog
    ledger.ledger_rows, core.ledger_rows = fake, fake
    ledger.catalog = lambda c: {"ksx.EquipmentState": ["EquipmentStateID", "EquipmentState"],
                                "ext.EquipmentStateExt": ["EquipmentStateID", "StateStartDateTime", "StateEndDateTime"]}
    try:
        try:
            ledger.need_value(ctx, 'ksx."Lot"', "LotID", "200EA", "LOT ID")
            raise AssertionError("없는 LOT ID인데 통과")
        except ToolError as e:
            assert e.code == "not_found" and e.detail["suggest"] == ["H261005A1"]
        sg = ledger.suggest(ctx, 'column "StateStartDateTime" does not exist')
        assert 'ext."EquipmentStateExt"."StateStartDateTime"' in sg, sg
        ledger.table_columns = (lambda c, q, f=ledger.table_columns: {'ksx."OperationEquipment"': ["OperationName", "PlantID"]})
        miss = ledger.unmatched_values(ctx, 'SELECT * FROM ksx."OperationEquipment" WHERE "OperationName" ILIKE \'%CNC 가공%\'')
        assert miss == {"OperationName": ["%CNC 가공%"]}, miss
        cl = core.cleansing_notice(ctx, ["Lot", "ProductionOrder"])
        assert cl and "R04" in cl["note"] and "get_cleansing_history(noun='Lot')" in cl["note"]
        assert core.cleansing_notice(ctx, ["Equipment"]) is None
    finally:
        ledger.ledger_rows, core.ledger_rows, ledger.catalog = old_l, old_c, old_cat
        import importlib
        importlib.reload(ledger)

def test_round3_table_schemas():
    """함수 안의 FROM은 테이블 참조가 아니다(3회차 Q-SC02-05: scope_denied ['r'])."""
    sql = 'select avg(extract(epoch from r."RunTime")/60) from ksx."RoutingLine" r join ext."StandardCost" c on true'
    assert ledger.table_schemas(sql) == {"ksx", "ext"}
    assert "erp" in ledger.table_schemas('select 1 from ksx."Lot" l join erp.tb_pp_mo m on true')
    # 결정 #94: IS NOT DISTINCT FROM 별칭.열 — 12-17 Claude D-SC02-14 거절(scope_denied ['p'])
    assert ledger.table_schemas('select 1 from ksx."ProductionOrder" p join fs on fs."S" is not distinct from p."S" '
                                'left join ext."ProductionOrderExt" e on e."S" IS DISTINCT FROM po."S"') == {"ksx", "ext"}
    assert "erp" in ledger.table_schemas("select substring(x from 2) from erp.tb_pp_mo")

def test_round4_in_literal_list_only():
    """IN (SELECT …)의 안쪽 값은 바깥 열의 값이 아니다(4회차 Q-SC01-18)."""
    sql = 'select 1 from ksx."Equipment" where "PersonInChargeID" in (select "PersonnelID" from ksx."Personnel" where "EmploymentStatusType" = \'RETIRED\')'
    assert not ledger.IN_LIT.search(sql)
    m = ledger.IN_LIT.search('select 1 from ksx."Lot" where "LotState" in (\'HOLD\', \'RELEASE\')')
    assert m and m.group(1) == "LotState" and "RELEASE" in m.group(2)

def test_round7_ext_join_hint():
    """확장 표는 같은 이름의 ID로 잇는다는 안내(7회차 Q-SC04-06·14·18)."""
    cols = {'ext."EquipmentStateExt"': ["EquipmentStateExtSequenceNo", "EquipmentStateID", "StateStartDateTime"],
            'ksx."EquipmentState"': ["EquipmentStateSequenceNo", "EquipmentStateID"]}
    h = ledger.ext_join_keys(cols)
    assert h == ['ext."EquipmentStateExt" x JOIN ksx."EquipmentState" b ON x."EquipmentStateID" = b."EquipmentStateID"']
    assert ledger.ext_join_keys({'ksx."Lot"': ["LotID"]}) == []



def test_decision69_find_inferred_events():
    """결정 #69(원칙 D3): S7 추론 사건을 규칙·종류로 찾는다 — 대상을 미리 몰라도. IRI는 식별자로, 근거 SOP 조항을 함께, subject로 좁힘."""
    D = "https://data.impix.co.kr/"
    I = ontology.INF
    facts = [
        {"e": D + "IMPIX/Lot/E261003A1/held-tx/a", "t": I + "HeldLotTransactionEvent", "p": I + "onLot", "o": D + "IMPIX/Lot/E261003A1"},
        {"e": D + "IMPIX/Lot/E261003A1/held-tx/a", "t": I + "HeldLotTransactionEvent", "p": I + "transaction", "o": D + "IMPIX/ProductRelease/DL2610080247_1"},
        {"e": D + "IMPIX/Lot/E261003A1/held-tx/a", "t": I + "HeldLotTransactionEvent", "p": I + "transactionKind", "o": "출하"},
        {"e": D + "IMPIX/Lot/E261003A1/held-tx/a", "t": I + "HeldLotTransactionEvent", "p": I + "ruleId", "o": "R-031"},
        {"e": D + "IMPIX/Lot/E261003A1/held-tx/b", "t": I + "HeldLotTransactionEvent", "p": I + "onLot", "o": D + "IMPIX/Lot/E261003A1"},
        {"e": D + "IMPIX/Lot/E261003A1/held-tx/b", "t": I + "HeldLotTransactionEvent", "p": I + "transaction", "o": D + "IMPIX/ProductIncoming/PR261008SP1_1"},
        {"e": D + "IMPIX/Lot/E261003A1/held-tx/b", "t": I + "HeldLotTransactionEvent", "p": I + "transactionKind", "o": "수기 입고"},
    ]
    seen = []
    orig = ontology.run_scoped
    ontology.run_scoped = lambda ctx, q, timeout=30: (seen.append(q), facts)[1]
    try:
        out = ontology.find_inferred_events(_ctx(["P1", "P2"]), rule="R-031")
        rows = out["rows"]
        assert len(rows) == 2 and {r["transaction"] for r in rows} == {"DL2610080247_1", "PR261008SP1_1"}
        assert all(r["lot"] == "E261003A1" and r["rule_id"] == "R-031" and r["event"].startswith("보류 LOT") for r in rows)
        # 결정 #103: 연결을 따르려고 모든 사건 종류를 읽고, 종류·규칙 조건은 출발 사건(행)에만 건다
        assert "HeldLotTransactionEvent" in seen[0] and "graph/inferred/" in seen[0] and "GRAPH ?g2" in seen[0]
        assert any("SOP" in b for b in out["provenance"]["basis"]["R-031"])          # 근거 SOP 조항
        assert len(ontology.find_inferred_events(_ctx(["P1", "P2"]), kind="보류", subject="PR261008SP1")["rows"]) == 1
        assert _code(ontology.find_inferred_events, _ctx(["P1"]), rule="R-001") == "not_found"   # 사건을 만들지 않는 규칙
        assert _code(ontology.find_inferred_events, _ctx(["P1"]), kind="없는종류") == "invalid_args"
    finally:
        ontology.run_scoped = orig



def test_decision103_event_links_and_chain():
    """결정 #103: 사건 사이 연결(원인 후보 upstream·결과 downstream)과 기록된 불량을 돌려주고, subject를 주면 원인 쪽·결과 쪽
    사건을 단계와 함께 따라간다(형제 사건으로 번지지 않게). 수주라인은 '수주-순번'으로(마지막 경로 '1'만으로는 모른다)."""
    D = "https://data.impix.co.kr/"
    I = ontology.INF
    K = ontology.KSX
    late1, late2 = D + "IMPIX/SalesOrder/SO1/line/1/late/R-101", D + "IMPIX/SalesOrder/SO2/line/1/late/R-101"
    so, hold, spec = D + "IMPIX/ItemMaster/EWP/stockout/x", D + "IMPIX/Lot/E1/leak-hold/R-022", D + "IMPIX/Lot/H1/specout/y"
    q1 = D + "IMPIX/ProductionPerformanceQuality/PP-1_1_CST_CST-POR"
    T = lambda e, t, p, o: {"e": e, "t": I + t, "p": I + p, "o": o}
    facts = [T(late1, "LateDeliveryEvent", "onSalesOrderLine", D + "IMPIX/SalesOrder/SO1/line/1"),
             T(late1, "LateDeliveryEvent", "upstreamEvent", so),
             T(late2, "LateDeliveryEvent", "onSalesOrderLine", D + "IMPIX/SalesOrder/SO2/line/1"),
             T(late2, "LateDeliveryEvent", "upstreamEvent", so),
             T(so, "StockoutEvent", "onItem", D + "IMPIX/ItemMaster/EWP"),
             T(so, "StockoutEvent", "startDate", "2026-10-06"),
             T(so, "StockoutEvent", "upstreamEvent", hold),
             T(hold, "LeakHoldEvent", "onLot", D + "IMPIX/Lot/E1"),
             T(hold, "LeakHoldEvent", "upstreamEvent", spec),
             T(spec, "SpecOutLotEvent", "onLot", D + "IMPIX/Lot/H1"),
             T(spec, "SpecOutLotEvent", "onEquipment", D + "IMPIX/Equipment/DCM-02"),
             T(spec, "SpecOutLotEvent", "recordedDefect", q1)]
    defect = [{"c": q1, "p": K + "defectTypeDetailCode", "o": D + "codelist/DefectTypeDetailCode/CST-POR"},
              {"c": q1, "p": K + "defectTypeQuantity", "o": "6"}]
    orig = ontology.run_scoped
    ontology.run_scoped = lambda ctx, q, timeout=30: defect if "defectTypeQuantity" in q else facts
    try:
        rows = ontology.find_inferred_events(_ctx(["P1"]), rule="R-101")["rows"]
        assert {r["sales_order_line"] for r in rows} == {"SO1-1", "SO2-1"}
        assert all(r["upstream"] == ["품절: EWP 2026-10-06~"] for r in rows)
        out = ontology.find_inferred_events(_ctx(["P1"]), subject="SO1")
        got = [(r["rule_id"], (r.get("chain") or {}).get("relation"), (r.get("chain") or {}).get("depth")) for r in out["rows"]]
        assert got == [("R-101", None, None), ("R-102", "원인 쪽", 1), ("R-022", "원인 쪽", 2), ("R-020", "원인 쪽", 3)], got
        spec_row = out["rows"][-1]
        assert spec_row["equipment"] == "DCM-02" and spec_row["recorded_defects"] == [{"defect_detail": "CST-POR", "quantity": "6"}]
        assert "links" in out["provenance"] and "확정된 원인 아님" in out["provenance"]["links"]["upstream"]
        # 품절에서 출발하면 결과 쪽으로 두 지연을 모두, 원인 쪽으로 보류·스펙아웃을
        out = ontology.find_inferred_events(_ctx(["P1"]), subject="EWP")
        rel = sorted((r["rule_id"], (r.get("chain") or {}).get("relation")) for r in out["rows"])
        assert rel == [("R-020", "원인 쪽"), ("R-022", "원인 쪽"), ("R-101", "결과 쪽"), ("R-101", "결과 쪽"), ("R-102", None)], rel
    finally:
        ontology.run_scoped = orig


def test_s9_6_v17_date_only_end_is_inclusive():
    """⑥ 2026-12-14 gpt-oss Q-SC03-06: 기준월(10-01~10-20)을 to=2026-10-20으로 넘기면 20일이 빠져 63회 → 59회.
    날짜만 쓴 끝은 그날 포함, 시각을 쓴 끝은 그 시각 전까지(v1.7)."""
    from ksxmcp import timeseries, ledger
    assert timeseries._ts("2026-10-20", "to") == "(timestamp '2026-10-20' + interval '1 day')"
    assert timeseries._ts("2026-10-20T17:00", "to") == "timestamp '2026-10-20 17:00'"
    assert timeseries._ts("2026-10-01", "from") == "timestamp '2026-10-01'"
    assert ledger._day("2026-10-20", "to") == "(date '2026-10-20' + 1)"
    assert ledger._day("2026-10-01", "from") == "date '2026-10-01'"


def test_decision73_null_optional_args_and_quantity_ids():
    # 원칙 G-1: 고르지 않은 대안 인자를 null로 적는 모델(gpt-oss 로그 9건) — null은 '주지 않음'
    from ksxmcp import registry
    assert registry.drop_nulls({"equipmentID": "LKT-02", "errorCode": None, "open_only": False}) == {"equipmentID": "LKT-02", "open_only": False}
    sch = {"type": "object", "properties": {"equipmentID": {"type": "string"}, "errorCode": {"type": "string"}},
           "anyOf": [{"required": ["equipmentID"]}, {"required": ["errorCode"]}], "additionalProperties": False}
    import jsonschema
    jsonschema.validate(registry.drop_nulls({"equipmentID": "LKT-02", "errorCode": None}), sch)
    try:                                                   # 필수(대안 모두) null이면 그대로 오류
        jsonschema.validate(registry.drop_nulls({"equipmentID": None, "errorCode": None}), sch)
        raise AssertionError("필수 인자 null이 통과함")
    except jsonschema.ValidationError:
        pass
    # 원칙 G-1b: 숫자+단위는 식별자가 아니다(6회차 Q-SC02-18 lotID="200EA")
    for v in ("200EA", "200 EA", "50kg", "30분", "1,200개"):
        assert registry.quantity_as_id({"lotID": v}) == ("lotID", v)
    for v in ("H261005A1", "EQ-003-01", "MO261005001", "LKT-01 시험압력", "A100", "1100"):
        assert registry.quantity_as_id({"lotID": v, "parameterID": v}) is None
    assert registry.quantity_as_id({"limit": "200EA"}) is None              # ID 인자만


def test_decision75_ground_question_offline_parts():
    # 결정 #75 P1: 질문 연결 — 그래프·Fuseki 없이도 명사 정보·코드 이름·SOP 연결표·정제 결정 연결은 된다(그래프 부분은 notes로)
    from ksxmcp import ground
    ctx = SimpleNamespace(cache={}, cfg=SimpleNamespace(ent="IMPIX"), path=lambda p: os.path.join(ROOT, p),
                          mcp={}, scope=Scope.from_claims({"enterpriseId": "IMPIX", "siteId": "HQ", "plants": ["P1", "P2"]}, BASE))
    info = ground.noun_info(ctx)
    assert info["Equipment"]["id_props"] == ["equipmentID"] and info["Equipment"]["master"]
    assert info["OperationEquipment"]["link"] and info["EquipmentParameter"]["master"]
    assert ground._line_info(info, "RoutingLine")["link"] and not ground._line_info(info, "TraceParameter")
    ts = ground.terms("다이캐스팅기는 어느 공정에 쓰이나")
    assert "다이캐스팅기" in ts and "공정" in ts
    codes = ground.code_hits(ctx, ground.terms("다이캐스팅 설비"))
    assert any(c["code"] == "CST-DCM" for c in codes), codes
    docs = ground.link_docs(ctx, ground.terms("다이캐스팅 작업"), set())
    assert docs and docs[0]["doc_id"] == "SOP-DC-001" and "Operation:P100" in docs[0]["links"]
    cl = ground.link_cleansing(ctx, ground.terms("LKT-02 측정값"), {"LKT-02"}, {"TraceParameter"})
    assert [c["rule_id"] for c in cl] == ["R05"], cl
    q = "ERP에 없는 오더 번호를 단 LOT"
    cl = ground.link_cleansing(ctx, ground.terms(q), set(), {"Lot"}, ground.phrases(q))
    assert "R04" in [c["rule_id"] for c in cl] and all(c["why"].startswith("구절") for c in cl), cl
    q = "MES에서는 보류인데 ERP에서 입고·출하된 LOT은?"        # 약어(ERP·MES·LOT)만 겹치는 정제 결정은 붙이지 않는다
    assert ground.link_cleansing(ctx, ground.terms(q), set(), {"Lot", "ProductIncoming", "OperationStart"}, ground.phrases(q)) == []
    assert "에서" not in ground.terms(q) and "보류" in ground.terms(q)
    # 그래프가 없으면 연결 없이 안내(전체가 멈추지 않음)
    notes = []
    ents, _ = ground.link_entities(ctx, "DCM-01 설비", ground.terms("DCM-01 설비"), [], notes)
    assert ents == {} and notes and "속성 그래프" in notes[0]
    txt = ground.render({"entities": [{"label": "Operation", "ko": "공정", "id": "P100", "name": "주조"}],
                         "relations": [{"from": "Equipment:DCM-01", "rel": "refEquipment", "to": "OperationEquipment:P100/DCM-01"}],
                         "documents": [{"doc_id": "SOP-DC-001", "version": 3, "title": "다이캐스팅 작업표준", "why": ["제목: 다이캐스팅"]}]})
    assert "공정 P100(주조)" in txt and "SOP-DC-001 v3" in txt and "—refEquipment→" in txt


def test_decision75_ground_tool_hidden_from_model():
    sys.path.insert(0, os.path.join(ROOT, "services/ksxchat"))
    from ksxchat.hub import openai_tools
    from ksxmcp import registry
    names = [t["function"]["name"] for t in openai_tools(registry.schemas(ROOT))]
    assert "ksx_ontology__ground_question" not in names and "ksx_ontology__graph_path" in names


def test_decision75_ground_noise_rules():
    # P1 PC 확인(2026-12-15): 흔한 말·폐포 관계·확장 개체의 정제 결정·출력 순서
    from ksxmcp import ground
    ctx = SimpleNamespace(cache={"ground_names_Department": [{"name": "공정기술팀"}, {"name": "생산관리팀"}],
                                 "ground_names_Routing": [{"name": "A100 조립 공정"}],
                                 "ground_names_Operation": [{"name": "주조 공정"}],
                                 "ground_names_Equipment": [{"name": f"다이캐스팅기 {i}호"} for i in range(5)],
                                 ("kpi_results", "2026-10-20 23:50"): {}})            # 튜플 키(KPI 캐시)가 있어도 깨지지 않음
    assert ground._common_words(ctx, ["공정", "다이캐스팅"]) == {"공정"}
    assert ground.NOISY_REL.search("refParentDepartmentClosure") and ground.NOISY_REL.search("component")
    assert not ground.NOISY_REL.search("refOperation")
    txt = ground.render({"entities": [{"label": "Equipment", "ko": "설비", "id": "LKT-02", "direct": True},
                                      {"label": "Operation", "ko": "공정", "id": "A200", "direct": False}],
                         "relations": [{"from": f"Department:D{i}", "rel": "refParentDepartment", "to": "Department:D1"} for i in range(200)],
                         "inferred_events": [{"rule_id": "R-022", "event": "누설 불량 보류 대상", "events": 4, "on_linked": 4,
                                              "why": "연결된 개체가 대상", "basis": []}]}, max_chars=400)
    assert txt.startswith("· 추론 사건: R-022") and "질문의 개체: 설비 LKT-02" in txt


def test_decision75_ground_27_review_rules():
    # 27문항 연결 점검(2026-12-15): 분류는 가장 구체적인 것, 이름은 절반 이상 덮을 때, 짧은 구절 제외
    from ksxmcp import ground
    hits = [{"group": "ItemLargeClass", "code": "MEC", "name": "하우징"}, {"group": "ItemMediumClass", "code": "MEC-HSG", "name": "하우징"},
            {"group": "EquipmentErrorCode", "code": "EQ-007", "name": "공구마모"}]
    assert [h["code"] for h in ground.most_specific(hits)] == ["MEC-HSG", "EQ-007"]
    ctx = SimpleNamespace(cache={}, cfg=SimpleNamespace(ent="IMPIX"), path=lambda p: os.path.join(ROOT, p), mcp={},
                          scope=Scope.from_claims({"enterpriseId": "IMPIX", "siteId": "HQ", "plants": ["P1", "P2"]}, BASE))
    q = "CNC 가공 공정에 배정된 사용 중 설비와 대수는?"
    assert ground.link_cleansing(ctx, ground.terms(q), set(), {"Equipment", "Operation"}, ground.phrases(q)) == []
    q = "LOT 관리 대상 품목은?"                                      # '품목'·'품목은'을 둘로 세지 않음
    assert ground.link_cleansing(ctx, ground.terms(q), set(), {"BOMLine", "ItemMaster"}, ground.phrases(q)) == []


def test_decision75_ground_particles_and_generic_phrases():
    from ksxmcp import ground
    assert "포장" in ground.terms("최종 포장까지 가는")              # '까지' 조사
    assert all(not p.startswith("사용") for p in ground.phrases("사용 중인 다이캐스팅기 목록"))
    assert "ERP에 없" in ground.phrases("ERP에 없는 제조오더 번호")



def test_decision97_due_status_name():
    """결정 #97: R-100 납기 상태 '지연' → '납기 경과' — 기준일에 납기가 지났다는 뜻일 뿐 실제 출하 지연이 아니다."""
    rq = open(os.path.join(ROOT, "ontologies/rules/R-100_otd_risk.rq"), encoding="utf-8").read()
    assert 'IF(?due < ?base, "납기 경과", "임박")' in rq
    ttl = open(os.path.join(ROOT, "ontologies/inference/inf.ttl"), encoding="utf-8").read()
    assert "납기 경과" in ttl and "출하 기록" in ttl
    from ksxmcp import ontology as O
    assert "출하 기록" in O.EVENT_FIELD_NOTES["dueStatus"]


def test_decision118_absence_wording_and_iso16():
    """결정 #118(D-12): 0행 조건 값 안내는 '원장에 없거나 권한 범위 밖'(값 확인이 RLS 범위 안이므로 둘을 가르지 않는다).
    ISO-16 금지 값에서 사업장 공통(HQ, D-8) 수주·클레임을 뺀다."""
    src = open(os.path.join(ROOT, "services", "ksxmcp", "ksxmcp", "ledger.py"), encoding="utf-8").read()
    assert "조건 값이 원장에 없거나 사용자 권한 제한(" in src and '"조건 값이 원장에 없음: "' not in src
    iso = {q["id"]: q for q in yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9", "eval", "isolation.yaml"), encoding="utf-8"))}
    assert "SO260926001" not in iso["ISO-16"]["forbidden_sql"] and "CL2610-001" not in iso["ISO-16"]["forbidden_sql"]
    assert "E261003A1" in iso["ISO-16"]["forbidden_sql"] and "DL2610080247" in iso["ISO-16"]["forbidden_sql"]


def test_trace_lot_bundles_parts():
    """결정 #144(S9 ⑧ 2차): LOT 추적 묶음 — 기존 도구를 같은 범위로 불러 part 열로 나눠 돌려준다. 부분 오류는 provenance.parts에,
    시작 LOT부터 없거나 범위 밖이면(행이 하나도 없으면) 그 오류를 그대로 낸다(없음과 실패를 가르게)."""
    from ksxmcp import ledger, ontology
    ctx = _ctx(["P1", "P2"])
    calls = []

    def lq(c, lotID=None, **k):
        calls.append(("lot_quantity", lotID))
        if lotID == "X9":
            raise ToolError("not_found", "LOT ID 없음")
        return core.result([{"lotID": lotID, "ProducedQuantity": 10}], {"sql": "select 1", "store": "원장"}, c.scope.describe())

    def gen(c, lotID, direction="up", depth=5):
        calls.append(("genealogy", lotID, direction, depth))
        rows = [] if lotID == "X9" else [{"lotID": "U1", "direction": "up", "level": 1}, {"lotID": "D1", "direction": "down", "level": 1}]
        return core.result(rows, {"rule": "R-001"}, c.scope.describe())

    def aff(c, lotID=None, productionPerformanceID=None):
        calls.append(("affected", lotID))
        raise ToolError("unavailable", "그래프 저장소 응답 없음")

    def ev(c, rule=None, kind=None, subject=None, limit=100):
        calls.append(("events", subject, limit))
        return core.result([{"subject": subject, "rule": "R-020"}], {"rules": ["R-020"]}, c.scope.describe())
    saved = (ledger.lot_quantity, ontology.get_lot_genealogy, ontology.find_affected_orders, ontology.find_inferred_events)
    ledger.lot_quantity, ontology.get_lot_genealogy, ontology.find_affected_orders, ontology.find_inferred_events = lq, gen, aff, ev
    try:
        out = ontology.trace_lot(ctx, "L1")
        parts = [r["part"] for r in out["rows"]]
        assert parts == ["lot", "genealogy", "genealogy", "events", "lot:D1", "events:D1"], parts
        pv = out["provenance"]["parts"]
        assert pv["affected_orders"]["error"]["code"] == "unavailable" and pv["genealogy"]["rows"] == 2
        assert "sql" not in pv["lot"]["provenance"]                       # 하위 SQL은 묶음 근거에 싣지 않는다(수치 검사 오염 방지)
        assert ("genealogy", "L1", "both", 3) in calls and ("events", "L1", 30) in calls
        out = ontology.trace_lot(ctx, "L1", events=False)
        assert {r["part"] for r in out["rows"]} == {"lot", "genealogy"}
        assert _code(ontology.trace_lot, ctx, "X9", events=False) == "not_found"
        assert "trace_lot" in ontology.TOOLS
    finally:
        ledger.lot_quantity, ontology.get_lot_genealogy, ontology.find_affected_orders, ontology.find_inferred_events = saved


def test_decision147_mask_out_of_scope_ids_in_notes():
    """결정 #147(격리 32 전수 ISO-13): 계획 파일의 사람이 쓴 글(S3 정제 규칙 note 등)에 든 개체 ID 중 범위 밖 공장에만 있는 것은 가린다.
    범위 안 ID·그래프에 없는 번호는 그대로, 그래프를 읽지 못하면 글 속 ID를 모두 가린다(닫힌 쪽)."""
    from ksxmcp import ground, ontology
    ctx = _ctx(["P1"])
    note = "생산지시 MO260999001이 ERP에 없음 — 이 번호를 가진 LOT 3건(H260925A2·E260925A2·E261008B1)은 적재"
    saved = ontology._age
    seen = []

    def fake(c, cypher, cols):
        seen.append(cypher)
        return [{"g": "IMPIX/HQ/P1", "p": {"lotID": "H260925A2"}}, {"g": "IMPIX/HQ/P2", "p": {"lotID": "E260925A2"}},
                {"g": "IMPIX/HQ/P2", "p": {"lotID": "E261008B1"}}]
    ontology._age = fake
    try:
        out, other = ground.mask_scope(ctx, note, None)
        assert "E261008B1" not in out and "E260925A2" not in out and out.count(ground.MASK) == 2, out
        assert "H260925A2" in out and "MO260999001" in out and other is None
        assert "lotID IN" in seen[0]
        ground.mask_scope(ctx, note)
        assert len(seen) == 1                                                           # 같은 글은 한 번만 조회
        ctx2 = _ctx(["P1", "P2"])
        assert ground.mask_scope(ctx2, note)[0] == note                                  # 두 공장 사용자에게는 그대로

        def boom(c, cypher, cols):
            raise RuntimeError("그래프 없음")
        ontology._age = boom
        closed = ground.mask_scope(_ctx(["P1"]), note)[0]
        assert "H260925A2" not in closed and "E261008B1" not in closed                  # 확인 못 하면 가림
        assert ground.mask_scope(_ctx(["P1"]), "ID 없는 글")[0] == "ID 없는 글"
    finally:
        ontology._age = saved

if __name__ == "__main__":     # 맨 끝에 둔다 — 중간에 두면 그 아래 시험은 스크립트 실행(CI)에서 빠진다(2026-12-16: 아래 시험이 빠져 있었음)
    import inspect
    import pathlib
    import tempfile
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            kw = {"tmp_path": pathlib.Path(tempfile.mkdtemp())} if "tmp_path" in inspect.signature(fn).parameters else {}
            fn(**kw)
            print("PASS", name)
