"""질문 연결(grounding) — 구축한 온톨로지 자산 전체로 질문을 부분 그래프로(결정 #75, 설계 v2 P1, 원칙 H2).

  A1 개체 연결   질문의 ID·이름·코드 이름 → 원장 개체(속성 그래프 노드)
                 · ID 모양 낱말 → 기준정보 노드의 식별 속성
                 · 낱말 ⊂ 개체 이름(설비명·공정명·품목명 …)
                 · 낱말 ⊂ 코드 이름(회사 코드·원천 코드 이름 — 예: '다이캐스팅' ⊂ MES 설비군 DCM '다이캐스팅기' → 표준 CST-DCM)
                   → 그 코드를 가진 개체(설비 분류 CST-DCM → DCM-01~04)
  A2 관계 확장   개체에서 KS X 9101 관계(속성 그래프 간선)를 따라감 — 연결 명사(공정설비·라우팅 라인처럼 식별이 둘 이상인
                 명사)는 한 번 더 건너 양끝 기준정보까지(설비 → 공정설비 → 공정). 거래·측정 명사는 노드 대신 건수만
  A3 SOP 연결    연결표(sop_links)의 문서 ↔ 개체·명사, 문서 제목 낱말 — 문서가 가리키는 개체도 A1에 더한다
  A4 추론·정제   S7 추론 사건(연결된 개체를 대상으로 하는 사건 + 사건 이름이 질문 말과 맞는 규칙), S3 정제 결정
                 (연결된 명사의 규칙 중 발견·결정 글이 연결된 개체 ID나 질문 말과 맞는 것)

지식은 줄글 규칙이 아니라 해석된 결과(개체·관계·출처)로 준다(원칙 H3). 평가 질문·기대 답은 재료로 쓰지 않는다(H4) —
연결은 개체·관계·용어 단위로만 한다. 그래프·원장이 없으면 그 부분만 건너뛰고(notes) 나머지로 연결한다.
"""
from __future__ import annotations

import glob
import json
import re

from .core import Context, result

PARTICLE = re.compile(r"(은|는|이|가|을|를|의|에|에서|으로|로|와|과|도|만|별|중|인데|이고|이며|된|한|하는|되는|했던|였던|까지|부터|마다|보다|처럼)$")
IDTOK = re.compile(r"\b[A-Z][A-Z0-9]*(?:[-_][A-Z0-9]+)+\b|\b[A-Z]{1,4}\d{2,}[A-Z0-9]*\b")
GENERIC_REL = {"refEnterprise", "refCreator", "refModifier", "refSite", "refPlant", "refCommonCodeMaster", "refDepartment",
               "refCalendar", "refParentEnterprise", "refPersonnel", "refPersonInCharge", "refDepartmentInCharge",
               "refResponsibleDepartment", "refDivision", "refRequesterDepartment", "refRequesterPersonnel",
               "refApplicationPersonnel", "refCorrectiveActionConfirmor", "refCorrectiveActionRequestIssuer"}
NOISY_REL = re.compile(r"Closure$|^(component|directComponent|refCommonCodeMaster)$")   # 추론 폐포(A-00x)·BOM 전개(R-002·R-003)
NAME_SKIP = {"CommonCodeMaster"}               # 코드는 코드 이름 경로(code_hits)로만 — 이름 일치로 코드 노드를 개체로 잡지 않는다
COUNT_ONLY = {"Lot"}                          # 기준정보지만 수가 많은 명사 — 이웃으로는 건수만(질문이 가리킨 LOT은 개체)
MASTER_AREA = "기준정보"
EXTRA_MASTER = {"EquipmentParameter"}          # 생산관리 영역이지만 설비마다 정의된 기준 성격(측정 항목)
MAX_NEIGHBORS = 20
MAX_ENTITIES = 40


STOP = {"에서", "에서는", "으로", "에게", "인데", "이고", "이며", "어떻게", "어느", "무엇", "무엇을", "가진", "다른", "다른가",
        "있는", "없는", "하는", "되는", "대한", "관한", "얼마", "몇", "언제", "어디", "사용", "관리", "대상"}
ENDING = re.compile(r"(는|은|을|를|이|가|의|된|한|음|인데|이고|에서는|에서|으로|로|와|과)+$")
ACRONYM = re.compile(r"^[A-Z]{2,5}$")              # ERP·MES·LOT·BOM — 시스템·명사 이름은 뜻 낱말로 세지 않는다(개체 연결이 맡음)


def terms(question: str) -> list[str]:
    out = []
    for w in re.findall(r"[가-힣]+|[A-Za-z][A-Za-z0-9_\-]*", question):
        w2 = PARTICLE.sub("", w)
        for t in {w, w2}:
            if len(t) >= 2 and t not in out and t not in STOP:
                out.append(t)
    return out


def phrases(question: str) -> list[str]:
    """이웃한 두 말(둘째는 어미를 뗀 줄기) — 'ERP에 없는' → 'ERP에 없'. 낱말 하나보다 뜻이 좁아 정제 결정 글과 맞출 때 쓴다."""
    ws = re.findall(r"[^\s?·,()]+", question)
    out = []
    for a, b in zip(ws, ws[1:]):
        sb = ENDING.sub("", b)
        if sb and ENDING.sub("", a) not in STOP and a not in STOP and sb not in STOP:
            out.append(f"{a} {sb}")
    return out


def lower_first(s: str) -> str:
    return s[:1].lower() + s[1:] if s else s


# ------------------------------------------------------------------ 명사 정보(S4 명사 카드)
def noun_info(ctx: Context) -> dict:
    """라벨 → {ko, area, id_props, name_prop, codes{attr: group}, master, link}."""
    if "ground_nouns" in ctx.cache:
        return ctx.cache["ground_nouns"]
    from .ontology import cards
    out = {}
    for n, c in cards(ctx).items():
        lab = n.split(":")[-1]
        ids = [a for a in c.get("identity") or []]
        names = [a["en"] for a in c.get("attributes") or [] if a.get("en", "").endswith("Name")]
        out[lab] = {"noun": n, "ko": c.get("ko") or "", "area": c.get("area") or "",
                    "id_props": [lower_first(i) for i in ids if not i.startswith("Enterprise")],
                    "name_prop": lower_first(names[0]) if names else None,
                    "codes": {lower_first(x["attr"]): x["group"] for x in c.get("codes") or []},
                    "master": (c.get("area") == MASTER_AREA or lab in EXTRA_MASTER) and len(ids) >= 1,
                    "link": len([i for i in ids if not i.startswith("Enterprise")]) >= 2}
    ctx.cache["ground_nouns"] = out
    return out


def _line_info(info: dict, lab: str) -> dict:
    """라인 구조체(RoutingLine·BOMLine …)는 명사 카드가 없다 — 머리 명사가 기준정보면 연결 명사로 본다(라우팅 → 라우팅 라인 → 공정)."""
    head = info.get(lab[:-4]) if lab.endswith("Line") else None
    if head and head.get("master"):
        return {"ko": head["ko"] + " 라인", "master": True, "link": True, "id_props": [], "codes": {}}
    return {}


def _in_scope(ctx: Context, g) -> bool:
    if not isinstance(g, str):
        return False
    keys = set(ctx.scope.keys)
    if g in keys:
        return True
    if g.startswith("inferred/"):                       # 추론 그래프 inferred/{범위}/{규칙}
        return g[len("inferred/"):].rsplit("/", 1)[0] in keys
    return False


def _node(ctx: Context, lab: str, props: dict) -> dict:
    ni = noun_info(ctx).get(lab) or _line_info(noun_info(ctx), lab)
    ident = [str(props.get(p)) for p in ni.get("id_props") or [] if props.get(p) is not None]
    name = props.get(ni.get("name_prop")) if ni.get("name_prop") else None
    iri_id = "/".join(props.get("iri", "").rstrip("/").split("/")[-2 if lab.endswith("Line") else -1:])
    return {"label": lab, "ko": ni.get("ko", ""), "id": "/".join(ident) or iri_id,
            **({"name": name} if name else {})}


def _key(n: dict) -> str:
    return f"{n['label']}:{n['id']}"


# ------------------------------------------------------------------ A1 개체 연결
def code_hits(ctx: Context, ts: list[str]) -> list[dict]:
    """질문 낱말이 들어 있는 코드 이름(회사 코드 이름·원천 코드 이름) → 표준 코드. 예: '다이캐스팅' → EquipmentMediumClass CST-DCM."""
    from .ontology import code_labels, code_sources
    hits, seen = [], set()
    long = [t for t in ts if len(t) >= 3 and not IDTOK.fullmatch(t)]
    for g, vals in code_labels(ctx).items():
        for v, name in vals.items():
            if name and any(t in name for t in long) and (g, v) not in seen:
                seen.add((g, v))
                hits.append({"group": g, "code": v, "name": name, "via": "코드 이름"})
    for g, vals in code_sources(ctx).items():
        for v, srcs in vals.items():
            for sy, grp, c, nm in srcs:
                if nm and any(t in nm for t in long) and (g, v) not in seen:
                    seen.add((g, v))
                    hits.append({"group": g, "code": v, "name": nm, "via": f"원천 코드 이름({sy} {grp} {c})"})
    return most_specific(hits)[:12]


LEVEL = re.compile(r"(Large|Medium|Small)Class$")


def most_specific(hits: list[dict]) -> list[dict]:
    """같은 말이 대·중·소 분류에 함께 맞으면 가장 구체적인 분류만(하우징 → 중분류 MEC-HSG; 대분류 MEC는 볼트·씰까지 덮음 —
    27문항 연결 점검 2026-12-15)."""
    rank = {"Large": 0, "Medium": 1, "Small": 2}
    best: dict = {}
    for h in hits:
        m = LEVEL.search(h["group"])
        if m:
            fam = (LEVEL.sub("", h["group"]), h["name"].split("(")[0].strip())
            best[fam] = max(best.get(fam, -1), rank[m.group(1)])
    out = []
    for h in hits:
        m = LEVEL.search(h["group"])
        if m and rank[m.group(1)] < best[(LEVEL.sub("", h["group"]), h["name"].split("(")[0].strip())]:
            continue
        out.append(h)
    # 이름이 같지 않아도 같은 낱말에서 나온 대분류는 중분류가 있으면 뺀다(코드 이름이 다르게 적힌 경우)
    fams = {LEVEL.sub("", h["group"]) for h in out if h["group"].endswith(("MediumClass", "SmallClass"))}
    return [h for h in out if not (h["group"].endswith("LargeClass") and LEVEL.sub("", h["group"]) in fams)]


def link_entities(ctx: Context, question: str, ts: list[str], extra_keys: list[str], notes: list[str]) -> tuple[dict, list[dict]]:
    """→ ({노드 id: 노드}, 코드 일치). 그래프가 없으면 빈 결과와 안내."""
    from .ontology import _age
    info = noun_info(ctx)
    found: dict = {}
    toks = sorted(set(IDTOK.findall(question)) | {k.split(":", 1)[1] for k in extra_keys if ":" in k})
    names = [t for t in ts if len(t) >= 2 and not IDTOK.fullmatch(t)]
    codes = code_hits(ctx, ts)
    try:
        if names:
            for lab, ni in info.items():
                if ni["master"] and ni["id_props"] and ni["name_prop"] and lab not in NAME_SKIP:
                    _name_index(ctx, lab, ni)
        for lab, ni in info.items():
            if not ni["master"] or not ni["id_props"]:
                continue
            conds = []
            if toks and len(ni["id_props"]) == 1:
                conds.append(f"n.{ni['id_props'][0]} IN [{', '.join(_lit(t) for t in toks)}]")
            for prop, grp in ni["codes"].items():
                vals = [c["code"] for c in codes if c["group"] == grp]
                if vals:
                    conds.append(f"n.{prop} IN [{', '.join(_lit(v) for v in vals)}]")
            if conds:
                for r in _age(ctx, f"MATCH (n:{lab}) WHERE {' OR '.join(conds)} RETURN id(n), n.graph, properties(n)",
                              ["id", "g", "p"]):
                    if _in_scope(ctx, r["g"]) and len(found) < MAX_ENTITIES:
                        found[r["id"]] = {**_node(ctx, lab, r["p"] or {}), "via": "ID·코드"}
            if ni["name_prop"] and names and lab not in NAME_SKIP:
                idx = _name_index(ctx, lab, ni)
                common = _common_words(ctx, names)
                for r in idx:
                    nm = r["name"] or ""
                    core = re.sub(r"\([^)]*\)|\s", "", nm)
                    if any(len(t) >= 2 and t in nm and t not in common and len(t) >= 0.5 * len(core) for t in names) \
                            and _in_scope(ctx, r["g"]) and len(found) < MAX_ENTITIES:
                        found.setdefault(r["id"], {**_node(ctx, lab, r["p"] or {}), "via": "이름"})
    except Exception as e:  # noqa: BLE001 — 그래프가 없거나 실패하면 연결 없이(안내만)
        notes.append(f"속성 그래프 조회 실패 — 개체 연결·관계 확장 없이: {str(e)[:120]}")
    return found, codes


def _common_words(ctx: Context, names: list[str]) -> set[str]:
    """여러 명사의 이름에 두루 나오는 말(공정·관리·팀 …) — 이름 일치에 쓰지 않는다(SOP 제목과 같은 기준, 결정 #75 P1 확인).
    세 명사 이상의 이름에 나오거나 이름 10개를 넘게 덮는 말. 한 명사 안의 같은 부류 이름(다이캐스팅기 1~4호)은 흔한 말이 아니다."""
    out = set()
    for t in names:
        labs, n = set(), 0
        for k, v in ctx.cache.items():
            if isinstance(k, str) and k.startswith("ground_names_"):   # 캐시 키가 튜플인 도구도 있다(KPI — 6회차 P1 측정: 이후 질문 연결 전부 실패)
                hit = sum(1 for r in v if t in (r.get("name") or ""))
                if hit:
                    labs.add(k)
                    n += hit
        if len(labs) >= 3 or n > 10:
            out.add(t)
    return out


def _name_index(ctx: Context, lab: str, ni: dict) -> list[dict]:
    key = f"ground_names_{lab}"
    if key not in ctx.cache:
        from .ontology import _age
        ctx.cache[key] = _age(ctx, f"MATCH (n:{lab}) RETURN id(n), n.graph, n.{ni['name_prop']}, properties(n)",
                              ["id", "g", "name", "p"])
    return ctx.cache[key]


def _lit(v) -> str:
    return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"


# ------------------------------------------------------------------ A2 관계 확장
def expand(ctx: Context, ents: dict, notes: list[str]) -> tuple[dict, list[dict], list[dict]]:
    """개체에서 관계를 따라감 → (더해진 노드, 간선[{from, rel, to}], 거래·측정 건수[{at, rel, label, n}])."""
    from .ontology import _age
    info = noun_info(ctx)
    nodes, edges, counts = dict(ents), [], []
    frontier = list(ents)
    try:
        for hop in (1, 2):
            if not frontier:
                break
            ids = ", ".join(str(int(i)) for i in frontier)
            nxt = []
            for pat, out in (("(a)-[r]->(b)", True), ("(a)<-[r]-(b)", False)):
                agg = _age(ctx, f"MATCH {pat} WHERE id(a) IN [{ids}] RETURN id(a), label(r), label(b), count(*)",
                           ["a", "r", "l", "n"])
                for g in agg:
                    if g["r"] in GENERIC_REL or NOISY_REL.search(g["r"]):
                        continue
                    lab = g["l"]
                    bi = info.get(lab) or _line_info(info, lab)
                    if (not bi.get("master") or lab in COUNT_ONLY) and not lab.endswith("Event"):
                        if hop == 1:
                            counts.append({"at": _key(nodes[g["a"]]), "rel": g["r"], "dir": "out" if out else "in",
                                           "label": lab, "ko": bi.get("ko", ""), "n": int(g["n"])})
                        continue
                    if int(g["n"]) > MAX_NEIGHBORS and not lab.endswith("Event"):
                        counts.append({"at": _key(nodes[g["a"]]), "rel": g["r"], "dir": "out" if out else "in",
                                       "label": lab, "ko": bi.get("ko", ""), "n": int(g["n"])})
                        continue
                    if hop == 2 and not (nodes[g["a"]].get("link") or lab.endswith("Event")):
                        continue                          # 두 번째 홉은 연결 명사에서만(공정설비 → 공정)
                    got = _age(ctx, f"MATCH {pat} WHERE id(a) = {int(g['a'])} AND label(r) = {_lit(g['r'])} "
                                    f"AND label(b) = {_lit(lab)} RETURN id(b), b.graph, properties(b) LIMIT {MAX_NEIGHBORS}",
                               ["id", "g", "p"])
                    for x in got:
                        if not _in_scope(ctx, x["g"]):
                            continue
                        if x["id"] not in nodes:
                            n = _node(ctx, lab, x["p"] or {})
                            n["link"] = bool(bi.get("link"))
                            if lab.endswith("Event"):
                                n["event"] = {k: v for k, v in (x["p"] or {}).items() if k in ("ruleId",)}
                            nodes[x["id"]] = n
                            nxt.append(x["id"])
                        a, b = (g["a"], x["id"]) if out else (x["id"], g["a"])
                        edges.append({"from": _key(nodes[a]), "rel": g["r"], "to": _key(nodes[b])})
            frontier = [i for i in nxt if nodes[i].get("link")]
    except Exception as e:  # noqa: BLE001
        notes.append(f"관계 확장 실패: {str(e)[:120]}")
    return nodes, edges, counts


# ------------------------------------------------------------------ A3 SOP 연결
def sop_docs(ctx: Context) -> dict:
    if "ground_sop" in ctx.cache:
        return ctx.cache["ground_sop"]
    import yaml
    ent = ctx.cfg.ent.lower()
    links = (yaml.safe_load(open(ctx.path(f"mapping/{ent}/sop_links.yaml"), encoding="utf-8")) or {}).get("docs") or {}
    docs = {}
    for f in sorted(glob.glob(ctx.path(f"mapping/{ent}/sop/*.md"))):
        head = open(f, encoding="utf-8").read().split("---")
        meta = yaml.safe_load(head[1]) if len(head) > 2 else {}
        if not meta or meta.get("status") != "현행":
            continue
        d = links.get(meta["doc_id"]) or {}
        docs[meta["doc_id"]] = {"doc_id": meta["doc_id"], "version": meta.get("version"), "title": meta.get("title") or "",
                                "nouns": d.get("nouns") or [], "links": d.get("links") or []}
    ctx.cache["ground_sop"] = docs
    return docs


def link_docs(ctx: Context, ts: list[str], keys: set[str]) -> list[dict]:
    """제목 낱말(여러 문서 제목에 흔한 말 — 절차·관리 — 은 빼고) 또는 연결 개체로 문서를 고른다."""
    docs = sop_docs(ctx)
    df = {t: sum(1 for d in docs.values() if t in d["title"]) for t in ts}
    out = []
    for d in docs.values():
        why = []
        hit_t = [t for t in ts if len(t) >= 2 and t in d["title"] and df[t] <= 3]
        if hit_t:
            why.append("제목: " + ", ".join(hit_t))
            d = {**d, "unique_title": any(df[t] == 1 for t in hit_t)}   # 그 문서만의 제목 낱말(다이캐스팅 → SOP-DC-001)
        hit_k = sorted(set(d["links"]) & keys)
        if hit_k:
            why.append("연결 개체: " + ", ".join(hit_k[:6]))
        if why:
            out.append({**d, "why": why, "score": 2 * len(hit_t) + len(hit_k)})
    return sorted(out, key=lambda d: -d["score"])[:5]


# ------------------------------------------------------------------ A4 추론 사건·정제 결정
def link_events(ctx: Context, ts: list[str], ids: set[str], notes: list[str]) -> list[dict]:
    """사건 이름이 질문 말과 맞거나(낱말 둘 이상), 사건의 대상이 연결된 개체인 규칙 → 규칙별 건수·대상 예."""
    from .ontology import event_kinds, find_inferred_events
    out = []
    try:
        if "ground_events" not in ctx.cache:              # 추론 사건은 세션 동안 같다 — 질문마다 SPARQL을 다시 돌리지 않는다(지연)
            ctx.cache["ground_events"] = find_inferred_events(ctx, limit=1000)
        ev = ctx.cache["ground_events"]
    except Exception as e:  # noqa: BLE001
        notes.append(f"추론 사건 조회 실패: {str(e)[:120]}")
        return out
    rows, basis = ev.get("rows") or [], (ev.get("provenance") or {}).get("basis") or {}
    for kind, (ko, rid) in event_kinds(ctx).items():
        words = [w for w in re.split(r"[\s·,()]+", ko) if len(w) >= 2]
        by_name = [w for w in words if any(t in w or w in t for t in ts)]   # 사건 이름의 말이 몇 개 맞나(같은 말의 변형을 둘로 세지 않음)
        mine = [r for r in rows if r["rule_id"] == rid]
        on_ent = [r for r in mine if ids & {str(x) for v in r.values() for x in (v if isinstance(v, list) else [v])
                                            if isinstance(x, (str, int))}]
        need = min(2, len(words))                        # 결정 #103: 한 낱말 이름(품절)은 그 낱말 하나로
        if len(set(by_name)) >= need or on_ent:
            out.append({"rule_id": rid, "event": ko, "events": len(mine), "on_linked": len(on_ent),
                        "why": ("사건 이름: " + ", ".join(sorted(set(by_name)))) if len(set(by_name)) >= need else "연결된 개체가 대상",
                        "sample": (on_ent or mine)[:3], "basis": basis.get(rid, [])})
    return out


MASK = "[권한 범위 밖 ID]"


def out_of_scope_ids(ctx: Context, texts) -> set[str]:
    """설명 글(S3 정제 규칙 note·검토서 발견·결정 등 — 계획 파일의 사람이 쓴 글)에 든 개체 ID 중 허용 범위 밖 공장에만 있는 것.
    결정 #147(S9 ⑧ 격리 32 전수 ISO-13): 정제 규칙 note에 P2 LOT ID가 적혀 있어 P1 사용자에게 그대로 나갔다 — 행(RLS)은 막혔지만
    사람이 쓴 글은 범위 필터를 거치지 않았다. 속성 그래프의 개체(식별 속성)로 찾아, 범위 안에 하나도 없고 범위 밖에만 있으면 가린다.
    그래프에 없는 ID(원장에 없는 원천 번호 등)는 두고, 그래프를 읽지 못하면 글 속 ID를 모두 범위 밖으로 본다(닫힌 쪽으로)."""
    toks = sorted({t for x in texts if x for t in IDTOK.findall(str(x))})
    if not toks:
        return set()
    key = "oos:" + "|".join(toks)
    if key in ctx.cache:
        return ctx.cache[key]
    from .ontology import _age
    props = sorted({ni["id_props"][0] for ni in noun_info(ctx).values() if len(ni["id_props"]) == 1})
    if not props:
        return set()
    vals = ", ".join(_lit(t) for t in toks)
    cond = " OR ".join(f"n.{p} IN [{vals}]" for p in props)
    try:
        rows = _age(ctx, f"MATCH (n) WHERE {cond} RETURN n.graph, properties(n)", ["g", "p"])
    except Exception:  # noqa: BLE001 — 확인 못 하면 닫힌 쪽(가림)
        ctx.cache[key] = set(toks)
        return ctx.cache[key]
    inside, outside = set(), set()
    for r in rows:
        p = r.get("p") or {}
        hit = {str(p.get(k)) for k in props if str(p.get(k)) in toks}
        (inside if _in_scope(ctx, r.get("g")) else outside).update(hit)
    ctx.cache[key] = outside - inside
    return ctx.cache[key]


def mask_scope(ctx: Context, *texts):
    """설명 글들에서 범위 밖 개체 ID를 가린다(결정 #147) — 글의 수만큼 그대로 돌려준다."""
    bad = out_of_scope_ids(ctx, texts)
    if not bad:
        return list(texts)
    pat = re.compile(r"\b(" + "|".join(re.escape(b) for b in sorted(bad, key=len, reverse=True)) + r")\b")
    return [pat.sub(MASK, x) if isinstance(x, str) else x for x in texts]


def link_cleansing(ctx: Context, ts: list[str], ids: set[str], nouns: set[str], phr: list[str] | None = None) -> list[dict]:
    """S3 정제 규칙 — 발견·결정·메모 글에 ① 질문이 직접 가리킨 개체 ID가 있거나 ② 질문의 구절('ERP에 없')이 있거나
    ③ 연결된 명사의 규칙이고 뜻 낱말(약어 ERP·MES·LOT 제외) 둘 이상이 들어 있는 것."""
    import yaml
    ent = ctx.cfg.ent.lower()
    try:
        plan = yaml.safe_load(open(ctx.path(f"mapping/{ent}/s3_plan.yaml"), encoding="utf-8")) or {}
    except OSError:
        return []
    review = plan.get("review") or {}
    out = []
    for r in plan.get("rules") or []:
        rid, model = r.get("id"), r.get("model")
        rv = review.get(rid) or review.get(re.sub(r"[a-z]$", "", rid or "")) or {}
        text = " ".join(str(x) for x in (r.get("note"), rv.get("finding"), rv.get("decision")) if x)
        id_hit = sorted(i for i in ids if len(i) >= 3 and i in text)
        p_hit = [p for p in phr or [] if len(p.replace(" ", "")) >= 4 and p in text]   # '사용 중' 같은 짧은 구절은 뺌
        t_hit = sorted({PARTICLE.sub("", t) or t for t in ts if len(t) >= 2 and not IDTOK.fullmatch(t) and not ACRONYM.match(t)
                        and t in text})
        why = (("개체: " + ", ".join(id_hit)) if id_hit else ("구절: " + ", ".join(p_hit)) if p_hit
               else ("말: " + ", ".join(t_hit)) if model in nouns and len(t_hit) >= 2 else "")
        if why:
            note, finding, decision = mask_scope(ctx, r.get("note"), rv.get("finding"), rv.get("decision"))   # 결정 #147
            out.append({"rule_id": rid, "noun": model, "action": r.get("action"), "note": note,
                        "finding": finding, "decision": decision, "why": why})
    return out[:6]


# ------------------------------------------------------------------ 전체
def ground_question(ctx: Context, question: str, values: list[str] | None = None) -> dict:
    """질문 → 부분 그래프(개체·관계·거래 건수·SOP·추론 사건·정제 결정). values: 개체 색인(nodes) 후보 '명사:식별값'."""
    notes: list[str] = []
    ts = terms(question)
    ents, codes = link_entities(ctx, question, ts, values or [], notes)
    # A3이 가리키는 개체도 A1에 — 문서 제목이 질문 말과 맞은 문서의 연결 개체(예: '다이캐스팅' → SOP-DC-001 → P100·DCM-01~04)
    docs = link_docs(ctx, ts, {_key(n) for n in ents.values()})
    doc_keys = [] if ents else sorted({k for d in docs if d.get("unique_title") for k in d["links"]   # 질문의 개체가 있으면 문서 예시 개체를 더하지 않음
                                       if k.split(":", 1)[0] not in ("Department", "Personnel")})
    if doc_keys:
        more, _ = link_entities(ctx, " ".join(k.split(":", 1)[1] for k in doc_keys), [], [], notes)
        for i, n in more.items():
            ents.setdefault(i, {**n, "via": "SOP 연결표"})
    for n in ents.values():
        n["link"] = bool((noun_info(ctx).get(n["label"]) or {}).get("link"))
    seeds = {i: n for i, n in ents.items() if n.get("via") != "SOP 연결표"}   # 문서 예시 개체는 넓히지 않는다(27문항 점검: BOM·라우팅 수십 개)
    nodes, edges, counts = expand(ctx, seeds, notes)
    for i, n in ents.items():
        nodes.setdefault(i, n)
    keys = {_key(n) for n in nodes.values()}
    ids = {n["id"] for n in nodes.values()}
    direct = {n["id"] for n in ents.values() if n.get("via") != "SOP 연결표"}   # 질문이 직접 가리킨 개체(확장·문서 개체 제외)
    nouns = {n["label"] for n in nodes.values()} | {c.get("label") for c in counts}
    dkeys = {_key(n) for n in ents.values() if n.get("via") != "SOP 연결표"}
    docs = link_docs(ctx, ts, dkeys)[:3]                  # 문서도 질문이 가리킨 개체로(확장 개체 LKT-01 → 무관한 설비 절차 문서)
    events = link_events(ctx, ts, direct, notes)        # 사건 대상도 질문이 가리킨 개체로만(확장·문서 개체 → 무관한 R-022)
    dnouns = {n["label"] for n in ents.values() if n.get("via") != "SOP 연결표"}
    clean = link_cleansing(ctx, ts, direct, dnouns, phrases(question))
    for i, n in nodes.items():
        n["direct"] = i in ents and n.get("via") != "SOP 연결표"
    rows = [{"entities": [n for n in nodes.values() if not n["label"].endswith("Event")],
             "codes": codes, "relations": edges, "records": counts, "documents": docs,
             "inferred_events": events, "cleansing": clean}]
    return result(rows, {"store": "질문 연결(S2 원장 개체 · S4 명사 관계 · S8 속성 그래프 · SOP 연결표 · S7 추론 · S3 정제)",
                         "terms": ts, "notes": notes,
                         "text": render(rows[0])}, ctx.scope.describe(), False)


def render(g: dict, max_chars: int = 3000) -> str:
    """부분 그래프 → 모델에게 줄 글(해석된 결과 — 개체·관계·출처, 원칙 H3). 근거 출처(추론·정제·SOP)와 질문이 직접 가리킨 개체를
    먼저 — 글자 상한에 관계 나열이 근거 출처를 밀어내지 않게(P1 PC 확인: 추론 사건 줄이 잘림)."""
    lines = []
    for e in g.get("inferred_events") or []:
        lines.append(f"· 추론 사건: {e['rule_id']} {e['event']} {e['events']}건(연결 개체 대상 {e['on_linked']}) — {e['why']}"
                     + (f" · 근거 {', '.join(e['basis'][:2])}" if e.get("basis") else ""))
    for c in g.get("cleansing") or []:
        lines.append(f"· 정제 결정: {c['rule_id']}({c['noun']}, {c['action']}) — {c.get('finding') or c.get('note') or ''}"
                     + (f" → {c['decision']}" if c.get("decision") else "") + f" [{c['why']}]")
    for d in g.get("documents") or []:
        lines.append(f"· SOP: {d['doc_id']} v{d['version']} 「{d['title']}」 — {' · '.join(d['why'])}")
    fmt = lambda e: f"{e['ko'] or e['label']} {e['id']}" + (f"({e['name']})" if e.get("name") else "")   # noqa: E731
    ents = g.get("entities") or []
    direct = [e for e in ents if e.get("direct", True)]
    if direct:
        lines.append("· 질문의 개체: " + "; ".join(fmt(e) for e in direct[:20]))
    for c in (g.get("codes") or [])[:5]:
        lines.append(f"· 코드: {c['name']} = 표준 {c['group']} {c['code']}")
    more = [e for e in ents if not e.get("direct", True)]
    if more:
        lines.append("· 이어진 개체: " + "; ".join(fmt(e) for e in more[:25]))
    dk = {f"{e['label']}:{e['id']}" for e in direct}
    rels = sorted((r for r in g.get("relations") or [] if "Event:" not in r["from"] and "Event:" not in r["to"]),
                  key=lambda r: (r["from"] not in dk and r["to"] not in dk))   # 추론 사건은 위 '추론 사건' 줄로(해시 ID 간선은 빼고)
    if rels:
        lines.append("· 관계: " + "; ".join(f"{r['from']} —{r['rel']}→ {r['to']}" for r in rels[:25]))
    if g.get("records"):
        lines.append("· 기록(건수): " + "; ".join(f"{r['at']} ← {r['ko'] or r['label']} {r['n']}건" for r in g["records"][:12]))
    out = "\n".join(lines)
    return out[:max_chars] + (" …" if len(out) > max_chars else "")


TOOLS = {"ground_question": ground_question}
