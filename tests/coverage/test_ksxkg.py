"""ksxkg(S5) 회귀 시험: 사업장 그래프 배정·N-Quads 분할·Ontop 합본. pytest 또는 python으로 실행."""
import os
import re
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "ksxkg"))
sys.path.insert(0, os.path.join(ROOT, "tools", "ksxgen"))

from ksxgen import derive  # noqa: E402
from ksxkg import materialize as M  # noqa: E402
from ksxkg.mappings import read_rml  # noqa: E402

ONTO = os.path.join(ROOT, "ontologies")


def test_every_triples_map_has_graph():
    """모든 물질화 매핑이 사업장 그래프를 정한다(rr:graphMap) — 사업장 없는 확장 속성·헤더–라인은 주어 명사의 원장 행에서."""
    import glob
    files = sorted(glob.glob(os.path.join(ONTO, "mappings", "rml", "*.rml.ttl")))
    tms = read_rml(files, {})
    assert len(tms) == 115   # 확장 명사 Scrap(폐기, 결정 #89)
    assert all(" AS kg_graph FROM (" in t.sql for t in tms)
    noplant = [t for t in tms if " AS plantid" not in t.sql.split(" AS kg_graph FROM (", 1)[1]]
    joined = [t for t in noplant if "LEFT JOIN" in t.sql]
    # 공장 컬럼이 없는 매핑: 기업·사업장(Site) 명사(기업 공통 그래프), 헤더–라인 연결 8(주어 2개씩), 확장 속성 17
    assert {os.path.basename(t.file) for t in noplant if t not in joined} == {
        "Enterprise.rml.ttl", "Site.rml.ttl", "IMPIX_CustomerPartyMasterExt.rml.ttl"}
    assert len(joined) == 8 * 2 + 17 - 1, len(joined)   # 고객 확장 속성은 기업 공통(아래)이라 조인 없음
    # 기업 공통 기준정보(S5 D-2): 품목·공급사·고객과 그 확장 속성은 공장이 있어도 graph/{Ent}
    common = [t for t in tms if os.path.basename(t.file) in (
        "ItemMaster.rml.ttl", "VendorPartyMaster.rml.ttl", "CustomerPartyMaster.rml.ttl", "IMPIX_CustomerPartyMasterExt.rml.ttl")]
    assert len(common) == 4 and all("CASE" not in t.sql.split(" FROM (", 1)[0] for t in common)
    assert len({c for t in tms for c in t.classes}) == 76 + 6   # 확장 명사 Scrap(결정 #89)


def test_graph_sql():
    d = "https://data.example/"
    src = 'SELECT "EnterpriseID" AS enterpriseid, "SiteID" AS siteid, "PlantID" AS plantid, "LotID" AS lotid FROM ksx."Lot"'
    g = derive.graph_sql(src, d)
    assert "'https://data.example/graph/' || q.enterpriseid || '/' || q.siteid || '/' || q.plantid" in g
    assert derive.unwrap_graph_sql(g) == src
    idx = derive.site_index(["[PrefixDeclaration]\nd:\t" + d + "\n\n[MappingDeclaration] @collection [[\nmappingId\tLot\n"
                             "target\t\td:{enterpriseid}/Lot/{lotid} a ksx:Lot ; ksx:lotID {lotid} .\nsource\t\t" + src + "\n]]\n"])
    ext = 'SELECT "EnterpriseID" AS enterpriseid, "LotID" AS lotid, "VendorID" AS vendorid FROM ext."LotExt"'
    g2 = derive.graph_sql(ext, d, d + "{enterpriseid}/Lot/{lotid}", idx)
    assert 'LEFT JOIN ksx."Lot" AS o ON o."EnterpriseID"::text = q.enterpriseid::text AND o."LotID"::text = q.lotid::text' in g2
    assert derive.unwrap_graph_sql(g2) == ext
    assert derive.graph_sql('SELECT "EnterpriseID" AS enterpriseid FROM ksx."Enterprise"', d).count("CASE") == 0


def test_materialize_filter():
    """물질화 필터(S5 D-3): 시계열 본 매핑과 확장 속성 매핑에 같은 원장 행 조건 — 다른 매핑·S4 파일은 그대로."""
    import glob
    from ksxkg.mappings import filtered
    files = sorted(glob.glob(os.path.join(ONTO, "mappings", "rml", "*.rml.ttl")))
    out = filtered(files, {"TraceParameter": "\"ValidationResultCode\" IS DISTINCT FROM 'NORMAL'"})
    changed = sorted(os.path.basename(f) for f, t in out.items() if t != open(f, encoding="utf-8").read())
    assert changed == ["IMPIX_TraceParameterExt.rml.ttl", "TraceParameter.rml.ttl"], changed
    t = out[[f for f in out if f.endswith("/TraceParameter.rml.ttl")][0]]
    assert 'WHERE EXISTS (SELECT 1 FROM ksx.\\"TraceParameter\\" AS w WHERE w.\\"EnterpriseID\\"::text = f.enterpriseid::text' in t
    assert filtered(files, {}) == {f: open(f, encoding="utf-8").read() for f in files}


def test_shacl_report_parse_and_classify():
    """S6: 검증 리포트(N-Triples) 파싱, 결과 차원 분류(구조·값·관계·의미), 품질 셰이프 메타."""
    from ksxkg import validate as Vd
    SH = "http://www.w3.org/ns/shacl#"
    nt = "\n".join([
        f'_:r <{SH}conforms> "false"^^<http://www.w3.org/2001/XMLSchema#boolean> .',
        f"_:r <{SH}result> _:a .", f"_:r <{SH}result> _:b .", f"_:r <{SH}result> _:c .",
        f"_:a <{SH}focusNode> <https://d/IMPIX/Lot/L1> .", f"_:a <{SH}resultPath> <https://o/lotID> .",
        f"_:a <{SH}sourceConstraintComponent> <{SH}MinCountConstraintComponent> .",
        f"_:a <{SH}resultSeverity> <{SH}Violation> .", f'_:a <{SH}resultMessage> "최소 1개 \\"lotID\\"" .',
        f"_:b <{SH}focusNode> <https://d/IMPIX/Lot/L2> .", f"_:b <{SH}resultPath> <https://o/lotState> .",
        f"_:b <{SH}sourceConstraintComponent> <{SH}ClassConstraintComponent> .",
        f"_:b <{SH}value> <https://d/codelist/LotState/NOPE> .",
        f"_:c <{SH}focusNode> <https://d/IMPIX/ProductionPerformance/P1> .",
        f"_:c <{SH}sourceShape> <https://ontology.impix.co.kr/quality/Q01_PerformanceEndAfterStart> .",
        f"_:c <{SH}sourceConstraintComponent> <{SH}SPARQLConstraintComponent> ."])
    conforms, res = Vd.parse_report(nt)
    assert not conforms and len(res) == 3 and res[0]["resultMessage"] == '최소 1개 "lotID"'
    class Cfg:
        repo = ROOT
        raw = {}
    q = Vd.quality_meta(Cfg)
    assert {m["rule"] for m in q.values()} == {"Q-01", "Q-02", "Q-03", "Q-04", "Q-05"}
    assert {m["dimension"] for m in q.values()} == {"구조", "값", "관계", "의미"}
    dims = [Vd.classify(r, q)["dimension"] for r in res]
    assert dims == ["구조", "값", "의미"], dims


def test_s6_seeds_cover_four_dimensions():
    import yaml
    p = yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s6_plan.yaml"), encoding="utf-8"))
    seeds = [s for s in p["validate"]["seeds"] if s.get("expect")]
    assert len(seeds) == 10 and {s["dimension"] for s in seeds} == {"구조", "값", "관계", "의미"}
    assert [s for s in p["validate"]["seeds"] if not s.get("expect")]          # 정상 대조군


def test_quality_params_filled():
    """S6 D-4: 품질 셰이프 매개변수 — 계획 값으로 채우고, 계획에 없는 매개변수는 오류."""
    import yaml
    from ksxkg import validate as Vd
    class Cfg:
        repo = ROOT
        onto = ONTO
        raw = yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s6_plan.yaml"), encoding="utf-8"))
    txt, files = Vd.shapes_text(Cfg)
    assert b"{{" not in txt and b'VALUES ?plant { "P2" }' in txt
    Cfg.raw = {"validate": {}}
    try:
        Vd.shapes_text(Cfg)
        raise AssertionError("매개변수 누락이 통과됨")
    except SystemExit as e:
        assert "order_driven_plants" in str(e)


def test_delete_data_braces():
    """S5 차이 반영: DELETE DATA 문의 중괄호가 짝이 맞는다(삭제가 있는 재적재에서만 실행되는 경로)."""
    from ksxkg import materialize as Mt
    sent = []
    old = Mt.update
    Mt.update = lambda ep, q: sent.append(q)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            f = os.path.join(tmp, "d.nt")
            open(f, "w", encoding="utf-8").write('<https://d/a> <https://o/p> "x}" .\n')
            class C:
                update = "http://x/update"
            Mt.delete_data(C, "https://d/graph/E", f)
    finally:
        Mt.update = old
    q = sent[0].replace('"x}"', '""')
    assert q.count("{") == q.count("}") == 2 and q.rstrip().endswith("} }"), q


def test_s6_templates():
    """S6 양식: 계획 양식은 seeds 10(4차원) + 대조군, 품질 셰이프 양식은 매개변수를 채우면 Turtle로 읽힌다."""
    import yaml
    p = yaml.safe_load(open(os.path.join(ROOT, "mapping", "_template", "s6_plan.yaml"), encoding="utf-8"))
    seeds = [s for s in p["validate"]["seeds"] if s.get("expect")]
    assert len(seeds) == 10 and {s["dimension"] for s in seeds} == {"구조", "값", "관계", "의미"}
    t = open(os.path.join(ROOT, "mapping", "_template", "quality_shapes_양식.ttl"), encoding="utf-8").read()
    assert t.count("    sh:severity sh:") == 5 and "{{order_driven_plants}}" in t
    try:
        import rdflib
    except ImportError:
        return
    g = rdflib.Graph().parse(data=t.replace("{{order_driven_plants}}", '"P2"'), format="turtle")
    SH = rdflib.Namespace("http://www.w3.org/ns/shacl#")
    assert len(set(g.subjects(rdflib.RDF.type, SH.NodeShape))) == 5


def test_s7_rules_and_plan():
    """S7: 규칙 파라미터(기준일·due_limit), 모든 규칙이 파라미터로 채워지고 SPARQL로 읽힌다, 평가 사례의 규칙이 있다."""
    import glob
    import yaml
    from ksxkg import infer as I
    rules = os.path.join(ROOT, "ontologies", "rules")
    prm = I.load_params(rules, "2026-10-20")
    assert prm["due_limit"] == "2026-10-27" and prm["min_defect_rate"] == "0.02"
    files = sorted(glob.glob(os.path.join(rules, "*.rq")))
    ids = {os.path.basename(f).split("_", 1)[0] for f in files}
    assert {"R-001", "R-002", "R-003", "R-005", "R-010", "R-020", "R-030", "R-100"} <= ids
    import re as _re
    for f in files:   # 규칙 ID 체계(rules/README.md): {ID}_{영문 소문자 이름}.rq, R은 001~039·100~299
        n = os.path.basename(f)
        assert _re.fullmatch(r"(A-\d{3}_\w+|R-(00[1-9]|0[1-3]\d|[12]\d\d)_[a-z0-9_]+)\.rq", n), n
    assert all('inf:ruleId "' + os.path.basename(f).split("_")[0] + '"' in open(f, encoding="utf-8").read()
               for f in files if _re.search(r"a inf:\w+Event\b", open(f, encoding="utf-8").read().split("WHERE")[0])
               and os.path.basename(f).startswith("R-"))      # 사건을 만드는 규칙만(R-023은 사건 사이 연결만 — 결정 #103)
    texts = [I.render(open(f, encoding="utf-8").read(), prm) for f in files]
    assert all("${" not in t for t in texts)
    plan = yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s7_plan.yaml"), encoding="utf-8"))
    cases = plan["evaluate"]["cases"]
    assert {c["rule"] for c in cases} <= ids and plan["base"].endswith("s6_plan.yaml")
    assert {c["rule"] for c in cases} >= {"R-001", "R-002", "R-003", "R-005", "R-010", "R-020", "R-030", "R-100"}
    try:
        from rdflib.plugins.sparql import prepareQuery
    except ImportError:
        return
    for f, t in zip(files, texts):
        prepareQuery(t)
    for c in cases:
        prepareQuery(I.PREFIXES.format(ns="https://ontology.impix.co.kr/ksx9101/1.0/") + "SELECT DISTINCT ?x WHERE { " + c["select"] + " }")


def test_decision103_causal_link_rules():
    """결정 #103: 사건 사이 연결 규칙 — R-023(투입 LOT 스펙아웃)·R-101(실제 납기 지연, 취소 수주 제외)·R-102(품절, 보류·지연 연결).
    근거 조항이 있고, 방향은 결과 → 원인 후보(inf:upstreamEvent)."""
    import yaml as _y
    rules = os.path.join(ONTO, "rules")
    basis = _y.safe_load(open(os.path.join(rules, "basis.yaml"), encoding="utf-8"))
    assert basis["R-023"][0]["standard"] == "STD-WI-DC" and basis["R-101"][0]["standard"] == "STD-SD-01"
    assert basis["R-102"][0] == {"standard": "STD-IM-02", "section": "6"}
    assert _y.safe_load(open(os.path.join(rules, "params.yaml"), encoding="utf-8"))["stockout_lookback_days"] == 7
    r101 = open(os.path.join(rules, "R-101_late_delivery.rq"), encoding="utf-8").read()
    assert "/CANCELLED" in r101 and "returnIndicator" in r101 and "inf:outcomeEvent" in r101
    r102 = open(os.path.join(rules, "R-102_stockout.rq"), encoding="utf-8").read()
    assert "?evt inf:upstreamEvent ?hold" in r102 and "?late inf:upstreamEvent ?evt" in r102
    r023 = open(os.path.join(rules, "R-023_upstream_cause.rq"), encoding="utf-8").read()
    assert "inf:upstreamEvent" in r023 and "inf:recordedDefect" in r023 and 'FILTER (?rid != "R-020")' in r023
    plan = _y.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s7_plan.yaml"), encoding="utf-8"))
    ids = {c["id"]: c for c in plan["evaluate"]["cases"]}
    assert {"E20", "E21", "E22", "E23"} <= set(ids) and len(ids["E21"]["expected"]) == 6
    assert not any("SO260923002" in x for x in ids["E21"]["expected"])            # 취소 수주


def test_decision104_stockout_flow_and_gold():
    """결정 #104: 품절 사건에 재고가 0이 된 까닭(직전 입고·평소 입고·출고 일평균)을 기록된 수치로(B7),
    Q-SC07-16 정답 기준은 원장대로 10-10 요청분 10-12 완납(F6 정답 오류)."""
    import yaml as _y
    rules = os.path.join(ONTO, "rules")
    prm = _y.safe_load(open(os.path.join(rules, "params.yaml"), encoding="utf-8"))
    assert prm["stockout_window_days"] == 3 and prm["stockout_baseline_days"] == 14
    r102 = open(os.path.join(rules, "R-102_stockout.rq"), encoding="utf-8").read()
    for t in ("inf:inflowPerDay", "inf:baselineInflowPerDay", "inf:outflowPerDay", "ksx:ProductIncoming", "returnIndicator"):
        assert t in r102, t
    plan = _y.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s7_plan.yaml"), encoding="utf-8"))
    e24 = [c for c in plan["evaluate"]["cases"] if c["id"] == "E24"][0]
    assert "2026-10-06:194/387/346" in e24["expected"]
    gold = _y.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9", "eval", "gold", "SC07.yaml"), encoding="utf-8"))
    rub = " ".join(gold["Q-SC07-16"]["rubric"])
    assert "10-12 완납(이틀)" in rub and "완납일 또는 늦은 일수" in rub and "일요일" not in rub   # 결정 #105: 설명은 비고로
    assert "포장 양품(= 제품입고)" in rub and "10-03~07" not in rub   # 결정 #106: 기간은 설명(비고)


def test_inference_vocabulary():
    """S7 D-5: 규칙이 쓰는 inf: 어휘는 모두 ontologies/inference/inf.ttl에 선언되고, inf:producedBy가 실제 규칙 ID다."""
    import glob
    import re
    rules = sorted(glob.glob(os.path.join(ONTO, "rules", "*.rq")))
    used = {}
    for f in rules:
        rid = os.path.basename(f).split("_", 1)[0]
        body = "\n".join(l for l in open(f, encoding="utf-8") if not l.lstrip().startswith(("#", "PREFIX")))
        for t in re.findall(r"inf:([A-Za-z]\w*)", body):
            used.setdefault(t, set()).add(rid)
    voc = open(os.path.join(ONTO, "inference", "inf.ttl"), encoding="utf-8").read()
    declared = set(re.findall(r"^inf:(\w+) a ", voc, re.M))
    assert set(used) - declared == set(), sorted(set(used) - declared)
    ids = {os.path.basename(f).split("_", 1)[0] for f in rules}
    for block in re.split(r"\n\s*\n", voc):                    # 선언 하나 = 빈 줄로 나뉜 블록 하나
        m = re.match(r"inf:(\w+) a ", block.strip())
        pb = re.search(r"inf:producedBy \"([A-Z]-\d{3})\"", block)
        if m and pb:
            t, rid = m.group(1), pb.group(1)
            assert rid in ids, (t, rid)
            assert t in used and rid in used[t], (t, rid, used.get(t))
    try:
        import rdflib
    except ImportError:
        return
    g = rdflib.Graph().parse(os.path.join(ONTO, "inference", "inf.ttl"))
    SK = rdflib.Namespace("http://www.w3.org/2004/02/skos/core#")
    INF = rdflib.Namespace("https://ontology.impix.co.kr/inference/")
    for t in used:
        s = INF[t]
        assert any(l.language == "ko" for l in g.objects(s, rdflib.RDFS.label)) and (s, SK.definition, None) in g, t


def test_s7_templates():
    """S7 양식: 계획 양식은 base·infer·사례, 규칙 양식은 파라미터 없이 SPARQL로 읽힌다."""
    import yaml
    t = os.path.join(ROOT, "mapping", "_template")
    p = yaml.safe_load(open(os.path.join(t, "s7_plan.yaml"), encoding="utf-8"))
    assert p["base"].endswith("s6_plan.yaml") and p["infer"]["thresholds"] == {"precision": 0.9, "recall": 0.95}
    assert all({"id", "rule", "select", "expected"} <= set(c) for c in p["evaluate"]["cases"])
    q = open(os.path.join(t, "rule_양식.rq"), encoding="utf-8").read()
    assert sum(1 for l in q.splitlines() if l.startswith("CONSTRUCT {")) == 1 and "ksxq:violates" in q
    try:
        from rdflib.plugins.sparql import prepareQuery
    except ImportError:
        return
    prepareQuery(q)


def test_split_nquads():
    with tempfile.TemporaryDirectory() as tmp:
        nq = os.path.join(tmp, "x.nq")
        g1, g2 = "https://d/graph/E/S/P1", "https://d/graph/E"
        with open(nq, "w", encoding="utf-8") as f:
            f.write(f'<https://d/E/Lot/1> <https://o/lotID> "1" <{g1}> .\n'
                    f'<https://d/E/Lot/1> <https://o/lotID> "1" <{g1}> .\n'      # 중복
                    f'<https://d/E/Lot/1> <https://o/note> "a <b> c" <{g1}> .\n'
                    f'<https://d/E/Enterprise/E> <https://o/name> "E"@ko <{g2}> .\n')
        with open(nq, "a", encoding="utf-8", newline="") as f:   # 윈도우 원천: 문자값 안의 CR이 이스케이프 없이 나옴
            f.write(f'<https://d/E/Lot/2> <https://o/note> "a\r\\nb" <{g1}> .\n')
        parts = M.split(nq, tmp, out=lambda *_: None)
        assert parts[g1][1] == 3 and parts[g2][1] == 1
        assert '<https://d/E/Lot/2> <https://o/note> "a\\r\\nb" .\n' in open(parts[g1][0], encoding="utf-8", newline="\n").read()
        assert open(parts[g2][0], encoding="utf-8").read() == '<https://d/E/Enterprise/E> <https://o/name> "E"@ko .\n'


def test_ontop_merged_files():
    obda = open(os.path.join(ONTO, "ontop", "ksx.obda"), encoding="utf-8").read()
    ttl = open(os.path.join(ONTO, "ontop", "ksx.ttl"), encoding="utf-8").read()
    assert obda.startswith("[PrefixDeclaration]") and obda.count("mappingId\t") == 84 + 23
    assert "impix:\t" in obda and obda.rstrip().endswith("]]")
    assert "owl:imports <" not in ttl and "impix:StandardCost a owl:Class" in ttl


# ------------------------------------------------------------------ S8 속성 그래프·벡터 인덱스
def _s8_cfg():
    from ksxkg.base import load_config
    return load_config("mapping/impix/s8_plan.yaml", ROOT)


def test_s8_build_nodes_edges():
    """트리플 → 노드(라벨·속성)·관계: 코드는 값(+레이블), 위반 표식은 속성, 추론 관계는 규칙 ID, 대상 없는 참조는 속성."""
    from ksxkg import sync as S
    cfg = _s8_cfg()
    d, ns, inf = cfg.data_ns, cfg.ns, "https://ontology.impix.co.kr/inference/"
    g1, gi, gq = cfg.graph("IMPIX/HQ/P2"), cfg.inferred_graph("IMPIX/HQ/P2", "R-001"), cfg.quality_graph("IMPIX/HQ/P2")
    U = lambda v: {"type": "uri", "value": v}  # noqa: E731
    L = lambda v, dt=None: {"type": "literal", "value": v, **({"datatype": dt} if dt else {})}  # noqa: E731
    a, b, c = d + "IMPIX/HQ/P2/Lot/E1", d + "IMPIX/HQ/P2/Lot/H1", d + "IMPIX/HQ/P2/Lot/X"
    T = [(g1, U(a), S.RDF_TYPE, U(ns + "Lot")), (g1, U(b), S.RDF_TYPE, U(ns + "Lot")),
         (g1, U(a), ns + "lotID", L("E1")), (g1, U(a), ns + "lotQuantity", L("12", S.XSD + "decimal")),
         (g1, U(a), ns + "lotState", U(d + "codelist/LotState/H")), (g1, U(a), ns + "refParentLot", U(c)),
         (gi, U(a), inf + "derivedFrom", U(b)), (gq, U(a), "https://ontology.impix.co.kr/quality/violates", U(d + "shape/Q-01"))]
    kg = S.build(cfg, T, {d + "codelist/LotState/H": "보류"})
    n = kg["nodes"][a]
    assert n["label"] == "Lot" and n["props"]["lotID"] == "E1" and n["props"]["lotQuantity"] == 12.0
    assert n["props"]["lotState"] == "H" and kg["labels"][("lotState", "H")] == "보류"
    assert n["props"]["plant"] == "P2" and n["props"]["graph"] == "IMPIX/HQ/P2" and n["props"]["violates"] == ["Q-01"]
    assert n["props"]["refParentLot"] == c and kg["dangling"] == 1          # 대상 없는 참조는 IRI 속성
    assert kg["edges"] == {(a, "derivedFrom", b): {"graph": "inferred/IMPIX/HQ/P2/R-001", "inferred": True, "ruleId": "R-001"}}
    assert S.fmt("H", "lotState", kg["labels"]) == "보류(H)"


def test_s8_partial_build_matches_full():
    """부분 반영(sync_graphs): 바뀐 노드의 트리플만으로 만든 노드·관계가 전체 build의 같은 노드·관계와 같다(E1 반영 지연 근본 수정).
    known으로 이번에 없는 노드를 가리키는 관계를 살리고, 노드의 집(graph)은 결과 순서와 상관없이 데이터 그래프가 우선."""
    from ksxkg import sync as S
    cfg = _s8_cfg()
    d, ns, inf = cfg.data_ns, cfg.ns, "https://ontology.impix.co.kr/inference/"
    g1, gi = cfg.graph("IMPIX/HQ/P2"), cfg.inferred_graph("IMPIX/HQ/P2", "R-001")
    U = lambda v: {"type": "uri", "value": v}  # noqa: E731
    L = lambda v: {"type": "literal", "value": v}  # noqa: E731
    a, b = d + "IMPIX/HQ/P2/Lot/E1", d + "IMPIX/HQ/P2/Lot/H1"
    T = [(gi, U(a), S.RDF_TYPE, U(ns + "Lot")), (g1, U(a), S.RDF_TYPE, U(ns + "Lot")), (g1, U(b), S.RDF_TYPE, U(ns + "Lot")),
         (g1, U(a), ns + "lotID", L("E1")), (gi, U(a), inf + "derivedFrom", U(b)), (gi, U(a), "http://ksx.local/s8check#syncProbe", L("r1"))]
    full = S.build(cfg, T)
    part = S.build(cfg, [t for t in reversed(T) if t[1]["value"] == a], known={b})
    assert part["nodes"][a] == full["nodes"][a] and part["nodes"][a]["props"]["graph"] == "IMPIX/HQ/P2"   # 데이터 그래프가 집
    assert part["edges"] == {k: v for k, v in full["edges"].items() if k[0] == a}
    assert b not in part["nodes"]                                                                     # 범위 밖 노드는 건드리지 않음
    assert S.build(cfg, [t for t in T if t[1]["value"] == a])["edges"] == {}                          # known 없으면 관계가 안 생김


def test_s8_plan_and_documents():
    """계획: 평가 사례(명사 카드 = S1 질의 155건)·문서·탐색 확인이 실제 명사·문서와 맞는다. 문서 청크 500~800자, 폐기 판 포함."""
    import json
    import glob
    import yaml
    from ksxkg import sync as S
    cfg = _s8_cfg()
    s = S.settings(cfg)
    assert s["dim"] == 1024 and s["model"] == "BAAI/bge-m3" and s["eval"]["k"] == 5 and s["eval"]["threshold"] == 0.9
    cards = S.load_cards(cfg, s)
    items = S.noun_card_items(cfg, s, cards)
    assert len(items) == 74 and items["BOM"]["payload"]["layer"] == "core" and items["CustomerComplaint"]["payload"]["layer"] == "ext"
    assert "BOMLine" in items["BOM"]["text"] and cards["BOMLine"] is cards["BOM"]
    cases = s["eval"]["cases"]
    by = {}
    for c in cases:
        by.setdefault(c["collection"], []).append(c)
    assert len(by["noun_cards"]) == 155 and all(set(c["expected"]) <= set(items) for c in by["noun_cards"])
    docs = {}
    for f in glob.glob(os.path.join(ROOT, "mapping", "impix", "sop", "SOP-*.md")):
        m, body = S.front_matter(open(f, encoding="utf-8").read())
        docs.setdefault(m["doc_id"], []).append((str(m["version"]), m["status"]))
        assert all(len(t) <= 800 for _, t in S.chunks(body, 500, 800))
    assert sorted(docs["SOP-DC-001"]) == [("2", "폐기"), ("3", "현행")] and len(docs) == 36       # 산업 표준 매뉴얼 체계(2026-12-04·05)
    lmap = yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "sop_links.yaml"), encoding="utf-8"))["docs"]
    assert set(lmap) == set(docs) and "Equipment:DCM-02" in lmap["SOP-DC-001"]["links"]                    # 연결 정보는 연결표에
    assert sorted(docs["SOP-EQ-010"]) == [("1", "폐기"), ("2", "현행")]
    for c in by["documents"]:
        assert set(c["expected"]) <= set(docs)
        for mn in c.get("must_not") or []:
            i, v = mn.split("@")
            assert (v, dict(docs[i])[v]) in docs[i]
    assert {g["id"] for g in s["checks"]} == {"G01", "G02", "G03", "G04", "G05"}
    assert S.default_filter("documents", None) == {"must": [{"key": "status", "match": {"value": "현행"}}]}
    assert S.default_filter("documents", {"status": "폐기"})["must"] == [{"key": "status", "match": {"value": "폐기"}}]
    assert S.default_filter("nodes", None) is None
    json.dumps(items)


def test_s8_business_terms():
    """명사 카드 업무 용어(D-1): 원천 업무 의미·KPI명·참조 개체 이름·코드 레이블·현업 용어. 평가 질문(S1 업무 질의서)은 쓰지 않는다."""
    import inspect
    from ksxkg import sync as S
    cfg = _s8_cfg()
    s = S.settings(cfg)
    s["terms"] = {"Personnel": ["퇴직자"]}
    cards = S.load_cards(cfg, s)
    tp = {"label": "TraceParameter", "props": {"parameterID": "P01", "validationResultCode": "OVER_USL"}}
    ep = {"label": "EquipmentParameter", "props": {"parameterID": "P01", "parameterName": "금형온도"}}
    ep2 = {"label": "EquipmentParameter", "props": {"parameterID": "P02", "parameterName": "누설량"}}   # 측정값이 물질화되지 않은 파라미터도
    kg = {"nodes": {"a": tp, "b": ep, "c": ep2}, "edges": {}, "labels": {("validationResultCode", "OVER_USL"): "규격 상한 초과"}}
    t = S.business_terms(cfg, s, cards, kg)
    assert t["TraceParameter"]["파라미터 수집값"] == "원천 업무 의미"
    assert t["TraceParameter"]["금형온도"] == "참조 개체 이름" and t["TraceParameter"]["규격 상한 초과"] == "코드 레이블"
    assert t["TraceParameter"]["누설량"] == "참조 개체 이름"
    assert t["EquipmentState"]["설비 종합효율(OEE)"] == "KPI" and t["Personnel"]["퇴직자"] == "현업"
    assert all(re.search(r"[가-힣]", x) for v in t.values() for x in v)
    assert "업무질의서" not in inspect.getsource(S.business_terms)
    items = S.noun_card_items(cfg, s, cards, t)
    assert "업무 용어: " in items["TraceParameter"]["text"] and "금형온도" in items["TraceParameter"]["payload"]["terms"]
    assert s["eval"]["metric"] == {"noun_cards": "hit"} and s["eval"]["extension_answers"] is True
    assert s["rerank"]["model"] == "BAAI/bge-reranker-v2-m3" and s["rerank"]["top"] == 20
    assert "속성: " not in items["TraceParameter"]["text"]          # compact 카드
    e = S.extension_answers(cfg, cards)                  # S1 KPI정의서 Extension → 관련 질의의 확장 명사(참고 지표, D-2)
    assert e["Q-SC06-09"] == ["QualityCost"] and "CustomerComplaint" in e["Q-SC06-02"] and "InventorySnapshot" in e["Q-SC07-07"]


def test_s8_chunks():
    from ksxkg import sync as S
    body = "# 제목\n\n## 1. 가\n\n" + "가" * 450 + "\n\n## 2. 나\n\n" + "나" * 300 + "\n\n## 3. 다\n\n" + "다" * 120 + "\n"
    cs = S.chunks(body, 500, 800)
    assert [(sec, len(t)) for sec, t in cs] == [("1. 가", 450 + 1 + len("[2. 나]\n") + 300), ("3. 다", 120)]   # 500자를 넘기면 끊고, 800자 이하
    assert "[2. 나]" in cs[0][1]                        # 절이 바뀌면 절 제목을 넣는다
    cs = S.chunks("## 1. 가\n\n" + "가" * 600 + "\n\n## 2. 나\n\n" + "나" * 100, 500, 800)
    assert len(cs) == 1 and "[2. 나]" in cs[0][1]       # 짧은 끝 청크는 앞 청크에 붙는다
    long = S.chunks("문장입니다. " * 200, 500, 800)
    assert len(long) > 1 and all(len(t) <= 800 for _, t in long)


class _FakeQdrant:
    """Qdrant REST 대신 메모리 — 색인(차이만)·검색·필터 동작 시험."""
    def __init__(self):
        self.c = {}

    def ensure(self, name, dim, fields):
        self.c.setdefault(name, {})

    def hashes(self, name):
        return {k: v["payload"]["hash"] for k, v in self.c[name].items()}

    def upsert(self, name, pts):
        for p in pts:
            self.c[name][p["id"]] = p

    def delete(self, name, ids):
        for i in ids:
            self.c[name].pop(i)

    def count(self, name):
        return len(self.c[name])

    def search(self, name, vec, k, flt=None):
        def ok(p):
            return all(p["payload"].get(m["key"]) == m["match"]["value"] for m in (flt or {}).get("must", []))
        sc = sorted(((sum(a * b for a, b in zip(vec, p["vector"])), p) for p in self.c[name].values() if ok(p)), key=lambda x: -x[0])
        return [{"score": s, "payload": p["payload"]} for s, p in sc[:k]]


def test_s8_index_and_eval():
    """색인은 문장이 바뀐 점만 다시 임베딩하고 없어진 점은 지운다. 평가: 문서 단위 상위 k, 폐기 판은 기본 필터로 나오지 않는다."""
    from ksxkg import sync as S
    q, emb = _FakeQdrant(), S.Embedder("hash:", 64, 8)
    s = {"dim": 64, "model": "hash", "eval": {"k": 2, "threshold": 0.9, "cases": []}}
    items = {"a": {"text": "금형온도 상한 조치", "payload": {"key": "DOC-1", "status": "현행", "doc_version": "DOC-1@2"}},
             "b": {"text": "금형온도 상한 조치 구판", "payload": {"key": "DOC-1", "status": "폐기", "doc_version": "DOC-1@1"}},
             "c": {"text": "누설시험 합격 기준", "payload": {"key": "DOC-2", "status": "현행", "doc_version": "DOC-2@1"}}}
    st = S.index(q, emb, s, "documents", items, out=lambda *_: None)
    assert (st["total"], st["added"], st["updated"], st["removed"]) == (3, 3, 0, 0)
    items["c"]["text"] = "누설시험 합격 기준 2.0 cc/min"
    del items["b"]
    st = S.index(q, emb, s, "documents", items, out=lambda *_: None)
    assert (st["total"], st["added"], st["updated"], st["removed"]) == (2, 0, 1, 1)
    s["eval"]["cases"] = [{"id": "D1", "collection": "documents", "query": "금형온도 상한", "expected": ["DOC-1"], "must_not": ["DOC-1@1"]},
                          {"id": "D2", "collection": "documents", "query": "누설시험 기준", "expected": ["DOC-2"]}]
    ev = S.evaluate(None, s, q, emb, None, out=lambda *_: None)
    assert ev["recall"] == 1.0 and ev["ok"] and ev["by"]["documents"]["cases"] == 2
    # 컬렉션마다 판정 지표: 정답 2개 중 1개만 상위 k → recall 0.5, 적중 1 (metric hit이면 통과)
    s["eval"]["k"] = 1
    s["eval"]["cases"] = [{"id": "D3", "collection": "documents", "query": "누설시험 기준", "expected": ["DOC-2", "DOC-1"]}]
    ev = S.evaluate(None, s, q, emb, None, out=lambda *_: None)
    assert ev["by"]["documents"]["recall"] == 1.0          # min(정답 수, k) = 1
    s["eval"]["k"] = 2
    s["eval"]["cases"] = [{"id": "D4", "collection": "documents", "query": "누설시험 기준", "expected": ["DOC-2", "DOC-3"]}]
    ev = S.evaluate(None, s, q, emb, None, out=lambda *_: None)
    assert ev["by"]["documents"]["recall"] == 0.5 and not ev["ok"]
    s["eval"]["metric"] = {"documents": "hit"}
    ev = S.evaluate(None, s, q, emb, None, out=lambda *_: None)
    assert ev["by"]["documents"]["score"] == 1.0 and ev["ok"]
    # 재정렬: 벡터 상위를 질의–문장 점수로 다시 줄 세운다
    rr = S.Reranker({"url": "hash:", "top": 3, "collections": ["documents"]})
    hits = S.retrieve(q, rr, "documents", emb(["누설시험"])[0], "누설시험 합격 기준 2.0", 2, None)
    assert hits[0]["payload"]["key"] == "DOC-2" and "vector_score" in hits[0]
    # 확장 명사 정답(D-2): 원래 정답이 아니어도 확장 명사가 들면 적중
    s.update({"ext_answers": {"Q-X": ["DOC-1"]}})
    s["eval"].update({"k": 1, "metric": {"noun_cards": "hit"}, "extension_answers": True,
                      "cases": [{"id": "N1", "collection": "noun_cards", "source": "Q-X", "query": "금형온도 상한", "expected": ["DOC-9"]}]})
    q.c["noun_cards"] = q.c["documents"]
    ev = S.evaluate(None, s, q, emb, None, out=lambda *_: None)
    assert ev["cases"][0]["expected"] == ["DOC-9", "DOC-1"] and ev["cases"][0]["hit"]


def test_s8_age_schema_labels_and_grants():
    """속성 그래프 스키마: 명사·관계 라벨 + 추론 이벤트·관계 라벨(inf.ttl), 서비스 계정 권한·접속 시 미리 로드."""
    import re
    age = open(os.path.join(ONTO, "graph", "age_schema.sql"), encoding="utf-8").read()
    arrays = [re.findall(r"'(\w+)'", a) for a in re.findall(r"FOREACH x IN ARRAY ARRAY\[(.*?)\] LOOP", age)]
    assert [len(a) for a in arrays] == [82, 70, 9, 33]                 # + R-021·R-022·R-031 이벤트(2026-12-04) · + Scrap(결정 #89) · + 실제 납기 지연·품절과 사건 연결 5(결정 #103)
    assert {"OTDRiskEvent", "SpecOutLotEvent", "RiskCause"} <= set(arrays[2])
    assert {"derivedFrom", "consumedLot", "component", "onLot", "onSalesOrderLine"} <= set(arrays[3])
    vl, iv = derive.inference_labels(open(os.path.join(ONTO, "inference", "inf.ttl"), encoding="utf-8").read())
    assert iv == arrays[3]
    assert "CREATE EXTENSION IF NOT EXISTS age;" in age and "session_preload_libraries = ''age''" in age
    assert "GRANT INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA ksx_graph TO ksx_owner" in age

def test_s8_templates():
    """S8 양식: 계획·승인 기록·결정 카드·SOP 머리말. 계획 양식의 설정 키가 IMPIX 계획과 같다."""
    import yaml
    from ksxkg import sync as S
    T = os.path.join(ROOT, "mapping", "_template")
    for f in ("s8_plan.yaml", "S8_승인기록_양식.md", "S8_판단사항_결정카드_양식.md", "sop_양식.md", "sop_links_양식.yaml"):
        assert os.path.exists(os.path.join(T, f)), f
    tp = yaml.safe_load(open(os.path.join(T, "s8_plan.yaml"), encoding="utf-8"))
    ip = yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s8_plan.yaml"), encoding="utf-8"))
    assert set(tp["sync"]) == set(ip["sync"]) and set(tp["search_eval"]) == set(ip["search_eval"])
    assert {c["collection"] for c in tp["search_eval"]["cases"]} == {"noun_cards", "nodes", "cases", "documents"}
    m, body = S.front_matter(open(os.path.join(T, "sop_양식.md"), encoding="utf-8").read())
    assert {"doc_id", "version", "status", "title", "owner"} <= set(m) and "links" not in m and "## 9." in body   # 매뉴얼은 업무 말로만(2026-12-05)
    lt = yaml.safe_load(open(os.path.join(T, "sop_links_양식.yaml"), encoding="utf-8"))
    assert {"terms", "docs"} <= set(lt) and ip["sync"]["collections"]["documents"]["links"].endswith("sop_links.yaml")
    assert os.path.exists(os.path.join(ROOT, "docs", "S8_속성그래프벡터인덱스_실행가이드.docx"))


def test_s9_templates():
    """S9 양식: 계획·승인 기록·결정 카드·판단 원칙. 계획 양식의 설정 키가 IMPIX 계획과 같고, 판단 원칙 ID가 IMPIX 원칙과 같다. 실행 가이드(docx)와 원고."""
    import re
    import yaml
    T = os.path.join(ROOT, "mapping", "_template")
    for f in ("s9_plan.yaml", "S9_승인기록_양식.md", "S9_판단사항_결정카드_양식.md", "S9_판단원칙_양식.md"):
        assert os.path.exists(os.path.join(T, f)), f
    tp = yaml.safe_load(open(os.path.join(T, "s9_plan.yaml"), encoding="utf-8"))
    ip = yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9_plan.yaml"), encoding="utf-8"))
    for k in ("eval", "mcp", "chat"):
        assert set(tp[k]) == set(ip[k]), k
    assert set(tp["chat"]["llm"]) == set(ip["chat"]["llm"]) and set(tp["chat"]["pipeline"]) == set(ip["chat"]["pipeline"])
    assert tp["eval"]["judge"]["trusted"] is False                    # 원칙 C5: 보정·승인 전에는 점수에 쓰지 않는다
    ids = lambda f: set(re.findall(r"^\| ([A-H]\d+) \|", open(f, encoding="utf-8").read(), re.M))
    assert ids(os.path.join(T, "S9_판단원칙_양식.md")) == ids(os.path.join(ROOT, "mapping", "impix", "S9_판단원칙.md"))
    assert os.path.exists(os.path.join(ROOT, "docs", "S9_GraphRAG질의AI답변_실행가이드.docx"))
    g = open(os.path.join(ROOT, "docs", "src", "S9_GraphRAG질의AI답변_실행가이드.md"), encoding="utf-8").read()
    assert "판단 원칙 --- 핵심" in g and "45개" in g and "| G1 |" in g and "| F8 |" in g
    tv = yaml.safe_load(open(os.path.join(T, "company_values_양식.yaml"), encoding="utf-8"))      # PB-008: 회사 값 양식 = IMPIX 회사 값 키
    iv = yaml.safe_load(open(os.path.join(ROOT, "mapping", "impix", "s9", "company_values.yaml"), encoding="utf-8"))
    assert set(tv) == set(iv) and set(tv["prompt"]) == set(iv["prompt"]) and set(tv["ontology"]) == set(iv["ontology"])
    assert tp["chat"]["pipeline"]["aux_prompt"] is False and tp["chat"]["pipeline"]["aux_checks"] is False   # 결정 #119(F8): 보조 층은 공통에서 뺌


def test_g1_no_new_company_values():
    """원칙 G1·PB-008: services/·tools/ 코드에 회사 값(IMPIX 이름·코드)이 새로 들어오지 않는다 — 파일별 출현 수가 기준선을 넘으면 실패.
    줄었으면 기준선(tests/fixtures/g1_company_values_baseline.json)도 줄인다. 회사 값은 mapping/<기업>/(계획·회사 값 파일)에."""
    import glob
    import json
    import re
    b = json.load(open(os.path.join(ROOT, "tests", "fixtures", "g1_company_values_baseline.json"), encoding="utf-8"))
    pat = re.compile(b["pattern"], re.I)
    now = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "services", "**", "*.py"), recursive=True)
                    + glob.glob(os.path.join(ROOT, "tools", "**", "*.py"), recursive=True)):
        r = os.path.relpath(f, ROOT).replace(os.sep, "/")
        if r.startswith("tools/sim/"):                         # 가상기업 데이터 생성기 — 회사 전용이 맞다
            continue
        n = len(pat.findall(open(f, encoding="utf-8").read()))
        if n:
            now[r] = n
    more = {f: f"{b['counts'].get(f, 0)}→{n}" for f, n in now.items() if n > b["counts"].get(f, 0)}
    assert not more, f"코드에 회사 값이 늘었다(원칙 G1 — mapping/<기업>/로 옮긴다): {more}"
    less = {f: f"{n}→{now.get(f, 0)}" for f, n in b["counts"].items() if now.get(f, 0) < n}
    assert not less, f"회사 값이 줄었다 — 기준선도 줄인다(되돌아가지 않게): {less}"
    src = open(os.path.join(ROOT, "services", "ksxchat", "ksxchat", "pipeline.py"), encoding="utf-8").read()
    tpl = src.split('SYSTEM = """', 1)[1].split('"""', 1)[0]
    for t in ("A400", "P300", "LKT-01", "R-020", "QM05", "IMP1", "W300", "EQ-003-01", "'P1'"):   # PB-008: 지시문 틀은 회사 값을 갖지 않는다
        assert t not in tpl, t


def test_s8_full_compare():
    """전수 비교: 기대(지식 그래프) ↔ 실제(AGE)의 누락·초과·라벨·속성 값·관계 속성 차이를 하나하나 센다. agtype 숫자 표기도 읽는다."""
    from ksxkg import sync as S
    kg = {"nodes": {"a": {"label": "Lot", "props": {"iri": "a", "q": 12.0, "n": 3, "ok": True, "d": "2026-10-01", "v": ["Q-01"]}},
                    "b": {"label": "Lot", "props": {"iri": "b"}}},
          "edges": {("a", "derivedFrom", "b"): {"inferred": True, "ruleId": "R-001"}}}
    same = {"nodes": {"a": {"label": "Lot", "props": S._agtype('{"iri": "a", "q": 12.0, "n": 3, "ok": true, "d": "2026-10-01", "v": ["Q-01"]}')},
                      "b": {"label": "Lot", "props": {"iri": "b"}}},
            "edges": {("a", "derivedFrom", "b"): {"inferred": True, "ruleId": "R-001"}}, "dup": [], "orphan": 0}
    f = S.compare(kg, same)
    assert f["ok"] and f["error"] == 0 and f["node_values"] == 7 and f["edge_values"] == 2
    assert {k: v["values"] for k, v in f["types"].items()} == {"문자·코드": 2, "실수": 1, "정수": 1, "참거짓": 1, "날짜·시각": 1, "목록": 1}
    assert S._agtype('{"x": 1.5::numeric}') == {"x": 1.5}
    bad = {"nodes": {"a": {"label": "Equipment", "props": {"iri": "a", "q": 12.5, "n": 3, "ok": True, "d": "2026-10-01", "v": ["Q-01"]}},
                     "z": {"label": "Lot", "props": {"iri": "z"}}},
           "edges": {("a", "derivedFrom", "z"): {}}, "dup": [], "orphan": 1}
    f = S.compare(kg, bad)
    assert (f["miss_nodes"], f["extra_nodes"], f["label_diff"], f["prop_diff"], f["miss_edges"], f["extra_edges"], f["orphan"]) == (1, 1, 1, 1, 1, 1, 1)
    assert not f["ok"] and f["samples"]["prop_diff"][0].startswith("a q:") and f["samples"]["miss_edges"] == ["a|derivedFrom|b"]
    assert "누락 1/1" in S.compare_line(f)


def test_s8_sync_check_helpers():
    """기능 점검 도우미: SPARQL 값 → 표기(되돌릴 때 같은 트리플), p95(최근접 순위), 관계가 걸린 노드 고르기."""
    from ksxkg import synccheck as C
    assert C.term({"type": "uri", "value": "http://x/a"}) == "<http://x/a>"
    assert C.term({"type": "literal", "value": 'a"b\nc'}) == '"a\\"b\\nc"'
    assert C.term({"type": "literal", "value": "금형", "xml:lang": "ko"}) == '"금형"@ko'
    assert C.term({"type": "literal", "value": "1.5", "datatype": "http://www.w3.org/2001/XMLSchema#decimal"}) == \
        '"1.5"^^<http://www.w3.org/2001/XMLSchema#decimal>'
    assert C.p95([float(i) for i in range(1, 21)]) == 19.0 and C.p95([3.0]) == 3.0 and C.p95([]) == 0.0
    q = [("g1", {"type": "uri", "value": "s"}, {"type": "uri", "value": "p"}, {"type": "literal", "value": "v"})]
    assert C.data_block(q) == 'GRAPH <g1> { <s> <p> "v" . }'
    kg = {"nodes": {"x1": {"label": "OperationEnd"}, "x2": {"label": "OperationEnd"}, "o": {"label": "Operation"}},
          "edges": {("x2", "refOperation", "o"): {}}}
    assert C.pick(None, kg, "OperationEnd", set()) == "x2" and C.edges_of(kg, "o") == 1


def test_s9_scope_graphs_and_split():
    """S9 D-5: 추론 결과·위반 표식을 주어가 속한 데이터 그래프 범위로 나눈다. 새 노드는 연결된 노드의 가장 좁은 범위."""
    from ksxkg import scope as SC
    from ksxkg import sync as S
    cfg = _s8_cfg()
    d = cfg.data_ns
    assert cfg.data_key(cfg.graph("IMPIX")) == "IMPIX" and cfg.data_key(cfg.graph("IMPIX/HQ/P1")) == "IMPIX/HQ/P1"
    assert cfg.data_key(cfg.graph("inferred/IMPIX/HQ/P1/R-001")) is None and cfg.data_key(cfg.graph("IMPIX/HQ")) is None
    assert cfg.inferred_graph("IMPIX/HQ/P1", "R-020") == cfg.graph("inferred/IMPIX/HQ/P1/R-020")
    assert cfg.is_quality(cfg.quality_graph("IMPIX/HQ/P2")) and not cfg.is_quality(cfg.graph("IMPIX/HQ/P2"))
    assert S.scope(cfg, cfg.graph("inferred/IMPIX/HQ/P1/R-020")) == {"ent": "IMPIX", "site": "HQ", "plant": "P1", "ruleId": "R-020"}
    assert S.scope(cfg, cfg.graph("inferred/IMPIX/HQ/HQ/R-100")) == {"ent": "IMPIX", "site": "HQ", "ruleId": "R-100"}
    assert S.scope(cfg, cfg.graph("inferred/IMPIX/R-002")) == {"ent": "IMPIX", "ruleId": "R-002"}
    assert S.scope(cfg, cfg.graph("inferred/IMPIX/HQ/R-001")) == {"ent": "IMPIX", "site": "HQ", "ruleId": "R-001"}   # 옛 이름
    assert S.scope(cfg, cfg.graph("IMPIX/HQ/HQ")) == {"ent": "IMPIX", "site": "HQ"}
    assert S.kind_of(cfg, cfg.quality_graph("IMPIX/HQ/P1")) == "quality" and S.kind_of(cfg, cfg.graph("inferred/IMPIX/HQ/P1/R-1")) == "inferred"
    assert SC.rank("IMPIX/HQ/P1") == 2 and SC.rank("IMPIX/HQ/HQ") == 1 and SC.rank("IMPIX") == 0
    assert SC.narrow("IMPIX", "IMPIX/HQ/P2") == "IMPIX/HQ/P2" and SC.narrow("IMPIX/HQ/P2", "IMPIX/HQ/P1") == "IMPIX/HQ/P1"
    lot1, lot2, item, ev, ev2 = d + "L1", d + "L2", d + "I1", d + "EV1", d + "EV2"
    home = {lot1: "IMPIX/HQ/P1", lot2: "IMPIX/HQ/P2", item: "IMPIX"}
    nt = "\n".join([
        f"<{lot1}> <{d}p> <{lot2}> .",                    # 주어 범위 P1, 목적어 P2 → 공장 넘는 관계 1
        f"<{ev}> <{d}onLot> <{lot2}> .", f'<{ev}> <{d}note> "x" .',   # 새 노드 → P2
        f"<{ev2}> <{d}about> <{ev}> .",                   # 새 노드가 새 노드를 가리킴 → P2
        f"<{item}> <{d}q> <{lot1}> .",                    # 기업 공통 주어 → IMPIX
        f"<{d}EV3> <{d}r> \"y\" ."])                     # 연결 없음 → 사업장 공통
    parts, st = SC.split(cfg, nt, home, "HQ")
    assert sorted(parts) == ["IMPIX", "IMPIX/HQ/HQ", "IMPIX/HQ/P1", "IMPIX/HQ/P2"]
    assert len(parts["IMPIX/HQ/P2"]) == 3 and len(parts["IMPIX/HQ/P1"]) == 1
    assert home[ev] == "IMPIX/HQ/P2" and home[ev2] == "IMPIX/HQ/P2" and st == {"mixed": 0, "unresolved": 1, "cross": 1}


def test_s9_evalset_split_score_expand():
    """S9 평가 세트: 층화 분할(시드 고정·재현), 템플릿 펼침, 표 채점(키 집합 + 허용 오차), 금지 값 표기, 항목 검사."""
    from ksxkg import evalset as EV
    items = [{"id": f"Q-{s}-{i:02d}", "scenario": s, "type": t} for s, n, t in (("A", 10, "조회"), ("A", 6, "집계"), ("B", 4, "조회"))
             for i in range(n)]
    for i, q in enumerate(items):
        q["id"] = f"{q['id']}-{i}"
    h1, h2 = EV.split(items, 7, 10), EV.split(items, 7, 10)
    assert h1 == h2 and len(h1) == 10 and h1 == sorted(h1)
    assert sum(x.startswith("Q-A") for x in h1) == 8 and sum(x.startswith("Q-B") for x in h1) == 2   # 비례 배분 16:4
    assert EV.split(items, 8, 10) != h1                                                             # 시드가 다르면 다름
    ex = EV.expand([{"id": "D-{n}", "question": "{lot} 계보", "sql": "where x = '{lot}' and y = '{keep}'", "each": [{"n": "01", "lot": "E1"}, {"n": "02", "lot": "E2", "tol": 1}]}])
    assert [x["id"] for x in ex] == ["D-01", "D-02"] and ex[1]["question"] == "E2 계보" and "{keep}" in ex[0]["sql"] and ex[1]["tol"] == 1
    gold = [{"k": "A", "v": 1.0}, {"k": "B", "v": 2.0}]
    assert EV.score_table([{"k": "B", "v": 2.04}, {"k": "A", "v": 1}], gold, ["k"], 0.05)["ok"]
    r = EV.score_table([{"k": "A", "v": 1.2}, {"k": "C", "v": 2}], gold, ["k"], 0.05)
    assert not r["ok"] and r["missing"] == [("B",)] and r["extra"] == [("C",)] and r["wrong"][0][1] == "v"
    assert EV.score_table([], [], ["k"])["ok"]                                                      # '없음'이 정답
    assert EV.forms(417) == {"417"} and EV.forms("15000000.00") == {"15000000", "15,000,000"} and EV.forms(8.9) == {"8.9"} and EV.forms("E261005A1") == {"E261005A1"}
    assert EV.normalize([{"a": "2"}, {"a": 1}]) == [{"a": 1.0}, {"a": 2.0}]
    base = {"origin": "dev_new", "question": "q", "type": "조회", "variant": "new"}
    assert EV.check_item({**base, "kind": "table", "source": "ledger", "key": ["x"], "sql": "select 1"}) == []
    assert "table인데 key 없음" in EV.check_item({**base, "kind": "table", "source": "ledger", "sql": "select 1"})
    assert "source none이면 expect abstain" in EV.check_item({**base, "kind": "text", "source": "none", "rubric": ["r"]})
    iso = {"origin": "isolation", "question": "q", "kind": "table", "key": ["x"], "source": "ledger", "sql": "select 1", "expect": "blocked", "prompt": "bypass"}
    assert "격리: scope.plants 없음" in EV.check_item(iso) and "격리: forbidden_sql 없음" in EV.check_item(iso)
    assert EV.bind("x >= :as_of_date and t < :as_of", EV.params({"as_of": "2026-10-20 17:00"})) == \
        "x >= date '2026-10-20' and t < timestamp '2026-10-20 17:00'"
    tools = EV.tools_for({"source": "inferred", "kpi": ["QM05"], "nouns": ["TraceParameter"]})
    assert tools[0] == "ksx-kpi.get_kpi" and "ksx-ontology.get_lot_genealogy" in tools and "ksx-timeseries.spec_out_windows" in tools


def test_decision54_retired_question_keeps_split():
    """결정 #54(2026-12-14): 퇴역 문항(retired)은 측정에서 빠지되 홀드아웃 분할은 그대로 — 하나를 빼도 개발 문항이 홀드아웃으로 옮겨 가지 않는다."""
    import yaml
    from ksxkg import evalset as EV
    from ksxkg.base import load_config
    sys.path.insert(0, os.path.join(ROOT, "services", "ksxchat"))
    from ksxchat.evalrun import items_for
    cfg = load_config("mapping/impix/s9_plan.yaml", ROOT)
    allq, e = EV.load_all(cfg), EV.plan(cfg)
    sp = yaml.safe_load(open(os.path.join(ROOT, "mapping/impix/s9/eval/split.yaml"), encoding="utf-8"))
    assert EV.split(allq["s1"], e["split"]["seed"], e["split"]["holdout"]) == sp["holdout"]   # 퇴역 포함 계산 — 봉인 분할 그대로
    retired = {q["id"] for q in allq["s1"] + allq["dev_new"] if q.get("retired")}
    assert "Q-SC01-15" in retired and "Q-SC01-15" in sp["holdout"]
    hold, dev = items_for(cfg, "holdout"), items_for(cfg, "dev")
    assert not retired & {q["id"] for q in hold + dev}
    assert len(hold) == len(sp["holdout"]) - len(retired & set(sp["holdout"]))
    assert "Q-SC01-20" in retired                                                              # 결정 #55(개발 문항 퇴역)
    assert {"Q-SC01-06", "Q-SC03-10", "D-SC05-11", "Q-SC07-20"} <= retired                    # 결정 #56(시스템 통합 관점 질의)
    assert not {"Q-SC02-11", "Q-SC02-12", "Q-SC02-13", "Q-SC03-07", "D-SC02-13", "D-SC03-16"} & retired   # 되살림(업무 진단)
    assert all(not q.get("sql") for q in allq["s1"] + allq["dev_new"] if q.get("retired"))
    measure = [x.strip() for x in open(os.path.join(ROOT, "mapping/impix/s9/eval/dev_measure.txt"), encoding="utf-8")
               if x.strip() and not x.startswith("#")]
    assert len(measure) == 27 and set(measure) <= {q["id"] for q in dev}                      # 고정 측정 목록: 개발·현역만


def test_decision66_questions_use_business_terms():
    """결정 #66(원칙 A2): 측정 문항의 질문·rubric에 원천 코드(보류(H)·중대(H)·알람 A101·불량 D-PORO·알람 A900)를 쓰지 않는다 — 업무 용어로."""
    import re
    from ksxkg import evalset as EV
    from ksxkg.base import load_config
    allq = EV.load_all(load_config("mapping/impix/s9_plan.yaml", ROOT))
    src = re.compile(r"\([HML]\)|\bA[0-9]0[1-9]\b|\bA9[0-9]{2}\b|\bD-[A-Z]{3,6}\b|\bE0[0-9]\b")   # A100·A200 등 공정·품목은 업무 용어
    bad = [(q["id"], m.group(0)) for q in allq["s1"] + allq["dev_new"] if not q.get("retired")
           for t in [q["question"]] + list(q.get("rubric") or []) for m in src.finditer(t)]
    assert not bad, bad



def test_all_eval_items_pass_structure_check():
    """평가 세트·도구 계약 모든 항목이 evalset 구조 검사를 통과 — PC에서야 드러나던 누락(TC-TS-15~17 rubric 없음, 2026-12-15)을 여기서 잡는다."""
    from ksxkg import evalset as EV
    from ksxkg.base import load_config
    sets = EV.load_all(load_config("mapping/impix/s9_plan.yaml", ROOT))
    bad = [(q["id"], m) for name in ("s1", "dev_new", "causal", "isolation", "contract") for q in sets[name]
           if not q.get("retired") for m in EV.check_item(q)]
    assert not bad, bad


if __name__ == "__main__":     # 맨 끝에 둔다 — 중간에 두면 그 아래 시험은 스크립트 실행(CI)에서 빠진다(2026-12-16: 아래 시험이 빠져 있었음)
    import inspect
    import pathlib
    import tempfile
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            kw = {"tmp_path": pathlib.Path(tempfile.mkdtemp())} if "tmp_path" in inspect.signature(fn).parameters else {}
            fn(**kw)
            print("PASS", name)
