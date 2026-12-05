"""automap 회귀 시험(S2 완료 기준): 필수 속성 100%·컬럼 판정 100%·오류 0·생성물 최신·지표 목표.

pytest 또는 python으로 실행한다.
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "automap"))

from automap import cli  # noqa: E402
from automap import matcher as M  # noqa: E402
from automap.engine import Engine  # noqa: E402
from automap.stdmodel import Attr  # noqa: E402

PLAN = os.path.join(ROOT, "mapping", "impix", "s2_plan.yaml")
_ENG = None


def eng():
    global _ENG
    if _ENG is None:
        _ENG = Engine(PLAN, ROOT).run()
    return _ENG


def test_completion_criteria():
    e = eng()
    j = e.judgements()
    m = e.metrics(j)
    assert m["errors"] == 0, [i for i in e.issues if i[0] == "오류"][:5]
    assert m["req_missing"] == 0, [(r.noun, r.missing) for r in e.results if r.missing]
    assert m["judge_rate"] == 100.0, [f"{x['table']}.{x['column']}" for x in j if x["kind"] == "미판정"][:10]


def test_metric_targets():
    m = eng().metrics(eng().judgements())
    assert m["det_rate"] >= 70.0, m["det_rate"]          # 구현안내서 5.2: 결정론 해소율 70% 이상
    assert m["fix_rate"] < 20.0, m["fix_rate"]           # 검토자 수정 20% 미만


def test_outputs_current():
    e = eng()
    stale = cli._stale(e, os.path.join(ROOT, e.plan["out"]))
    assert not stale, f"automap run 다시 실행 필요: {stale[:5]}"


def test_known_reviewer_corrections():
    """결정론 오매칭을 계획이 바로잡는지 — 대표 사례 고정."""
    by = {(r.noun, a): m for r in eng().results for a, m in r.maps.items()}
    assert by[("EquipmentState", "EquipmentState")].src == "stat_cd"
    assert by[("EquipmentState", "EquipmentStateID")].transform.startswith("concat('ES-'")
    assert by[("Alarm", "ErrorCode")].src == "alm_cd"
    assert ("DeliveryLine", "RequestedDeliveryDate") not in by        # 실제 납품일을 요청납품일로 매핑하지 않는다


def test_extension_attrs_are_mapped():
    by = {(r.noun, a): m for r in eng().results for a, m in r.maps.items()}
    for k in [("GoodsReceipt", "PurchaseDocumentNumber"), ("EquipmentState", "StateStartDateTime"),
              ("TraceParameter", "LotID"), ("ProductionOrder", "ProductionOrderStatusCode")]:
        assert k in by and by[k].layer == "ext", k


def test_lot_sources_and_material_lot_ids():
    """A안: 로트는 출처 4곳(생산·구매·이관·도입 전 출하), 공급사 LOT 참조는 모두 mat_lot(LOT+품목)으로 만든다."""
    lots = {r.spec.get("file", r.noun): r for r in eng().results if r.noun == "Lot"}
    assert set(lots) == {"Lot", "Lot_material", "Lot_legacy", "Lot_shipped"}, set(lots)
    assert {r.maps["LotOriginType"].transform for r in lots.values()} == {"const(PRODUCTION)", "const(PURCHASE)", "const(LEGACY)"}
    for r in eng().results:
        m = r.maps.get("LotID")
        if m and m.src and ("vend_lot" in m.src or r.table in ("erp.tb_mm_stock_lot",)):
            assert m.transform.startswith("mat_lot("), (r.noun, m.src, m.transform)
        if r.table in ("erp.tb_mm_gr", "qms.qm_iqc", "erp.tb_mm_stock_lot"):
            assert "ItemID" in r.maps, (r.noun, r.table)        # 조합에 쓰인 item_cd도 단독 매칭


def test_filter_columns_checked():
    """filter에 원천에 없는 컬럼을 쓰면 오류(예: mes.tm_param은 use_yn이 아니라 use_flag)."""
    import tempfile
    import yaml
    plan = yaml.safe_load(open(PLAN, encoding="utf-8"))
    sp = next(s for s in plan["specs"] if s["noun"] == "EquipmentParameter")
    sp["filter"] = "use_yn = 'Y' AND e.no_such_col IS NULL"
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as f:
        yaml.safe_dump(plan, f, allow_unicode=True)
    try:
        msgs = [m for lv, w, m in Engine(f.name, ROOT).run().issues if lv == "오류"]
    finally:
        os.unlink(f.name)
    assert any("'use_yn'" in m for m in msgs) and any("'e.no_such_col'" in m for m in msgs), msgs
    assert len(msgs) == 2, msgs                      # 다른 명세의 필터(서브쿼리·함수 포함)는 오류 없음


def test_matcher_stages():
    attrs = [Attr(en, ko, "string", "", False, False, None, None, "", "core", None, None)
             for en, ko in [("ItemID", "품목식별자"), ("DialNumber", "전화번호"), ("PersonnelID", "사원식별자"),
                            ("ItemName", "품목명"), ("UseIndicator", "사용여부")]]
    ab = {"CD": ["ID", "Code"], "NO": ["Number", "ID"], "TEL": "Dial", "EMP": "Personnel", "NM": "Name", "YN": "Indicator"}
    assert M.match("item_cd", None, attrs, ab).attr.en == "ItemID"
    assert M.match("tel_no", None, attrs, ab).attr.en == "DialNumber"
    assert M.match("oper_emp_no", None, attrs, ab).stage == "component"     # 앞 수식 토큰 제거
    assert M.match("use_yn", None, attrs, ab).attr.en == "UseIndicator"
    assert M.match("xyz", None, attrs, ab) is None



def test_company_codes():
    # D-13: 공통코드 워크시트의 회사 열 — 코드명(업무 의미)과 원천 대응을 회사 코드로(S9 ④: '고장'·'보류(H)'를 원장 값과 잇지 못함)
    from automap.codes import build
    eng = Engine(os.path.join(ROOT, "mapping/impix/s2_plan.yaml"), ROOT).run()
    rows = {(r["group"], r["code"]): r for r in build(eng, os.path.join(ROOT, "standards"), os.path.join(ROOT, "extensions/impix"))}
    down = rows[("EquipmentState", "DOWN")]
    assert down["apply"] == "Y" and down["company_name"] == "고장" and down["source"] == "MES EQP_STAT 3(고장)" and down["status"] == "확정(자동)"
    hold = rows[("LotState", "HOLD")]
    assert hold["source"] == "MES LOT_STAT H(보류)" and hold["status"] == "확정(자동)"           # 보완 제안이라도 회사가 같은 이름으로 씀
    assert rows[("InventoryTransactionTypeCode", "I100")]["status"] == "확정(자동)"               # ERP SAL(판매출고) = 판매출고
    i200 = rows[("InventoryTransactionTypeCode", "I200")]                                          # 생산투입 / 생산출고(자재불출) — 이름이 달라 판단
    assert i200["status"] == "확정(검토)" and i200["company_name"] == "생산투입" and not i200["reason"]   # 같은 뜻 → 현장 이름 유지
    # 표준 분류체계 유지, 표준에 없는 IMPIX 코드는 하위 코드(2026-12-02 컨설턴트)
    assert rows[("ItemSmallClass", "PRD-ASY-EWP")]["parent_code"] == "PRD-ASY" and "EWP" in rows[("ItemSmallClass", "PRD-ASY-EWP")]["source"]
    assert rows[("EquipmentMediumClass", "TST-LKT")]["parent_code"] == "TST" and "LKT" in rows[("EquipmentLargeClass", "TST")]["source"]
    assert not any(r["status"] == "검토 필요" for r in rows.values())                              # 업무 승인 전 0
    assert rows[("LotState", "RELEASE")]["status"] == "확정(검토)" and rows[("LotState", "RELEASE")]["company_name"] == "대기"   # 판단: 현장 이름 유지
    assert rows[("DefectTypeCode", "DIM")]["status"] == "확정(자동)"                              # 상세(DIM-OVR)의 상위와 같은 분류
    assert rows[("LotState", "RELEASE")]["company_name"] == "대기"                              # S1 열 주석 "W:대기 …"
    assert rows[("EquipmentLargeClass", "CST")]["status"] == "확장(승인)" and "다이캐스팅기" in rows[("EquipmentLargeClass", "CST")]["source"]
    assert rows[("EquipmentLargeClass", "PRS")]["apply"] == "N"                                 # 원천에 없는 표준 예시
    assert rows[("ValidationResultCode", "OVER_USL")]["status"] == "확정(자동)"                  # 원천 코드 없이 변환이 만드는 값
    assert rows[("ReturnType", "SAL-DEF")]["apply"] == "Y"
    assert rows[("CountryID", "US")]["apply"] == "Y"                                            # 국제표준은 전체 적재
    assert all(r["status"] != "검토 필요" or r["reason"] for r in rows.values())
    # 적용 코드의 상위 코드도 적용 — 원장 CommonCodeMaster의 상위 참조가 끊기지 않게(2026-12-05 D-13 ③)
    assert rows[("InventoryTransferType", "RCV_PRD")]["apply"] == "Y" and rows[("InventoryTransactionType", "RCV")]["apply"] == "Y"
    assert rows[("ReturnType", "SAL")]["apply"] == "Y" and "상위 코드" in rows[("ReturnType", "SAL")]["reason"]
    applied = {(r["group"], r["company_code"]) for r in rows.values() if r["apply"] == "Y"}
    assert all((r["parent_group"], r["parent_code"]) in applied for r in rows.values() if r["apply"] == "Y" and r["parent_group"])


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"통과 {name}")
            except AssertionError as ex:
                fails += 1
                print(f"실패 {name}: {ex}")
    sys.exit(1 if fails else 0)
