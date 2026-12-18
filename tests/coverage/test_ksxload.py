"""ksxload 회귀 시험(S3): 변환 어휘 번역·생성물 최신·적재 목록·규칙. DB 없이 실행한다.

DB를 쓰는 전체 적재(ddl → stage → dbt → publish)는 CI의 s3-load 작업이 실제 dbt로 확인한다.
"""
import os
import re
import sys

import yaml

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "ksxload"))

from ksxload.base import load_config, parse_ddl, topo_order  # noqa: E402
from ksxload.dsl import VOCAB, DslError, Translator, parse_unpivot  # noqa: E402
from ksxload.gen import stale  # noqa: E402

PLAN = "mapping/impix/s3_plan.yaml"


def cfg():
    return load_config(PLAN, ROOT)


def test_dsl_translation():
    t = Translator({"item_cd", "val", "iqc_stat", "gr_qty", "cost_itm", "cost_ym"}, {"p", "o"},
                   {"cost_itm": "COST_ITM"}, {"ev": "u.ev"})
    assert t.expr("upper_trim(item_cd)") == "xfm.upper_trim(s.item_cd)"
    assert t.expr("case(val > p.usl, OVER_USL, NORMAL)") == "CASE WHEN s.val > p.usl THEN 'OVER_USL' ELSE 'NORMAL' END"
    assert t.expr("const(SAL-DEF)") == "'SAL-DEF'" and t.expr("const(1)") == "1" and t.expr("const(true)") == "true"
    assert t.expr("xref(plant, o.fac_id)") == "xfm.xref('plant', (o.fac_id)::text)"
    assert "xfm.code('COST_ITM'" in t.expr("concat(cost_ym,'_',code(cost_itm))")
    assert t.expr("case(ev='ON', ALARM, NORMAL)").startswith("CASE WHEN u.ev='ON'")
    assert parse_unpivot("unpivot(occur_dtm→ON, clear_dtm→OFF)") == [("occur_dtm", "ON"), ("clear_dtm", "OFF")]
    try:
        t.expr("upper_trim(no_such_col)")
        raise AssertionError("없는 컬럼이 통과함")
    except DslError:
        pass


def test_vocab_functions_exist():
    txt = open(os.path.join(ROOT, "etl", "dbt", "macros", "xfm_functions.sql"), encoding="utf-8").read()
    for f in VOCAB:
        assert re.search(rf"function xfm\.{f}\(", txt), f


def test_generated_current():
    bad = stale(cfg())
    assert not bad, f"ksxload gen 다시 실행 필요: {bad[:5]}"


def test_manifest():
    c = cfg()
    man = yaml.safe_load(open(os.path.join(c.dbt_dir, "publish", "impix.yml"), encoding="utf-8"))
    assert len(man["models"]) == 62                                         # + CommonCodeMaster(S2 공통코드 확정본, 2026-12-05)
    tables = {t["table"] for m in man["models"] for t in m["targets"]}
    assert len(tables) == len(man["order"]) == 73   # + ext.Scrap(결정 #89)
    lots = [m["model"] for m in man["models"] if m["noun"] == "Lot"]
    assert sorted(lots) == ["Lot", "Lot_legacy", "Lot_material", "Lot_shipped"]
    alarm = next(m for m in man["models"] if m["model"] == "Alarm")
    assert alarm["kind"] == "unpivot" and "count(s.occur_dtm) + count(s.clear_dtm)" in alarm["expect_sql"]
    ship = next(m for m in man["models"] if m["model"] == "Lot_shipped")
    assert ship["kind"] == "distinct"
    # 대상 테이블 순서: 부모가 자식보다 먼저
    o = man["order"]
    assert o.index("ksx.ProductionOrder") < o.index("ksx.Lot") < o.index("ext.LotExt")


def test_line_matches_header_tests():
    """헤더·라인 명사: 라인 모델마다 '라인 사업장·공장 = 헤더' dbt 테스트(정의서 작성기준, S6 이후 결정)."""
    c = cfg()
    sch = yaml.safe_load(open(os.path.join(c.models_dir, "schema.yml"), encoding="utf-8"))
    got = {m["name"]: t["ksx_line_matches_header"] for m in sch["models"] for t in m.get("tests", [])
           if isinstance(t, dict) and "ksx_line_matches_header" in t}
    assert sorted(got) == ["BOMLine", "DeliveryLine", "PurchaseOrderLine", "RoutingLine", "SalesOrderLine", "WarehouseLocationLine"], sorted(got)
    assert got["BOMLine"]["line_keys"] == ["EnterpriseID", "BOMID", "BOMRevisionNumber"]


def test_rules_cover_s1_high_issues():
    c = cfg()
    covered = {r["issue"] for r in c.raw["rules"]}
    # S1 '상' 11건: Q004·Q011은 S2 로트 A안, Q007은 테이블 제외로 처리 — 나머지는 S3 규칙
    assert {"Q001", "Q002", "Q003", "Q005", "Q006", "Q008", "Q009", "Q010"} <= covered
    sch = yaml.safe_load(open(os.path.join(c.models_dir, "schema.yml"), encoding="utf-8"))
    names = {m["name"] for m in sch["models"]}
    for r in c.raw["rules"]:
        assert os.path.exists(os.path.join(c.models_dir, "xfm", f"{r['model']}__audit.sql")), r["id"]
        assert r["model"] in names


def test_review_decisions():
    """정제 규칙마다 현업 검토 결정이 있다(구현안내서 6.7) — 파생 규칙(R07b)은 앞 규칙(R07)을 따른다."""
    from ksxload.review import ACTION_KO, _parent_review
    c = cfg()
    rv = c.raw.get("review", {})
    for r in c.raw["rules"]:
        assert r["action"] in ACTION_KO, r["id"]
        d, of = _parent_review(r["id"], rv)
        assert d.get("decision") and d.get("decided"), f"{r['id']}: review.decision 없음"
    assert set(rv) <= {r["id"] for r in c.raw["rules"]}
    assert c.raw["approval"]["status"] in ("approved", "conditional", "rejected")
    for x in c.raw.get("s2_regressions", []):
        assert x.get("decision"), x.get("id")


def test_topo_order():
    t = parse_ddl([os.path.join(ROOT, "ontologies", "ddl", "ksx.sql"), os.path.join(ROOT, "ontologies", "ddl", "ext_impix.sql")])
    o = topo_order(t, list(t))
    assert o[:3] == ["ksx.Enterprise", "ksx.Site", "ksx.Plant"]
    assert o.index("ksx.Alarm") < o.index("ext.AlarmExt")


def test_scope_rls_sql():
    """S9 D-5: 표준·확장 테이블 99개 전부에 범위 RLS — 공장·기업 공통·사업장·기업·부모 행(*Ext) 정책을 DDL에서 판정."""
    import yaml
    from ksxload.rls import build_sql, tables_from_ddl
    texts = [open(os.path.join(ROOT, f), encoding="utf-8").read() for f in ("ontologies/ddl/ksx.sql", "ontologies/ddl/ext_impix.sql")]
    common = set(yaml.safe_load(open(os.path.join(ROOT, "ksxgen.yaml"), encoding="utf-8"))["common_graph_nouns"])
    sql, kinds = build_sql(texts, common)
    tabs = tables_from_ddl(texts)
    assert sum(kinds.values()) == len(tabs) == 99, kinds   # 확장 명사 Scrap(폐기, 결정 #89)
    assert kinds["기업 공통"] == 3 and kinds["사업장"] == 1 and kinds["기업"] == 1 and kinds["부모 행"] == 17
    assert sql.count("CREATE POLICY scope_isolation") == 99 and sql.count("ENABLE ROW LEVEL SECURITY") == 99
    lot = next(l for l in sql.splitlines() if l.startswith('CREATE POLICY scope_isolation ON ksx."Lot" '))
    assert "\"PlantID\" = \"SiteID\" OR \"PlantID\" = ANY(" in lot and "app.plant_ids" in lot
    item = next(l for l in sql.splitlines() if l.startswith('CREATE POLICY scope_isolation ON ksx."ItemMaster" '))
    assert "PlantID" not in item and "app.enterprise_id" in item
    ext = next(l for l in sql.splitlines() if l.startswith('CREATE POLICY scope_isolation ON ext."LotExt" '))
    assert 'EXISTS (SELECT 1 FROM ksx."Lot" p WHERE p."EnterpriseID" = ext."LotExt"."EnterpriseID" AND p."LotID" = ext."LotExt"."LotID")' in ext


def test_company_codes_seed():
    """S2 공통코드 확정본 → seed xfm.company_codes → CommonCodeMaster(회사 적용 코드, 사업장 공통) — D-13 ③(2026-12-05)."""
    from ksxload.gen import Gen
    g = Gen(cfg())
    files = g.build()
    sql = files["etl/dbt/models/impix/xfm/CommonCodeMaster.sql"]
    assert "from {{ ref('company_codes') }} s" in sql and "where (s.apply = 'Y')" in sql and "cast('HQ' as text) as \"PlantID\"" in sql
    seed = files["etl/dbt/seeds/impix/company_codes.csv"]
    assert seed.startswith("code_group,group_name,") and "company_codes" in files["etl/dbt/seeds/impix/seeds.yml"]
    m = next(e for e in g.manifest if e["model"] == "CommonCodeMaster")
    assert m["expect_sql"] == 'select count(*) from xfm."company_codes" s where s.apply = \'Y\''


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
