"""ksx-ontology — 명사 카드·SPARQL·추론 결과·경로 탐색 (구현안내서 표 30, S9 D-4).

  get_noun_card         명사 카드(정의·식별·속성·참조·코드) — 어휘, 범위와 무관
  sparql_query          생성 SPARQL — 검증(구문·어휘·안전·권한) 후 허용 Named Graph만으로 실행(FROM NAMED 강제)
  get_lot_genealogy     LOT 계보(추론 R-001 consumedLot) — 위로(투입 LOT)·아래로(그 LOT을 쓴 LOT)
  find_affected_orders  LOT·생산실적이 영향을 주는 수주(추론 R-010)
  explain_inference     추론 사실의 근거 — 규칙 ID·규칙 질의·실행 기록·원래 경로
  graph_path            속성 그래프(AGE) 경로 탐색 — 경로의 모든 노드가 허용 범위 안(S8 인계, D-4 추가)
  find_inferred_events  S7 추론 사건 목록 — 규칙·사건 종류로, 대상과 근거 SOP 조항(결정 #69, 원칙 D3)

권한: 지식 그래프는 OPA 허용 그래프(Scope.allow_graph)를 질의의 데이터셋으로 강제하고, 질의가 직접 지정한 그래프가
허용 밖이면 거부한다. 속성 그래프는 노드의 범위 속성(graph)이 허용 범위 키일 때만 지나간다.
"""
from __future__ import annotations

import glob
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

import yaml

from ksxkg.base import DbError

from .core import Context, ToolError, db_error, ledger_rows, result

KSX = "https://ontology.impix.co.kr/ksx9101/1.0/"
INF = "https://ontology.impix.co.kr/inference/"
KNOWN_PREFIX = {"ksx": KSX, "": KSX, "inf": INF}      # 회사 확장 접두어는 회사 값(ontology.ext_prefix)에서 — 원칙 G1(PB-008)


def company(ctx: Context) -> dict:
    """회사 값 파일(mcp.company_values) — events(추론 사건 종류·연결 규칙)·ontology(확장 접두어·T-Box). 없으면 빈 값."""
    if "company" not in ctx.cache:
        f = (ctx.mcp or {}).get("company_values") or ""
        ctx.cache["company"] = (yaml.safe_load(open(ctx.path(f), encoding="utf-8")) or {}) if f else {}
    return ctx.cache["company"]


def ext_prefixes(ctx: Context) -> dict:
    return dict((company(ctx).get("ontology") or {}).get("ext_prefix") or {})


def event_kinds(ctx: Context) -> dict:
    """S7 추론 사건(규칙이 SOP 기준으로 판단한 것) — 사건 종류(inf: 클래스) → (이름, 규칙). 회사 값 events.kinds."""
    return {k: (v["name"], v["rule"]) for k, v in ((company(ctx).get("events") or {}).get("kinds") or {}).items()}
PREFIXES = (f"PREFIX ksx: <{KSX}>\nPREFIX inf: <{INF}>\nPREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>\n"
            "PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>\nPREFIX xsd: <http://www.w3.org/2001/XMLSchema#>\n"
            "PREFIX skos: <http://www.w3.org/2004/02/skos/core#>\n")
UPDATE = re.compile(r"\b(INSERT|DELETE|LOAD|CLEAR|DROP|CREATE|ADD|MOVE|COPY|WITH)\b", re.I)
FORM = re.compile(r"\b(SELECT|ASK|CONSTRUCT|DESCRIBE)\b", re.I)
DEFAULT_LIMIT, MAX_LIMIT = 200, 1000


# ------------------------------------------------------------------ 명사 카드
def cards(ctx: Context) -> dict:
    if "cards" not in ctx.cache:
        out = {}
        for f in sorted(glob.glob(ctx.path("ontologies/catalog/nouns/*.json"))):
            c = json.load(open(f, encoding="utf-8"))
            out[c["noun"]] = c
        ctx.cache["cards"] = out
    return ctx.cache["cards"]


def get_noun_card(ctx: Context, noun: str) -> dict:
    c = cards(ctx).get(noun) or cards(ctx).get(f"{ctx.cfg.ent.lower()}:{noun}")
    if c is None:
        raise ToolError("invalid_args", f"명사 {noun} 없음", available=sorted(cards(ctx)))
    prov = {"store": "명사 카드(S4 ksxgen, ontologies/catalog/nouns)", "noun": c["noun"],
            "standard": f"KS X 9101 {c.get('clause', '')}".strip(), **sql_tables(ctx, c)}
    plants = set(ctx.scope.plants)
    m = [e for e in id_map(ctx).get(c["noun"]) or []                        # 공장 대응은 사용자 범위의 공장만(격리)
         if c["noun"] not in ("Plant", "WarehouseLocation") or e["표준ID"] in plants]
    if m:
        prov["id_map"] = m        # 원천 ID → 표준 ID(S2 대응표, 원장 밖) — "ERP·MES 공장 코드를 표준 공장 ID로"(2026-12-04)
    return result([c], prov, ctx.scope.describe(), False)


def id_map(ctx: Context) -> dict:
    """S2 ID 대응표(xref.csv) → {명사: [{원천 시스템, 원천 코드, 표준 ID, 설명}]}. 원장에는 표준 ID만 있어 원장 조회로는 답할 수 없는
    원천 코드 대응을 명사 카드로 준다(2차 Q-SC01-20, 2026-12-04 컨설턴트 승인)."""
    if "id_map" in ctx.cache:
        return ctx.cache["id_map"]
    import csv
    to_noun = {"enterprise": "Enterprise", "site": "Site", "plant": "Plant", "wh_plant": "WarehouseLocation"}
    out: dict = {}
    try:
        for r in csv.DictReader(open(ctx.path((ctx.mcp or {}).get("xref", "mapping/impix/xref.csv")), encoding="utf-8")):
            n = to_noun.get(r.get("xref") or "")
            if n:
                e = {"원천시스템": r["src_system"], "원천코드": r["src"], "표준ID": r["ksx"], "설명": r.get("note") or None,
                     "구분": "창고 → 공장" if r["xref"] == "wh_plant" else None}
                if e not in out.setdefault(n, []):
                    out[n].append(e)
    except OSError:
        pass
    ctx.cache["id_map"] = out
    return out


def sql_tables(ctx: Context, c: dict) -> dict:
    """명사 → 원장 테이블과 실제 열(ksx_ledger__sql_query에 그대로 쓸 표기). 원장을 못 읽으면 빈 사전."""
    from .ledger import catalog                       # 순환 참조 피함
    try:
        cat = catalog(ctx)
    except Exception:  # noqa: BLE001 — 원장을 못 읽어도 명사 카드는 준다
        return {}
    want = {t.lower() for t in (c.get("physical") or {})} | {c["noun"].split(":")[-1].lower(),
                                                             c["noun"].split(":")[-1].lower() + "ext"}
    tabs = {}
    for full, cols in cat.items():
        sch, t = full.split(".", 1)
        if t.lower() in want:
            tabs[f'{sch}."{t}"'] = cols
    if not tabs:
        return {}
    first = next(iter(tabs))
    out = {"sql_tables": tabs, "sql_example": f'SELECT "{tabs[first][0]}" FROM {first} LIMIT 20 — 식별자는 큰따옴표 PascalCase'}
    try:
        vals = code_values(ctx, c, tabs)
    except Exception:  # noqa: BLE001 — 코드 값은 보조 정보
        vals = {}
    if vals:
        out["code_values"] = vals
    return out


CODE_COL = re.compile(r"(Type|Class|State|Status|Mode|Code|Grade|Kind)$")


def code_sources(ctx: Context) -> dict:
    """S2 코드 매핑 → {표준 코드 그룹: {표준 값: [(시스템, 원천 코드 그룹, 원천 코드, 원천 이름)]}}.
    원천 코드는 그룹마다 뜻이 다르다(MES 알람코드 A101 금형온도 상한 초과 ≠ 표준 재고거래유형 A101 실사 조정(감소)) —
    항상 시스템·그룹과 함께 다룬다."""
    if "code_sources" in ctx.cache:
        return ctx.cache["code_sources"]
    out: dict = {}
    names = source_code_names(ctx)
    path = ctx.path((ctx.mcp or {}).get("code_map", "mapping/impix/s2_plan.yaml"))
    try:
        import yaml
        for m in (yaml.safe_load(open(path, encoding="utf-8")) or {}).get("codes") or []:
            g = out.setdefault(m["ksx_group"], {})
            for src, std in (m.get("map") or {}).items():
                if str(std) == "-":
                    continue
                grp = str(m["group"]).split(":")[0]
                g.setdefault(str(std), []).append((m["system"], grp, str(src), names.get((m["system"], m["group"], str(src)))
                                                   or names.get((m["system"], grp, str(src))) or ""))
    except OSError:
        pass
    ctx.cache["code_sources"] = out
    return out


def code_map(ctx: Context) -> dict:
    """S2 코드 매핑(원천 코드 → KS X 9101 표준 코드) → {표준 코드 그룹: {표준 값: ["MES ALM_CD A101(금형온도 상한 초과)", …]}}.
    질문은 현장 코드(보류 H, 알람 A101)로 오는데 원장에는 S2에서 바꾼 표준 코드(HOLD, EQ-003-01)가 들어 있다."""
    if "code_map" in ctx.cache:
        return ctx.cache["code_map"]
    out = {g: {v: [f"{sy} {gr} {c}" + (f"({nm})" if nm else "") for sy, gr, c, nm in srcs] for v, srcs in vals.items()}
           for g, vals in code_sources(ctx).items()}
    ctx.cache["code_map"] = out
    return out


CONCEPT = re.compile(r'<[^>]*/codelist/([^/>]+)/[^>]*>.*?skos:notation "([^"]+)".*?skos:prefLabel "([^"]+)"@ko(?:.*?skos:definition "([^"]+)"@ko)?')


def code_labels(ctx: Context) -> dict:
    """코드 이름 → {그룹: {코드: 한글 이름}}. 근거는 S2 공통코드 확정본(company_codes.csv, 회사 적용 코드·회사 이름) 하나 —
    D-13 ④(2026-12-05). 확정본에 없는 그룹만 온톨로지 코드 목록(S4 codelist.ttl, SKOS)으로 채운다. 예: EquipmentState DOWN '정지(고장)'."""
    if "code_labels" in ctx.cache:
        return ctx.cache["code_labels"]
    out: dict = {}
    try:
        import csv
        p = ctx.path((ctx.mcp or {}).get("company_codes", f"mapping/{ctx.cfg.ent.lower()}/company_codes.csv"))
        for r in csv.DictReader(open(p, encoding="utf-8")):
            if r.get("apply") == "Y":
                out.setdefault(r["group"], {})[r.get("company_code") or r["code"]] = r.get("company_name") or r.get("name") or ""
    except OSError:
        pass
    company = set(out)
    try:
        import glob
        for f in sorted(glob.glob(ctx.path((ctx.mcp or {}).get("codelist", "ontologies/vocab/*codelist.ttl")))):
            for line in open(f, encoding="utf-8"):                 # 표준(codelist) + 확장(impix_codelist) — 확정본에 없는 그룹만
                m = CONCEPT.search(line)
                if m and m.group(1) not in company:
                    out.setdefault(m.group(1), {})[m.group(2)] = m.group(3)
    except OSError:
        pass
    ctx.cache["code_labels"] = out
    return out


def source_code_names(ctx: Context) -> dict:
    """원천 코드 마스터의 코드명(S1 원천 분석 추출) → {(시스템, 그룹, 코드): 이름}. 예: (MES, EQP_GRP, DCM) '다이캐스팅기'."""
    if "src_code_names" in ctx.cache:
        return ctx.cache["src_code_names"]
    out = {}
    try:
        d = json.load(open(ctx.path((ctx.mcp or {}).get("source_codes") or ""), encoding="utf-8"))   # 회사 S1 추출(원천 코드 이름) — 계획 mcp.source_codes
        for r in (d.get("codes") or {}).get("masters") or []:
            out[(r["system"], r["group"], str(r["code"]))] = r.get("name") or ""
    except (OSError, ValueError):
        pass
    ctx.cache["src_code_names"] = out
    return out


def code_values(ctx: Context, c: dict, tabs: dict, per: int = 30) -> dict:
    """명사의 코드 열 → 원장에 실제로 있는 값(범위 안, RLS) + 온톨로지 코드 이름(SKOS) + 원천 코드 대응.
    예: EquipmentState: ["DOWN 정지(고장) [원천 MES EQP_STAT 3(고장)]", …] — 질문의 '고장'·'보류(H)'를 원장 값으로 잇는다."""
    key = "code_values:" + c["noun"]
    if key in ctx.cache:
        return ctx.cache[key]
    groups = {x["attr"]: x["group"] for x in c.get("codes") or []}
    cmap, labels = code_map(ctx), code_labels(ctx)
    out = {}
    for t, cols in tabs.items():
        want = [k for k in cols if k in groups or (CODE_COL.search(k) and not k.endswith("ID"))]
        if not want:
            continue
        sel = ", ".join(f'(select json_agg(v) from (select distinct "{k}" as v from {t} where "{k}" is not null order by 1 limit {per + 1}) z) as "{k}"'
                        for k in want)
        row = (ledger_rows(ctx, f"select {sel}", timeout_ms=10000) or [{}])[0]
        for k in want:
            vals = row.get(k) or []
            if not vals or not all(isinstance(v, str) for v in vals):
                continue
            g = groups.get(k, k)
            src, lab = cmap.get(g, {}), labels.get(g, {})
            shown = [f"{v} {lab[v]}".strip() if v in lab else v for v in vals[:per]]
            # 원천 코드는 [원천 …]으로 — 조회 값(앞의 표준 값)과 헷갈리지 않게, 시스템·그룹을 붙여 다른 그룹의 같은 코드와 구분
            shown = [f"{t} [원천 {', '.join(src[v])}]" if v in src else t for t, v in zip(shown, vals[:per])]
            out[k] = shown + (["…"] if len(vals) > per else [])
    ctx.cache[key] = out
    return out


# ------------------------------------------------------------------ SPARQL
def vocabulary(ctx: Context) -> set[str]:
    """T-Box(Core·확장·추론)의 클래스·속성 IRI — 어휘 검사."""
    if "vocab" not in ctx.cache:
        terms = set()
        for f in ["ontologies/tbox/ksx9101_core.ttl", *((company(ctx).get("ontology") or {}).get("ext_tbox") or []),
                  "ontologies/inference/inf.ttl"]:
            p = ctx.path(f)
            if not os.path.exists(p):
                continue
            txt = open(p, encoding="utf-8").read()
            pre = dict(re.findall(r"@prefix\s+(\w*):\s*<([^>]+)>", txt))
            pre.setdefault("inf", INF)
            for m in re.finditer(r"^(\w+):([\w.-]+)\s+a\s+(?:owl|rdf|rdfs):", txt, re.M):
                if m.group(1) in pre:
                    terms.add(pre[m.group(1)] + m.group(2))
        ctx.cache["vocab"] = terms
    return ctx.cache["vocab"]


def _expand(q: str) -> tuple[dict, list[str]]:
    """질의의 PREFIX와 쓰인 IRI(접두 이름 포함) 목록."""
    pre = {"ksx": KSX, "inf": INF}
    for m in re.finditer(r"PREFIX\s+(\w*):\s*<([^>]+)>", q, re.I):
        pre[m.group(1)] = m.group(2)
    body = re.sub(r"PREFIX\s+\w*:\s*<[^>]+>", " ", q, flags=re.I)
    body = re.sub(r'"(?:\\.|[^"\\])*"', '""', body)
    iris = re.findall(r"<([^>\s]+)>", body)
    for p_, local in re.findall(r"(?<![\w<])(\w+):([A-Za-z_][\w.-]*)", body):
        if p_ in pre:
            iris.append(pre[p_] + local)
    return pre, iris


def existing_graphs(ctx: Context) -> list[str]:
    if "graphs" not in ctx.cache:
        rows = _select(ctx, "SELECT DISTINCT ?g WHERE { GRAPH ?g { ?s ?p ?o } }", [], [])
        ctx.cache["graphs"] = sorted(r["g"] for r in rows)
    return ctx.cache["graphs"]


def allowed_graphs(ctx: Context) -> list[str]:
    return [g for g in existing_graphs(ctx) if ctx.scope.allow_graph(g)]


def _select(ctx: Context, q: str, default: list[str], named: list[str], timeout=30) -> list[dict]:
    params = [("query", q)] + [("default-graph-uri", g) for g in default] + [("named-graph-uri", g) for g in named]
    req = urllib.request.Request(ctx.cfg.query, data=urllib.parse.urlencode(params).encode(), method="POST",
                                 headers={"Accept": "application/sparql-results+json",
                                          "Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            js = json.load(r)
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:500]
        raise ToolError("invalid_args", f"SPARQL 오류 {e.code}: {msg}") from e
    except urllib.error.URLError as e:
        raise ToolError("unavailable", f"지식 그래프 접속 실패: {e.reason}") from e
    if "boolean" in js:
        return [{"ask": js["boolean"]}]
    return [{k: v["value"] for k, v in b.items()} for b in js["results"]["bindings"]]


def run_scoped(ctx: Context, q: str, timeout=30) -> list[dict]:
    """허용 그래프만 데이터셋으로(기본 그래프 = 허용 그래프 합집합, 이름 그래프 = 허용 그래프)."""
    g = allowed_graphs(ctx)
    return _select(ctx, q, g, g, timeout)


def check_sparql(ctx: Context, query: str, limit: int) -> tuple[str, bool]:
    """검증(12.4): 안전(SELECT·ASK·CONSTRUCT만, 갱신·SERVICE 거부)·권한(지정 그래프가 허용 안)·어휘(T-Box)·LIMIT."""
    q = query.strip()
    bare = re.sub(r'"(?:\\.|[^"\\])*"', '""', re.sub(r"#[^\n]*", " ", q))
    bare_np = re.sub(r"PREFIX\s+\w*:\s*<[^>]+>", " ", bare, flags=re.I)
    bare_np = re.sub(r"<[^>]*>", "<>", bare_np)
    if UPDATE.search(bare_np) and not FORM.search(bare_np.split("{")[0]):
        raise ToolError("write_denied", "읽기 전용 — SELECT·ASK·CONSTRUCT만 허용")
    if re.search(r"\b(INSERT|DELETE)\s+(DATA|WHERE|\{)", bare_np, re.I) or re.search(r"\b(LOAD|CLEAR|DROP)\s", bare_np, re.I):
        raise ToolError("write_denied", "읽기 전용 — 갱신 질의 거부")
    if not FORM.search(bare_np):
        raise ToolError("invalid_args", "SELECT·ASK·CONSTRUCT 질의만")
    if re.search(r"\bSERVICE\b", bare_np, re.I):
        raise ToolError("scope_denied", "SERVICE(외부 엔드포인트) 거부")
    named = re.findall(r"\b(?:GRAPH|FROM\s+NAMED|FROM)\s*<([^>]+)>", re.sub(r'"(?:\\.|[^"\\])*"', '""', q), re.I)
    denied = [g for g in named if not ctx.scope.allow_graph(g)]
    if denied:
        raise ToolError("scope_denied", "허용 범위 밖 그래프", graphs=denied, scope=ctx.scope.describe())
    q = re.sub(r"\bFROM\s+(NAMED\s+)?<[^>]+>", " ", q, flags=re.I)        # 데이터셋은 도구가 정한다
    _, iris = _expand(q)
    voc = vocabulary(ctx)
    unknown = sorted({i for i in iris if (i.startswith(KSX) or i.startswith(INF) or "/ext/" in i and i.startswith("https://ontology."))
                      and i not in voc})
    if unknown:
        import difflib
        names = sorted({v.rsplit("/", 1)[-1] for v in voc})
        raise ToolError("invalid_args", "온톨로지에 없는 클래스·속성", unknown=unknown,
                        suggest={u: difflib.get_close_matches(u.rsplit("/", 1)[-1], names, n=3, cutoff=0.6) for u in unknown})
    has_select = bool(re.search(r"\bSELECT\b", bare_np, re.I))
    if has_select:
        m = re.search(r"\bLIMIT\s+(\d+)\s*(OFFSET\s+\d+\s*)?$", q.strip(), re.I)
        if not m:
            return q + f"\nLIMIT {limit + 1}", True
        if int(m.group(1)) > limit:                                   # 모델이 쓴 LIMIT도 상한(1,000) 안으로
            qs = q.strip()
            q = qs[: m.start(1)] + str(limit + 1) + qs[m.end(1):]
    return q, has_select


def fix_prefixes(q: str, ext: dict | None = None) -> str:
    """알려진 접두어(ksx·inf·기본 ':'·회사 확장)는 이 온톨로지의 IRI로 — 선언이 없거나 다른 IRI(예: example.com)면 바로잡는다."""
    KNOWN_PREFIX = {**globals()["KNOWN_PREFIX"], **(ext or {})}
    body = re.sub(r"PREFIX\s+(\w*):\s*<[^>]+>\s*", lambda m: "" if m.group(1) in KNOWN_PREFIX else m.group(0), q, flags=re.I)
    used = {m.group(1) for m in re.finditer(r"(?<![\w<\"?$])(\w*):[A-Za-z_]", re.sub(r'"(?:\\.|[^"\\])*"|<[^>]*>', " ", body))}
    head = "".join(f"PREFIX {p}: <{iri}>\n" for p, iri in KNOWN_PREFIX.items() if p in used and p != "ksx")
    return head + body


def sparql_query(ctx: Context, query: str, limit: int = DEFAULT_LIMIT) -> dict:
    limit = max(1, min(int(limit), MAX_LIMIT))
    q, sel = check_sparql(ctx, fix_prefixes(query, ext_prefixes(ctx)), limit)
    if not re.search(r"^\s*PREFIX\s+ksx:", q, re.I | re.M):
        q = PREFIXES + q
    rows = run_scoped(ctx, q)
    iris = sorted({v for r in rows for v in r.values() if isinstance(v, str) and v.startswith(ctx.cfg.data_ns)})[:50]
    return result(rows[:limit], {"store": "지식 그래프(Fuseki)", "query": q, "graphs": len(allowed_graphs(ctx)),
                                 "iris": iris, "checks": ["안전(읽기 전용)", "권한(허용 그래프)", "어휘(T-Box)", "LIMIT·30초"]},
                  ctx.scope.describe(), sel and len(rows) > limit)


# ------------------------------------------------------------------ 추론 결과(계보·영향 수주)
def lot_iri(ctx: Context, lot: str) -> str:
    return f"{ctx.cfg.data_ns}{ctx.cfg.ent}/Lot/{urllib.parse.quote(lot, safe='')}"


def _lit(s: str) -> str:
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def get_lot_genealogy(ctx: Context, lotID: str, direction: str = "up", depth: int = 5) -> dict:
    if direction not in ("up", "down", "both"):
        raise ToolError("invalid_args", "direction은 up·down·both")
    depth = max(1, min(int(depth), 10))
    seen, frontier, rows = {lotID}, {lotID: 0}, []
    dirs = ["up", "down"] if direction == "both" else [direction]
    for d in dirs:
        frontier, level = [lotID], 0
        while frontier and level < depth:
            level += 1
            vals = " ".join(_lit(x) for x in frontier)
            hop = "?a inf:consumedLot ?b" if d == "up" else "?b inf:consumedLot ?a"
            q = PREFIXES + f"""SELECT DISTINCT ?from ?lot ?item ?g WHERE {{
  VALUES ?from {{ {vals} }}
  ?a ksx:lotID ?from . {hop} .
  GRAPH ?g {{ ?b a ksx:Lot ; ksx:lotID ?lot . }}
  OPTIONAL {{ ?b ksx:refItem ?i . ?i ksx:itemID ?item }}
}}"""
            nxt = []
            for r in run_scoped(ctx, q):
                if r["lot"] in seen:
                    continue
                seen.add(r["lot"])
                nxt.append(r["lot"])
                rows.append({"lotID": r["lot"], "itemID": r.get("item"), "direction": d, "level": level, "from": r["from"],
                             "graph": r["g"].split("/graph/", 1)[-1]})
            frontier = nxt
    return result(rows, {"store": "지식 그래프 — 추론 R-001(inf:consumedLot, S7)", "rule": "R-001",
                         "rule_query": "ontologies/rules/R-001_lot_genealogy.rq", "start": lot_iri(ctx, lotID),
                         "note": "허용 범위 밖 공장의 LOT은 나오지 않는다(공장을 넘는 계보는 그 공장 권한이 있어야)"},
                  ctx.scope.describe(), False)


def find_affected_orders(ctx: Context, lotID: str | None = None, productionPerformanceID: str | None = None) -> dict:
    if not (lotID or productionPerformanceID):
        raise ToolError("invalid_args", "lotID 또는 productionPerformanceID")
    if productionPerformanceID:
        start = f"?pp ksx:productionPerformanceID {_lit(productionPerformanceID)} ."
    else:
        start = f"?l ksx:lotID {_lit(lotID)} . ?pp ksx:refLot ?l ."
    q = PREFIXES + f"""SELECT DISTINCT ?so ?sdn ?sol ?seq ?cust ?pp WHERE {{
  {start}
  ?pp inf:affectedSalesOrder ?so .
  ?so ksx:salesDocumentNumber ?sdn .
  OPTIONAL {{ ?so ksx:refCustomer ?c . ?c ksx:customerID ?cust }}
  OPTIONAL {{ ?pp inf:affectedSalesOrderLine ?sol . ?sol ksx:lineOf ?so ; ksx:salesDocumentSequence ?seq }}
}} ORDER BY ?sdn ?seq"""
    rows = [{"salesDocumentNumber": r["sdn"], "salesDocumentSequence": r.get("seq"), "customerID": r.get("cust"),
             "salesOrder": r["so"], "productionPerformance": r["pp"]} for r in run_scoped(ctx, q)]
    return result(rows, {"store": "지식 그래프 — 추론 R-010(inf:affectedSalesOrder, S7)", "rule": "R-010",
                         "rule_query": "ontologies/rules/R-010_affected_sales_order.rq",
                         "iris": sorted({r["salesOrder"] for r in rows})}, ctx.scope.describe(), False)


def explain_inference(ctx: Context, subject: str, predicate: str | None = None) -> dict:
    """추론 사실(주어[, 술어])이 어느 규칙 그래프에서 왔는지 + 규칙 질의 머리말 + 실행 기록."""
    pfilter = f"FILTER(?p = <{predicate}>)" if predicate else ""
    q = (f"SELECT DISTINCT ?g ?p ?o WHERE {{ GRAPH ?g {{ <{subject}> ?p ?o }} "
         f'FILTER(STRSTARTS(STR(?g), "{ctx.cfg.data_ns}graph/inferred/")) {pfilter} }} LIMIT 200')
    if not subject.startswith("http"):
        raise ToolError("invalid_args", "subject는 IRI")
    facts = run_scoped(ctx, q)
    if not facts:
        raise ToolError("not_found", "허용 범위 안에 이 주어의 추론 사실이 없음", subject=subject)
    rules = {}
    for f in facts:
        rid = f["g"].rstrip("/").rsplit("/", 1)[-1]
        rules.setdefault(rid, []).append(f)
    rows = []
    for rid, fs in sorted(rules.items()):
        path = sorted(glob.glob(ctx.path(f"ontologies/rules/{rid}_*.rq")))
        head = ""
        if path:
            head = "\n".join(x[2:].strip() for x in open(path[0], encoding="utf-8").read().splitlines() if x.startswith("#"))
        run = []
        try:
            g = fs[0]["g"].replace("'", "''")
            run = ledger_rows(ctx, "select rule_id, run_id, version, rule_file, triples, seconds, to_char(logged_at, 'YYYY-MM-DD HH24:MI') as at "
                                   f"from audit.rule_run where rule_id = '{rid}' and graph = '{g}' order by logged_at desc limit 1")
        except DbError:
            run = []
        rows.append({"rule_id": rid, "facts": [{"predicate": f["p"], "object": f["o"]} for f in fs[:20]], "n": len(fs),
                     "graph": fs[0]["g"], "rule_query": os.path.relpath(path[0], ctx.repo) if path else None,
                     "explanation": head, "last_run": run[0] if run else None, "basis": rule_basis(ctx, rid)})
    cite = [f"{b['doc_id']} v{b['version']} {b['clause']}절 {b['clause_title']}" for r in rows for b in r["basis"] if b.get("doc_id")]
    return result(rows, {"store": "지식 그래프 — 추론 그래프 graph/inferred/{범위}/{규칙 ID}(S7)", "subject": subject,
                         "rules": sorted(rules), "basis": cite or None}, ctx.scope.describe(), False)


EVENT_FIELDS = {"onLot": "lot", "onEquipment": "equipment", "onParameter": "parameter", "onOperation": "operation",
                "onProductionOrder": "production_order", "onSalesOrderLine": "sales_order_line", "transaction": "transaction",
                "lot": "lot", "operation": "operation", "performance": "production_performance",
                "onItem": "item", "onWarehouse": "warehouse"}
EVENT_LINKS = {   # 결정 #103: 사건 사이 연결(규칙이 이은 것) — 관계 → (이 사건 쪽 이름, 연결 규칙)
    "upstreamEvent": "upstream",      # 결과 → 원인 후보(R-023, R-102)
    "outcomeEvent": "outcome",        # 납기 리스크 → 실제 납기 지연(R-101)
}
EVENT_FIELD_NOTES = {   # 결정 #97: 결과 값의 뜻 — '납기 경과'는 실제 출하 지연이 아니다(모델이 '지연'을 납기 지연의 근거로 썼다)
    "dueStatus": "납기 경과 = 기준일에 요청 납기가 이미 지남(출하했는지와 무관 — 실제로 늦게 출하했는지는 출하 기록으로 본다) · 임박 = 납기가 아직 남음",
    "daysToDue": "납기 − 기준일(일), 음수는 지난 일수",
}
STOCKOUT_FIELD_NOTES = {   # 결정 #104: 품절 사건의 수치 — 재고가 왜 0이 됐는지(들어온 양 < 나간 양)의 근거
    "inflowPerDay": "품절 시작일까지 직전 windowDays일의 제품입고 일평균(입고 기록이 있는 날 기준)",
    "baselineInflowPerDay": "그 앞 평소 기간의 제품입고 일평균 — inflowPerDay와 비교하면 입고가 얼마나 줄었는지",
    "outflowPerDay": "직전 windowDays일의 출하 일평균(반품 제외)",
    "delayDays": "실제 납기 지연(R-101): 완납일 − 요청 납기(달력 일수)",
}
LINK_NOTES = {   # 결정 #103: 연결의 뜻(원인을 확정하지 않는다 — 원칙 B7)
    "upstream": "원인 후보 사건(규칙과 근거 조항으로 이은 추론, 확정된 원인 아님) — 고리마다 근거를 밝힌다",
    "downstream": "이 사건을 원인 후보로 둔 결과 쪽 사건",
    "outcome": "납기 리스크가 실제 납기 지연으로 이어진 사건(같은 수주라인)",
    "recordedDefect": "스펙아웃 LOT에 실제로 기록된 불량(생산실적불량유형) — 기록된 사실",
    "chain": "대상(subject)에서 연결을 따라 닿은 사건 — relation(원인 쪽/결과 쪽)·depth(단계)·via(바로 앞 사건)",
}
RULE_ID = re.compile(r"^R-\d{3}$")


def _short(ctx: Context, v: str) -> str:
    """데이터 IRI → 식별자(마지막 경로, 디코딩). 리터럴은 그대로."""
    if isinstance(v, str) and v.startswith(ctx.cfg.data_ns):
        parts = urllib.parse.unquote(v[len(ctx.cfg.data_ns):].rstrip("/")).split("/")
        # 결정 #103: 수주라인처럼 상위 식별자 아래 순번인 노드(…/SalesOrder/SO…/line/1)는 마지막 경로('1')만으로는 무엇인지
        #   모른다 — '상위-순번'(SO…-1)으로. 단순 노드(…/Lot/E…)는 마지막 경로 그대로.
        if len(parts) >= 5 and parts[-2] == "line":
            return f"{parts[-3]}-{parts[-1]}"
        return parts[-1]
    return v


def _event_ref(ko: str, d: dict) -> str:
    """사건을 사람이 읽는 이름으로(종류: 대상) — 연결된 사건을 가리킬 때 쓴다."""
    one = lambda v: sorted(v)[0] if isinstance(v, (set, list)) else v
    for k in ("sales_order_line", "lot", "production_order", "equipment"):
        if d.get(k):
            return f"{ko}: {one(d[k])}"
    if d.get("item"):
        return f"{ko}: {one(d['item'])}" + (f" {one(d['startDate'])}~" if d.get("startDate") else "")
    return ko


def find_inferred_events(ctx: Context, rule: str | None = None, kind: str | None = None, subject: str | None = None,
                         limit: int = 100) -> dict:
    """S7 추론 사건 목록 — 규칙(R-020 …)·사건 종류로, 대상(LOT·설비·파라미터·거래·생산지시·수주·품목)과 근거 SOP 조항을 함께(결정 #69, 원칙 D3).
    explain_inference는 대상을 미리 알아야 쓰는데, 진단 질문은 대상을 찾는 것이 질문이라 추론이 쓰이지 않았다(2단계 Q-SC02-23 5종 모두 SQL).
    결정 #103: 사건 사이 연결(원인 후보 upstream·결과 downstream·outcome)과 기록된 불량을 함께 돌려주고, subject를 주면 그 대상의
    사건에서 연결을 따라 원인 쪽·결과 쪽으로 닿은 사건까지 단계(depth)와 함께 낸다 — 근본 원인까지 거슬러 오르게(원칙 B7)."""
    if rule and not RULE_ID.match(rule):
        raise ToolError("invalid_args", "rule은 R-020 같은 규칙 ID", allowed=sorted({r for _, r in event_kinds(ctx).values()}))
    EVENT_KINDS = event_kinds(ctx)
    kinds = dict(EVENT_KINDS)
    if kind:
        hit = [k for k, (ko, _) in EVENT_KINDS.items() if kind in (k, ko) or kind in ko]
        if not hit:
            raise ToolError("invalid_args", "사건 종류가 없음", allowed=[f"{k}({ko}, {r})" for k, (ko, r) in EVENT_KINDS.items()])
        kinds = {k: EVENT_KINDS[k] for k in hit}
    if rule:
        kinds = {k: v for k, v in kinds.items() if v[1] == rule}
        if not kinds:
            raise ToolError("not_found", f"{rule}은 사건을 만드는 규칙이 아님", allowed=[f"{r}({ko})" for ko, r in EVENT_KINDS.values()])
    limit = max(1, min(int(limit or 100), MAX_LIMIT))
    # 연결을 따르려면 다른 종류의 사건도 읽어야 한다 — 종류·규칙 조건은 출발 사건에만 건다. 사건의 종류와 속성은
    # 다른 규칙 그래프에 있을 수 있다(R-023이 R-022 사건에 upstreamEvent를 붙인다) — 그래프를 따로 맞춘다.
    types = " ".join(f"<{INF}{k}>" for k in EVENT_KINDS)
    inf_g = f'"{ctx.cfg.data_ns}graph/inferred/"'
    q = (f"SELECT ?e ?t ?p ?o WHERE {{ GRAPH ?g {{ ?e a ?t }} VALUES ?t {{ {types} }} GRAPH ?g2 {{ ?e ?p ?o }} "
         f"FILTER(STRSTARTS(STR(?g), {inf_g}) && STRSTARTS(STR(?g2), {inf_g})) }} LIMIT 40000")
    facts = run_scoped(ctx, q, timeout=60)
    ev: dict[str, dict] = {}
    causes: dict[str, list[str]] = {}
    links: dict[str, dict[str, set]] = {}
    defects: dict[str, list[str]] = {}
    for f in facts:
        e = ev.setdefault(f["e"], {"kind": f["t"].rsplit("/", 1)[-1]})
        p = f["p"].rsplit("/", 1)[-1].rsplit("#", 1)[-1]
        if p in ("type", "ruleId"):
            continue
        if p == "cause":
            causes.setdefault(f["e"], []).append(f["o"])
            continue
        if p in EVENT_LINKS:
            links.setdefault(f["e"], {}).setdefault(EVENT_LINKS[p], set()).add(f["o"])
            continue
        if p == "recordedDefect":
            defects.setdefault(f["e"], []).append(f["o"])
            continue
        e.setdefault(EVENT_FIELDS.get(p, p), set()).add(_short(ctx, f["o"]))
    if causes:                                           # 납기 리스크의 원인(생산실적·LOT·공정·불량률)
        ids = sorted({c for cs in causes.values() for c in cs})[:500]
        vals = " ".join(f"<{c}>" for c in ids if c.startswith("http"))
        if vals:
            cq = (f"SELECT ?c ?p ?o WHERE {{ GRAPH ?g {{ ?c ?p ?o }} VALUES ?c {{ {vals} }} "
                  f'FILTER(STRSTARTS(STR(?g), "{ctx.cfg.data_ns}graph/inferred/")) }}')
            cf: dict[str, dict] = {}
            for f in run_scoped(ctx, cq, timeout=60):
                p = f["p"].rsplit("/", 1)[-1].rsplit("#", 1)[-1]
                if p != "type":
                    cf.setdefault(f["c"], {})[EVENT_FIELDS.get(p, p)] = _short(ctx, f["o"])
            for e, cs in causes.items():
                if e in ev:
                    ev[e]["causes"] = [cf[c] for c in cs if c in cf]
    if defects:                                          # 기록된 불량(원천 생산실적불량유형) — 코드·수량
        vals = " ".join(f"<{c}>" for c in sorted({c for cs in defects.values() for c in cs})[:500] if c.startswith("http"))
        dq = (f"SELECT ?c ?p ?o WHERE {{ VALUES ?c {{ {vals} }} "
              f"VALUES ?p {{ <{KSX}defectTypeCode> <{KSX}defectTypeDetailCode> <{KSX}defectTypeQuantity> "
              f"<{KSX}operationID> <{KSX}productionPerformanceID> }} ?c ?p ?o }}") if vals else ""
        df: dict[str, dict] = {}
        dn = {"defectTypeCode": "defect_type", "defectTypeDetailCode": "defect_detail", "defectTypeQuantity": "quantity",
              "operationID": "operation", "productionPerformanceID": "production_performance"}
        for f in (run_scoped(ctx, dq, timeout=60) if dq else []):
            df.setdefault(f["c"], {})[dn[f["p"].rsplit("/", 1)[-1]]] = str(_short(ctx, f["o"])).rsplit("/", 1)[-1]
        for e, cs in defects.items():
            if e in ev:
                ev[e]["recorded_defects"] = sorted((df.get(c) or {"record": _short(ctx, c)} for c in cs),
                                                   key=lambda x: json.dumps(x, ensure_ascii=False, sort_keys=True))
    ev = {e: d for e, d in ev.items() if d["kind"] in EVENT_KINDS}
    refs = {e: _event_ref(EVENT_KINDS[d["kind"]][0], d) for e, d in ev.items()}
    down: dict[str, set] = {}
    for e, ls in links.items():
        for u in ls.get("upstream", ()):
            down.setdefault(u, set()).add(e)
    up_of = lambda e: (links.get(e, {}).get("upstream", set())
                       | {r for r, ls in links.items() if e in ls.get("outcome", ())})        # 리스크 → 지연: 지연 쪽에서 리스크는 앞선 사건
    down_of = lambda e: down.get(e, set()) | links.get(e, {}).get("outcome", set())

    def row_of(e: str) -> dict:
        d = dict(ev[e])
        ko, rid = EVENT_KINDS[d.pop("kind")]
        row = {"rule_id": rid, "event": ko}
        for k, v in sorted(d.items()):
            row[k] = v if k in ("causes", "recorded_defects") else (sorted(v)[0] if len(v) == 1 else sorted(v))
        for name, ids in (("upstream", links.get(e, {}).get("upstream", set())), ("downstream", down.get(e, set())),
                          ("outcome", links.get(e, {}).get("outcome", set()))):
            got = sorted(refs[i] for i in ids if i in refs)
            if got:
                row[name] = got
        return row

    def matches(e: str, row: dict) -> bool:
        return any(subject == x or (isinstance(x, str) and x.startswith((subject + "_", subject + "-")))
                   for k, val in row.items() if k not in ("upstream", "downstream", "outcome")
                   for x in (val if isinstance(val, list) else [val]) if isinstance(x, str))

    seeds = [e for e, d in ev.items() if d["kind"] in kinds]
    rows, seen = [], set()
    for e in seeds:
        r = row_of(e)
        if subject and not matches(e, r):
            continue
        rows.append(r)
        seen.add(e)
    chained = []
    if subject and seen:                                 # 결정 #103: 대상 사건에서 원인 쪽·결과 쪽으로 따로 따라간다(형제 사건으로 번지지 않게)
        start = sorted(seen)
        for relation, step in (("원인 쪽", up_of), ("결과 쪽", down_of)):
            frontier, depth, visited = list(start), 0, set(start)
            while frontier and depth < 6:
                depth += 1
                nxt = []
                for e in frontier:
                    for n in sorted(step(e)):
                        if n in ev and n not in visited:
                            visited.add(n)
                            nxt.append(n)
                            if n not in seen:
                                r = row_of(n)
                                r["chain"] = {"relation": relation, "depth": depth, "via": refs.get(e)}
                                chained.append(r)
                                seen.add(n)
                frontier = nxt
    rows.sort(key=lambda r: (r["rule_id"], json.dumps(r, ensure_ascii=False, sort_keys=True, default=str)))
    rows = rows + chained
    truncated = len(rows) > limit
    used = sorted({r["rule_id"] for r in rows}) or sorted({r for _, r in kinds.values()})
    basis = {rid: [f"{b['doc_id']} v{b['version']} {b['clause']}절 {b['clause_title']}" for b in rule_basis(ctx, rid) if b.get("doc_id")]
             for rid in used}
    linked = any(k in r for r in rows for k in ("upstream", "downstream", "outcome", "recorded_defects", "chain"))
    if linked:                                           # 연결을 만든 규칙의 근거도(R-023 — 사건을 만들지 않는 연결 규칙)
        for rid, srcs in ((company(ctx).get("events") or {}).get("link_rules") or {}).items():   # 회사 값 events.link_rules
            if any("upstream" in r and r["rule_id"] in srcs for r in rows):
                basis[rid] = [f"{b['doc_id']} v{b['version']} {b['clause']}절 {b['clause_title']}" for b in rule_basis(ctx, rid) if b.get("doc_id")]
    names = {r: ko for ko, r in EVENT_KINDS.values()}
    used_kinds = {k for k, (_, r) in EVENT_KINDS.items() if r in used}   # 결과 값 안내는 사건 종류(inf: 어휘)로
    return result(rows[:limit], {"store": "지식 그래프 — 추론 그래프 graph/inferred/{범위}/{규칙 ID}(S7)",
                                 "rules": {rid: names[rid] for rid in used},
                                 "counts": {rid: sum(r["rule_id"] == rid for r in rows) for rid in used},
                                 "basis": basis,
                                 "note": "추론 사건은 기록된 사실을 규칙(SOP 기준)으로 이은 추론한 사실이다 — 답에 규칙과 근거 조항을 함께 밝힌다",
                                 **({"fields": {**(EVENT_FIELD_NOTES if "OTDRiskEvent" in used_kinds else {}),
                                                **(STOCKOUT_FIELD_NOTES if {"LateDeliveryEvent", "StockoutEvent"} & used_kinds else {})}}
                                    if {"R-100", "R-101", "R-102"} & set(used) else {}),
                                 **({"links": LINK_NOTES} if linked else {})},
                  ctx.scope.describe(), truncated)


def rule_basis(ctx: Context, rid: str) -> list[dict]:
    """규칙 → 근거 조항(2026-12-04): ontologies/rules/basis.yaml의 산업 표준 매뉴얼 번호·절을 기업 현행 매뉴얼의 조항으로 찾아
    본문을 붙인다. 표준 대응과 절 대응(형식이 다른 보유 문서)은 연결표 sop_links.yaml에 있다(2026-12-05 — 매뉴얼은 업무 말로만)."""
    if "sop_index" not in ctx.cache:
        import yaml as _y
        try:
            basis = _y.safe_load(open(ctx.path("ontologies/rules/basis.yaml"), encoding="utf-8")) or {}
        except OSError:
            basis = {}
        comp = ctx.path((ctx.mcp or {}).get("sop_company", f"mapping/{ctx.cfg.ent.lower()}"))
        try:
            links = (_y.safe_load(open(os.path.join(comp, "sop_links.yaml"), encoding="utf-8")) or {}).get("docs") or {}
        except OSError:
            links = {}
        vals, docs = {}, {}
        for f in sorted(glob.glob(os.path.join(comp, "sop", "*.md"))):
            t = open(f, encoding="utf-8").read()
            if not t.startswith("---\n"):
                continue
            end = t.index("\n---\n", 4)
            m = _y.safe_load(t[4:end]) or {}
            ln = links.get(m.get("doc_id")) or {}
            sid = m.get("standard") or ln.get("standard")
            if sid and m.get("status") == "현행":
                secs = {}
                for sm in re.finditer(r"^## (\d+)\. ([^\n]+)\n(.*?)(?=^## |\Z)", t[end + 5:], re.M | re.S):
                    secs[sm.group(1)] = (sm.group(2).strip(), sm.group(3).strip())
                docs[sid] = {"doc_id": m["doc_id"], "version": m.get("version"), "title": m.get("title"), "secs": secs}
                vals[sid] = {"clauses": ln.get("clauses") or {}}
        ctx.cache["sop_index"] = (basis, vals, docs)
    basis, vals, docs = ctx.cache["sop_index"]
    out = []
    for b in basis.get(rid) or []:
        sid, sec = b["standard"], str(b["section"])
        d = docs.get(sid)
        clause = str(((vals.get(sid) or {}).get("clauses") or {}).get(sec, sec))
        e = {"standard": sid, "standard_section": sec}
        if d and clause in d["secs"]:
            e.update({"doc_id": d["doc_id"], "version": d["version"], "title": d["title"], "clause": clause,
                      "clause_title": d["secs"][clause][0], "text": d["secs"][clause][1][:900]})
        else:
            e["note"] = "기업 SOP에 이 원본의 현행 문서·조항이 없음(S1 SOP 적용 현황 확인)"
        out.append(e)
    return out


# ------------------------------------------------------------------ 속성 그래프 경로(AGE)
def _agval(text: str):
    """agtype 출력 문자열 → 파이썬 값(형 표기 ::vertex·::numeric 등 제거)."""
    t = re.sub(r"::(vertex|edge|path|numeric|float|integer)\b", "", text)
    try:
        return json.loads(t)
    except ValueError:
        return t


def _age(ctx: Context, cypher: str, cols: list[str]) -> list[dict]:
    """조회 계정 세션으로 cypher 실행. agtype → text는 출력 함수(format '%s')로 읽는다(S8 age_dump와 같음)."""
    g = ctx.mcp.get("age_graph", "ksx_graph")
    decl = ", ".join(f"{c} agtype" for c in cols)
    arr = ", ".join(f"format('%s', {c})" for c in cols)
    sql = f"select json_build_array({arr})::text as j from cypher('{g}', $q$ {cypher} $q$) as ({decl})"
    try:
        rows = ledger_rows(ctx, sql, extra="set local search_path = ag_catalog, \"$user\", public;\n")
    except DbError as e:
        raise db_error(e)
    return [dict(zip(cols, (_agval(v) for v in json.loads(r["j"])))) for r in rows]


def graph_path(ctx: Context, start: dict, rel: list[str], direction: str = "out", max_hops: int = 3,
               target_label: str | None = None) -> dict:
    """시작 노드(라벨 + 식별 속성)에서 rel 관계를 따라 max_hops까지. 경로의 모든 노드가 허용 범위 안일 때만 지나간다.
    결과는 도달한 노드 중 target_label(기본: 시작 라벨) — 각 노드의 최단 단계·경유 관계."""
    if direction not in ("out", "in", "both"):
        raise ToolError("invalid_args", "direction은 out·in·both")
    if not isinstance(start, dict) or "label" not in start or len(start) < 2:
        raise ToolError("invalid_args", "start = {label, 식별 속성: 값}")
    hops = max(1, min(int(max_hops), 6))
    lab = re.sub(r"\W", "", str(start["label"]))
    rels = [re.sub(r"\W", "", r) for r in rel or []]
    if not rels:
        raise ToolError("invalid_args", "rel 관계 이름 하나 이상")
    keys = set(ctx.scope.keys)
    props = {k: v for k, v in start.items() if k != "label"}
    esc = lambda v: "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"   # noqa: E731
    cond = " AND ".join(f"s.{re.sub(r'[^A-Za-z0-9_]', '', k)} = {esc(v)}" for k, v in props.items())
    first = _age(ctx, f"MATCH (s:{lab}) WHERE {cond} RETURN id(s), s.graph", ["id", "g"])
    first = [r for r in first if r["g"] in keys]
    if not first:
        return result([], {"store": "속성 그래프(AGE ksx_graph)", "start": start, "note": "시작 노드가 없거나 허용 범위 밖"},
                      ctx.scope.describe(), False)
    seen = {r["id"]: 0 for r in first}
    frontier, found = [r["id"] for r in first], {}
    want = re.sub(r"\W", "", target_label or lab)
    for level in range(1, hops + 1):
        if not frontier:
            break
        ids = ", ".join(str(int(i)) for i in frontier)
        nxt = []
        for r in rels:
            pats = {"out": [f"(a)-[:{r}]->(b)"], "in": [f"(a)<-[:{r}]-(b)"], "both": [f"(a)-[:{r}]->(b)", f"(a)<-[:{r}]-(b)"]}[direction]
            for pat in pats:
                got = _age(ctx, f"MATCH {pat} WHERE id(a) IN [{ids}] RETURN id(b), label(b), b.graph, properties(b)",
                           ["id", "l", "g", "p"])
                for x in got:
                    if x["g"] not in keys or x["id"] in seen:
                        continue
                    seen[x["id"]] = level
                    nxt.append(x["id"])
                    if x["l"] == want:
                        p = x["p"] or {}
                        found[x["id"]] = {"label": x["l"], "level": level, "via": r, "graph": x["g"],
                                          **{k: v for k, v in p.items() if not k.startswith("iri") and not isinstance(v, (dict, list))}}
        frontier = nxt
    rows = sorted(found.values(), key=lambda r: (r["level"], json.dumps(r, ensure_ascii=False, sort_keys=True)))
    return result(rows, {"store": "속성 그래프(AGE ksx_graph, S8 — 지식 그래프의 탐색용 파생본)", "start": start, "rel": rels,
                         "direction": direction, "max_hops": hops, "scope_keys": sorted(keys)},
                  ctx.scope.describe(), False)


def trace_lot(ctx: Context, lotID: str, depth: int = 3, events: bool = True) -> dict:
    """LOT 추적 묶음(S9 ⑧, 결정 #144) — LOT 하나에 대해 수량·출고(lot_quantity), 계보 위·아래(R-001), 영향 수주(R-010),
    추론 사건(그 LOT과 아래 계보 LOT, 원인·결과 연결 포함)을 한 번에. 추적 질문이 도구 4~7단계를 거치던 것을 한 단계로 줄인다.
    새 질의를 만들지 않고 기존 도구를 같은 범위(ctx)로 부른다 — 각 부분의 근거·오류는 provenance.parts에. 행은 part 열로 나눈다."""
    from . import ledger
    depth = max(1, min(int(depth), 5))
    rows, parts, trunc, errs = [], {}, False, {}

    def take(part: str, fn, **kw):
        nonlocal trunc
        try:
            out = fn(ctx, **kw)
        except ToolError as e:
            parts[part] = {"error": e.as_dict()["error"]}
            errs[part] = e
            return []
        got = out.get("rows") or []
        trunc = trunc or bool(out.get("truncated"))
        parts[part] = {"rows": len(got), "provenance": {k: v for k, v in (out.get("provenance") or {}).items() if k != "sql"}}
        rows.extend({"part": part, **r} for r in got)
        return got
    take("lot", ledger.lot_quantity, lotID=lotID)
    gen = take("genealogy", get_lot_genealogy, lotID=lotID, direction="both", depth=depth)
    take("affected_orders", find_affected_orders, lotID=lotID)
    if events:
        take("events", find_inferred_events, subject=lotID, limit=30)
        down = [r["lotID"] for r in gen if r.get("direction") == "down"][:5]
        for d in down:                                      # 아래 계보(완제품 쪽) LOT의 수량·출고와 사건 — 영향·클레임 추적
            take(f"lot:{d}", ledger.lot_quantity, lotID=d)
            take(f"events:{d}", find_inferred_events, subject=d, limit=20)
    if not rows and "lot" in errs:                       # 시작 LOT부터 없거나 범위 밖 — 빈 묶음이 아니라 그 오류를 그대로(없음과 실패를 가르게)
        raise errs["lot"]
    return result(rows, {"store": "묶음 — lot_quantity · get_lot_genealogy(both) · find_affected_orders · find_inferred_events",
                         "lot": lotID, "parts": parts,
                         "note": "부분마다 원래 도구와 같은 범위·근거. 허용 범위 밖 공장의 LOT·사건은 나오지 않는다(없거나 권한 밖)"},
                  ctx.scope.describe(), trunc)


TOOLS = {"get_noun_card": get_noun_card, "sparql_query": sparql_query, "get_lot_genealogy": get_lot_genealogy,
         "find_affected_orders": find_affected_orders, "explain_inference": explain_inference, "graph_path": graph_path,
         "find_inferred_events": find_inferred_events, "trace_lot": trace_lot}

from .ground import ground_question  # noqa: E402 — 질문 연결(결정 #75 P1): 해석 단계 전용(모델 도구 목록에서 뺌, x-internal)
TOOLS["ground_question"] = ground_question
