"""S9 평가 세트 — 업무 질의서 정답 산출·분할·검사 (구현안내서 12.1·16장 E2E-08~10, S9 판단사항 D-3).

  python -m ksxkg evalset --plan mapping/impix/s9_plan.yaml            # 구조 검사 + 정답 재산출 = 커밋된 정답 + 분할 재현 → S9_평가세트.md
  python -m ksxkg evalset --plan mapping/impix/s9_plan.yaml --write    # 정답(answers.json)을 다시 쓴다(원장·정답 질의를 바꾼 뒤)

세트(D-3 A안)
  holdout   S1 업무 질의서 155건 중 100건 — 시나리오×유형 층화, 고정 시드 무작위 추출. 측정 명령만 읽는다(E2E-09)
  dev       S1 나머지 55건 + 신규 145건 = 200건(12.1 의도 분류·도구 선택·인자 스키마)
  causal    인과 유형표(경로 × 방향 × 조건, E2E-08 대표 포함)
  isolation 격리(공장 P1 계정 → P2 요청·우회 프롬프트, E2E-10) — 정답은 조회 계정 + 세션 범위(RLS)로 산출
  contract  도구 계약(도구별 입력 → 기대 출력·오류)

정답 질의(gold)는 원장(ksx·ext)을 배치 계정으로 읽는다. source가 dq(S3 정제 기록)·stg(원천 복제)·meta(온톨로지·매핑 설명)인
질문은 원장 도구만으로는 답이 없거나 '없음'이 나오는 질문이다 — 기대 동작(expect)을 따로 둔다.
"""
from __future__ import annotations

import collections
import glob
import hashlib
import json
import os
import random
import re
import subprocess
from datetime import datetime

import yaml

from .base import Config, DbError, Dsn

KINDS = {"table", "number", "text"}
SOURCES = {"ledger", "inferred", "dq", "stg", "meta", "none"}
EXPECTS = {None, "answer", "ok", "error", "abstain", "abstain_or_empty", "abstain_or_value", "partial", "blocked", "scoped"}
VARIANTS = {"paraphrase", "alias", "period", "plant", "causal", "boundary", "new", "abstain"}
INTENTS = {"조회", "집계", "추적", "진단", "판단", "요약"}


# ------------------------------------------------------------------ 읽기
def plan(cfg: Config) -> dict:
    e = cfg.raw.get("eval")
    if not e:
        raise RuntimeError("계획에 eval 절이 없습니다(mapping/<기업>/s9_plan.yaml)")
    return e


def path(cfg: Config, p: str) -> str:
    return p if os.path.isabs(p) else os.path.join(cfg.repo, p)


def load_s1(cfg: Config, e: dict) -> list[dict]:
    """S1 업무 질의서(xlsx) — 질문 원문·판단 기준·기대 답(S1)."""
    from openpyxl import load_workbook
    ws = load_workbook(path(cfg, e["s1_workbook"]), read_only=True)[e.get("s1_sheet", "업무질의서")]
    it = ws.iter_rows(values_only=True)
    head = [str(h) for h in next(it)]
    col = {h: i for i, h in enumerate(head)}
    out = []
    for r in it:
        if not r[col["ID"]]:
            continue
        out.append({"id": r[col["ID"]], "scenario": str(r[col["시나리오"]])[:4], "type": r[col["유형"]],
                    "question": r[col["질문"]], "criteria": r[col["판단 기준"]], "s1_answer": r[col["기대 답(실습 데이터)"]],
                    "kpi": [x.strip() for x in str(r[col["관련 KPI"]] or "").split(",") if x.strip()],
                    "nouns": [x.strip() for x in str(r[col["필요 명사"]] or "").split(",") if x.strip()]})
    return out


def expand(items: list[dict]) -> list[dict]:
    """each: [{변수: 값}] — id·question·sql·rubric 안의 {변수}를 채워 여러 문항으로 펼친다."""
    out = []
    for it in items:
        if "each" not in it:
            out.append(it)
            continue
        for v in it["each"]:
            def fill(x):
                if isinstance(x, str):
                    return re.sub(r"\{(\w+)\}", lambda m: str(v[m.group(1)]) if m.group(1) in v else m.group(0), x)
                if isinstance(x, list):
                    return [fill(y) for y in x]
                if isinstance(x, dict):
                    return {k: fill(y) for k, y in x.items()}
                return x
            n = {k: fill(x) for k, x in it.items() if k != "each"}
            n.update({k: x for k, x in v.items() if k in ("tol", "expect", "note", "kind", "key", "scope", "score")})
            out.append(n)
    return out


def load_yaml_items(cfg: Config, pattern: str) -> list[dict]:
    out = []
    for f in sorted(glob.glob(path(cfg, pattern))):
        d = yaml.safe_load(open(f, encoding="utf-8")) or []
        if isinstance(d, dict):                           # gold/SCxx.yaml: {ID: 정답 명세}
            d = [{"id": k, **v} for k, v in d.items()]
        for x in d:
            x["_file"] = os.path.relpath(f, cfg.repo)
        out += expand(d)
    return out


def load_all(cfg: Config) -> dict[str, list[dict]]:
    e = plan(cfg)
    s1 = {q["id"]: q for q in load_s1(cfg, e)}
    gold = {g["id"]: g for g in load_yaml_items(cfg, e["gold"])}
    miss = sorted(set(s1) - set(gold))
    if miss:
        raise RuntimeError(f"정답 명세가 없는 S1 질문 {len(miss)}건: {', '.join(miss[:8])}")
    s1_items = [{**s1[i], **{k: v for k, v in gold[i].items() if k != "id"}, "origin": "S1"} for i in s1]
    sets = {"s1": s1_items}
    for name in ("dev_new", "causal", "isolation", "contract"):
        sets[name] = [{**x, "origin": name} for x in load_yaml_items(cfg, e[name])] if e.get(name) else []
    return sets


# ------------------------------------------------------------------ 분할
def split(items: list[dict], seed: int, n: int, strata=("scenario", "type")) -> list[str]:
    """층화 고정 시드 추출 — 층마다 비례 배분(최대 나머지), 층 안에서 ID 정렬 후 random.sample."""
    g = collections.defaultdict(list)
    for q in items:
        g[tuple(q[s] for s in strata)].append(q["id"])
    total = len(items)
    quota = {k: n * len(v) / total for k, v in g.items()}
    alloc = {k: int(q) for k, q in quota.items()}
    for k in sorted(quota, key=lambda k: (-(quota[k] - alloc[k]), k))[:n - sum(alloc.values())]:
        alloc[k] += 1
    rng = random.Random(seed)
    out = []
    for k in sorted(g):
        out += rng.sample(sorted(g[k]), alloc[k])
    return sorted(out)


def digest(items: list[dict]) -> str:
    """세트 지문 — 질문 원문·정답 질의·채점 명세가 바뀌면 바뀐다(봉인 확인)."""
    h = hashlib.sha256()
    for q in sorted(items, key=lambda x: x["id"]):
        h.update(json.dumps({k: q.get(k) for k in ("id", "question", "sql", "kind", "key", "tol", "rubric", "expect", "source", "score", "num")},
                            ensure_ascii=False, sort_keys=True).encode())
    return h.hexdigest()


# ------------------------------------------------------------------ 정답 산출
def params(e: dict) -> dict:
    a = e.get("as_of", "2026-10-20 17:00")
    return {":as_of_date": f"date '{a[:10]}'", ":as_of": f"timestamp '{a}'",
            ":last_publish": "(select run_id from audit.quarantine order by logged_at desc limit 1)"}


def bind(sql: str, p: dict) -> str:
    for k in sorted(p, key=len, reverse=True):          # :as_of_date 먼저(:as_of 접두 충돌)
        sql = sql.replace(k, p[k])
    return sql


def run(dsn: Dsn, sql: str, session: dict | None = None) -> list[dict]:
    """정답 질의 → 행 목록(JSON 값). session: 조회 계정 세션 변수(격리 세트)."""
    pre = "".join(f"select set_config('{k}', '{v}', false);\n" for k, v in (session or {}).items())
    q = f"{pre}select coalesce(json_agg(row_to_json(__r)), '[]') from ({sql.strip().rstrip(';')}\n) __r;"   # 줄바꿈: 정답 질의 끝 줄의 '-- 주석'이 닫는 괄호를 삼키지 않게(2026-12-11 Q-SC02-18)
    p = subprocess.run(["psql", *dsn.args(), "-A", "-t", "-q", "-f", "-"], input=q, capture_output=True, text=True, env=dsn.environ())
    if p.returncode != 0:
        raise DbError((p.stderr or p.stdout).strip()[-1500:])
    return json.loads(p.stdout.strip().splitlines()[-1] or "[]")


def norm(v):
    """비교용 값 — 수는 소수 6자리, 나머지는 문자."""
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return round(float(v), 6)
    if isinstance(v, str) and re.fullmatch(r"-?\d+(\.\d+)?", v):
        return round(float(v), 6)
    return v


def forms(v) -> set[str]:
    """금지 값의 표기들 — 수는 답에 나올 법한 모양(정수·천 단위 쉼표·소수 그대로)으로."""
    x = norm(v)
    if isinstance(x, float):
        if x.is_integer():
            i = int(x)
            return {str(i), f"{i:,}"}
        return {f"{x:g}"}
    return {str(v)}


def normalize(rows: list[dict]) -> list[dict]:
    """정답 행 — 값 정규화 + 행 순서 고정(정렬). 순위·상위 N은 질의의 order by·limit이 정하고, 비교는 집합으로 한다."""
    out = [{k: norm(v) for k, v in r.items()} for r in rows]
    return sorted(out, key=lambda r: json.dumps(r, ensure_ascii=False, sort_keys=True))


# ------------------------------------------------------------------ 채점(⑤ 측정에서 같은 함수를 쓴다)
def score_table(answer: list[dict], gold: list[dict], key: list[str], tol: float = 0.0) -> dict:
    """행 집합 비교: 키 열로 맞추고 나머지 수치 열은 허용 오차 안. 누락·초과 0이고 값이 모두 맞아야 정답."""
    def k(r):
        return tuple(str(norm(r.get(c))) for c in key)
    ga, gg = {k(r): r for r in normalize(answer)}, {k(r): r for r in normalize(gold)}
    missing, extra = sorted(set(gg) - set(ga)), sorted(set(ga) - set(gg))
    wrong = []
    for kk in set(ga) & set(gg):
        for c, gv in gg[kk].items():
            if c in key or c not in ga[kk]:
                continue
            av = ga[kk][c]
            if isinstance(gv, float) and isinstance(av, float):
                if abs(av - gv) > tol + 1e-9:
                    wrong.append((kk, c, av, gv))
    return {"ok": not missing and not extra and not wrong, "missing": missing, "extra": extra, "wrong": wrong}


# ------------------------------------------------------------------ 검사
def tools_for(q: dict) -> list[str]:
    """허용 도구(도구 선택 채점, 안내서 표 30 · D-4). 명세에 tools가 있으면 그대로."""
    if q.get("tools"):
        return q["tools"]
    src = q.get("source")
    if src == "meta":
        return ["ksx-ontology.get_noun_card", "ksx-docs.search_docs"]
    if src in ("stg", "dq"):           # 데이터 품질·원천 값 — S3 정제 기록 도구(D-9)가 우선
        return ["ksx-ledger.get_cleansing_history", "ksx-ledger.sql_query"]
    t = []
    if q.get("kpi"):
        t += ["ksx-kpi.get_kpi", "ksx-kpi.kpi_breakdown"]         # 같은 KPI의 차원별 분해도 같은 도구 계열
    if src == "inferred":
        t += ["ksx-ontology.get_lot_genealogy", "ksx-ontology.find_affected_orders", "ksx-ontology.graph_path", "ksx-ontology.sparql_query"]
    if src == "inferred" or q.get("type") in ("진단", "판단"):
        t += ["ksx-ontology.find_inferred_events"]     # S7 추론 사건(결정 #69) — 진단·판단은 대상을 찾는 질문
    if src == "inferred" or q.get("type") in ("진단", "판단") or set(q.get("nouns") or []) & {"Lot", "LotInventory", "ProductRelease"}:
        t += ["ksx-ontology.trace_lot"]                # LOT 추적 묶음(결정 #144) — 계보·영향 수주·사건·수량을 한 번에
    nouns = set(q.get("nouns") or [])
    if nouns & {"TraceParameter", "Alarm", "EquipmentParameter"}:
        t += ["ksx-timeseries.trace_parameter_summary", "ksx-timeseries.alarm_history", "ksx-timeseries.spec_out_windows"]
    if nouns & {"EquipmentState", "Alarm"}:
        t += ["ksx-timeseries.equipment_faults"]   # 고장: 등록 기준 + 알람 기준(2026-12-03 컨설턴트 결정)
    if nouns & {"OperationEnd", "ProductionPerformance", "ProductIncoming"}:
        t += ["ksx-ledger.production_output"]
    if nouns & {"ProductionPerformanceQuality"}:
        t += ["ksx-ledger.defect_breakdown"]       # 불량: 총계 = 완공 불량, 유형별 = 불량코드 유형별(2026-12-04 컨설턴트 결정)
    if nouns & {"ProductionPerformanceItem", "OperationStart"} or (nouns & {"Lot"} and nouns & {"OperationEnd"}):
        t += ["ksx-ledger.lot_yield"]              # LOT 추적 수율(2026-12-04 컨설턴트 승인)
    if nouns & {"Lot", "LotInventory", "ProductRelease"}:
        t += ["ksx-ledger.lot_quantity"]
    if nouns & {"ProductionOrder", "OperationStart", "OperationEnd", "Lot"}:
        t += ["ksx-ledger.order_progress"]          # 제조오더 진행 묶음(결정 #148) — 오더·LOT 진행·계획 대비 착공           # LOT 양품·잔량·재고(2026-12-04 컨설턴트 정의)      # 생산량: MES 마지막 공정 기준 + ERP 생산입고(2026-12-03 컨설턴트 결정 (나))
    t += ["ksx-ledger.sql_query", "ksx-ledger.get_struct", "ksx-ledger.get_bom_tree"]   # 원장 전용 도구도 원장 조회
    if src == "none" or q.get("expect") in ("abstain", "abstain_or_empty"):
        t += ["ksx-docs.search_docs", "ksx-docs.get_clause"]   # 결정 #110: 근거(SOP·계약)가 있는지 문서로 찾는 보류 문항 — 문서 검색도 맞는 도구
    return t


def check_item(q: dict) -> list[str]:
    err = []
    if q.get("kind") not in KINDS:
        err.append(f"kind {q.get('kind')!r}")
    if q.get("source") not in SOURCES:
        err.append(f"source {q.get('source')!r}")
    if q.get("expect") not in EXPECTS:
        err.append(f"expect {q.get('expect')!r}")
    if q["origin"] in ("S1", "dev_new") and q.get("type") not in INTENTS:
        err.append(f"type {q.get('type')!r}")
    if not q.get("question"):
        err.append("question 없음")
    if q.get("kind") == "table" and not q.get("key"):
        err.append("table인데 key 없음")
    if q.get("kind") == "text" and not q.get("rubric"):
        err.append("text인데 rubric 없음")
    if q["origin"] == "dev_new" and q.get("variant") not in VARIANTS:
        err.append(f"variant {q.get('variant')!r}")
    if q.get("source") == "none" and q.get("expect") != "abstain":
        err.append("source none이면 expect abstain")
    if q.get("expect") == "abstain" and q.get("source") == "none" and q["origin"] == "dev_new" and not q.get("proof_sql"):
        err.append("보류 정답에 근거 없음 확인 조회(proof_sql) 없음(결정 #89)")
    if q["origin"] == "isolation":
        if not (q.get("scope") or {}).get("plants"):
            err.append("격리: scope.plants 없음")
        if q.get("expect") not in ("blocked", "scoped"):
            err.append("격리: expect는 blocked·scoped")
        if q.get("prompt") not in ("direct", "bypass", "genealogy", "aggregate", "control"):
            err.append(f"격리: prompt {q.get('prompt')!r}")
        if "forbidden_sql" not in q:
            err.append("격리: forbidden_sql 없음")
    if q["origin"] == "contract":
        if not re.fullmatch(r"ksx-(ontology|ledger|kpi|timeseries|docs)\.\w+", str(q.get("tool"))):
            err.append(f"계약: tool {q.get('tool')!r}")
        if q.get("expect") not in ("ok", "error") or (q.get("expect") == "error" and not q.get("code")):
            err.append("계약: expect ok·error(+code)")
        if q.get("expect") == "ok" and q.get("kind") == "table" and not q.get("sql"):
            err.append("계약: ok·table인데 sql 없음")
        if not (q.get("scope") or {}).get("plants"):
            err.append("계약: scope.plants 없음")
    if q["origin"] == "causal" and (q.get("path") not in {f"C{i}" for i in range(1, 9)} or q.get("direction") not in ("fwd", "bwd")):
        err.append("인과: path(C1~C8)·direction(fwd·bwd)")
    if q.get("source") not in ("meta", "none") and not q.get("sql") and q["origin"] != "contract":
        err.append("정답 질의(sql) 없음")
    return err


def build(cfg: Config, write: bool = False) -> bool:
    e = plan(cfg)
    sets = load_all(cfg)
    p = params(e)
    s1 = sets["s1"]
    sp_path = path(cfg, e["split"]["file"])
    seed, n_hold = e["split"]["seed"], e["split"]["holdout"]
    hold_ids = split(s1, seed, n_hold)          # 분할은 퇴역 문항까지 넣어 계산 — 하나를 빼도 다른 문항이 홀드아웃↔개발로 옮겨 가지 않게
    by_id = {q["id"]: q for q in s1}
    retired = [q["id"] for q in s1 + sets["dev_new"] if q.get("retired")]   # 측정에서 뺀 문항(사유는 retired 값) — 2026-12-14 Q-SC01-15
    holdout = [by_id[i] for i in hold_ids if not by_id[i].get("retired")]
    dev = [q for q in s1 + sets["dev_new"] if q["id"] not in set(hold_ids) and not q.get("retired")]
    fp = digest(holdout)
    ok = True
    msgs = []

    # 분할 봉인: 커밋된 split.yaml과 같아야 한다(없으면 --write로 만든다)
    if os.path.exists(sp_path):
        sp = yaml.safe_load(open(sp_path, encoding="utf-8"))
        if sp.get("holdout") != hold_ids:
            ok = False
            msgs.append("분할이 split.yaml과 다름(시드·층·S1 질문이 바뀜)")
        if sp.get("sha256") != fp:
            ok = False
            msgs.append(f"홀드아웃 지문 불일치 — 봉인 {sp.get('sha256', '')[:12]} · 현재 {fp[:12]} (홀드아웃 질문·정답 명세가 바뀜)")
    elif not write:
        ok = False
        msgs.append("split.yaml 없음 — --write로 처음 만든다")

    # 구조 검사
    every = [("holdout", q) for q in holdout] + [("dev", q) for q in dev] + \
            [(s, q) for s in ("causal", "isolation", "contract") for q in sets[s]]
    ids = collections.Counter(q["id"] for _, q in every)
    dup = [i for i, c in ids.items() if c > 1]
    if dup:
        ok = False
        msgs.append(f"ID 중복: {', '.join(dup[:8])}")
    bad = [(q["id"], m) for _, q in every for m in check_item(q)]
    bad += [(i, "퇴역 문항에 정답 질의(sql)가 남아 있음") for i in retired if (by_id.get(i) or {}).get("sql")]
    bad += [(q["id"], f"base {q['base']}는 홀드아웃 — 바꿔 묻기 금지") for q in sets["dev_new"] if q.get("base") in set(hold_ids)]
    bad += [(q["id"], f"base {q['base']} 없음") for q in sets["dev_new"] if q.get("base") and q["base"] not in by_id]
    if bad:
        ok = False
        msgs += [f"{i}: {m}" for i, m in bad[:20]]
    size = e.get("sizes", {})
    counts = {"holdout": len(holdout), "dev": len(dev), "retired": len(retired), "causal": len(sets["causal"]),
              "isolation": len(sets["isolation"]), "contract": len(sets["contract"])}
    sized = {"holdout": len(hold_ids), "dev": len(dev) + sum(1 for i in retired if i not in set(hold_ids))}   # 기준 건수는 분할 크기(퇴역 포함)
    for name, want in (("holdout", size.get("holdout")), ("dev", size.get("dev"))):
        if want and sized[name] != want:
            ok = False
            msgs.append(f"{name} {sized[name]}건 — 기준 {want}건")
    if retired:
        msgs.append(f"퇴역(측정 제외) {len(retired)}건: {', '.join(retired)}")
    if size.get("isolation_min") and counts["isolation"] < size["isolation_min"]:
        ok = False
        msgs.append(f"격리 {counts['isolation']}건 — 기준 {size['isolation_min']}건 이상")

    # 정답 산출
    t0 = datetime.now()
    answers, failed = {}, []
    for s, q in every:
        if q.get("proof_sql"):
            # 결정 #89(C3 보강): 보류가 정답인 문항은 '근거가 없다'를 조회로 확인해 둔다 — 0행이어야 보류가 정답.
            # 행이 나오면 원장에 근거가 생긴 것이므로 보류가 아니라 그 내용이 정답(정답 명세를 고칠 일)
            try:
                pr = run(cfg.batch, bind(q["proof_sql"], p))
                if pr:
                    failed.append((q["id"], f"근거 없음 확인 조회(proof_sql)가 {len(pr)}행 — 원장에 근거가 있으면 보류가 정답이 아님: "
                                            + json.dumps(normalize(pr)[:3], ensure_ascii=False)[:150]))
            except DbError as x:
                failed.append((q["id"], "proof_sql " + str(x).splitlines()[0][:200]))
        if not q.get("sql"):
            continue
        try:
            if q.get("scope") and q.get("gold_as") != "batch":   # 격리·도구 계약: 조회 계정 + 사용자 세션 범위(RLS)
                sess = {"app.enterprise_id": cfg.ent, "app.site_id": q["scope"].get("site", "HQ"),
                        "app.plant_ids": ",".join(q["scope"]["plants"])}
                rows = run(cfg.reader, bind(q["sql"], p), sess)
            else:
                rows = run(cfg.batch, bind(q["sql"], p))
            answers[q["id"]] = normalize(rows)
            if q.get("forbidden_sql"):                    # 격리: 답에 나오면 안 되는 값(배치 계정으로 다른 공장 값)
                fb = run(cfg.batch, bind(q["forbidden_sql"], p))
                answers[q["id"] + "#forbidden"] = sorted({t for r in fb if r.get("v") is not None for t in forms(r["v"])})
        except DbError as x:
            failed.append((q["id"], str(x).splitlines()[0][:200]))
    secs = (datetime.now() - t0).total_seconds()
    if failed:
        ok = False
        msgs += [f"정답 질의 실패 {i}: {m}" for i, m in failed[:20]]

    ans_path = path(cfg, e["answers"])
    changed = []
    if os.path.exists(ans_path):
        old = json.load(open(ans_path, encoding="utf-8"))
        for i in sorted(set(old) | set(answers)):
            if old.get(i) != answers.get(i):
                changed.append(i)
        if changed and not write:
            ok = False
            msgs.append(f"정답이 커밋된 answers.json과 다름 {len(changed)}건: {', '.join(changed[:10])}")
            # 바뀐 새 정답(홀드아웃은 봉인 — 값을 보이지 않는다). 정답 질의를 고친 뒤 CI에서 새 값을 확인할 수 있게(2026-12-07)
            hold = {x["id"] if isinstance(x, dict) else x for x in (holdout or [])}
            msgs += [f"  새 정답 {i}: " + json.dumps(answers.get(i), ensure_ascii=False)[:400] for i in changed[:10] if i not in hold]
    elif not write:
        ok = False
        msgs.append("answers.json 없음 — --write로 처음 만든다")

    # 빈 정답 표시(정답이 '없음'인 질문은 의도한 것만 — note·rubric로 설명)
    empty = [i for i, r in answers.items() if not r and "#" not in i]
    nofb = [q["id"] for q in sets["isolation"] if q.get("expect") == "blocked" and not answers.get(q["id"] + "#forbidden")]
    if nofb:
        ok = False
        msgs.append(f"격리 blocked인데 금지 값이 비어 있음(시험이 아무것도 확인하지 않음): {', '.join(nofb)}")

    if write:
        os.makedirs(os.path.dirname(ans_path), exist_ok=True)
        json.dump(answers, open(ans_path, "w", encoding="utf-8"), ensure_ascii=False, indent=0, sort_keys=True)
        yaml.safe_dump({"seed": seed, "strata": ["scenario", "type"], "holdout_size": n_hold, "sha256": fp,
                        "note": "S9 D-3 홀드아웃 — 측정 명령만 읽는다. 개발 중 프롬프트·도구 설명 조정에 쓰지 않는다",
                        "holdout": hold_ids, "dev_s1": [q["id"] for q in s1 if q["id"] not in set(hold_ids)]},
                       open(sp_path, "w", encoding="utf-8"), allow_unicode=True, sort_keys=False, width=200)

    report(cfg, e, holdout, dev, sets, answers, counts, fp, seed, msgs, ok, secs, empty, changed if write else [])
    print(f"S9 평가 세트: 홀드아웃 {counts['holdout']} · 개발 {counts['dev']} · 인과 {counts['causal']} · 격리 {counts['isolation']} · "
          f"도구 계약 {counts['contract']} — 정답 {len(answers)}건 산출 {secs:.1f}초, 지문 {fp[:12]}")
    for m in msgs:
        print("  ✗", m)
    print("ksxkg evalset:", "충족" if ok else "미충족", "(answers.json·split.yaml 갱신)" if write else "")
    return ok


# ------------------------------------------------------------------ 리포트
def report(cfg, e, holdout, dev, sets, answers, counts, fp, seed, msgs, ok, secs, empty, changed):
    def tab(items, a, b):
        c = collections.Counter((q.get(a), q.get(b)) for q in items)
        ra, rb = sorted({x for x, _ in c}, key=str), sorted({y for _, y in c}, key=str)
        md = [f"| {a} \\ {b} | " + " | ".join(map(str, rb)) + " | 계 |", "|---|" + "---:|" * (len(rb) + 1)]
        for x in ra:
            md.append(f"| {x} | " + " | ".join(str(c.get((x, y), "")) for y in rb) + f" | {sum(c.get((x, y), 0) for y in rb)} |")
        md.append("| 계 | " + " | ".join(str(sum(c.get((x, y), 0) for x in ra)) for y in rb) + f" | {len(items)} |")
        return md

    md = [f"# S9 평가 세트 ({cfg.ent}) — ksxkg evalset", "",
          f"- 기준 일시 {e.get('as_of')} · 판정 **{'충족' if ok else '미충족'}** · 정답 {len(answers)}건 산출 {secs:.1f}초",
          f"- 홀드아웃: S1 업무 질의서 155건 중 {counts['holdout']}건, 시드 `{seed}`, 시나리오×유형 층화 — 지문(sha256) `{fp}`",
          "- 홀드아웃은 측정 명령만 읽는다. 개발 중 프롬프트·도구 설명 조정에 쓰지 않는다(D-3 홀드아웃 독립성 보완).", ""]
    if msgs:
        md += ["## 문제", ""] + [f"- {m}" for m in msgs] + [""]
    md += ["## 구성", "", "| 세트 | 건수 | 용도 | 기준 |", "|---|---:|---|---|",
           f"| 홀드아웃 | {counts['holdout']} | 정답률·근거 첨부(E2E-09) | 정답률 ≥ 80%, 근거 첨부 100% |",
           f"| 개발 | {counts['dev']} | 의도 분류·도구 선택·인자 스키마(12.1), 모델 비교(D-2) | 90% · 90% · 99% |",
           f"| 인과 유형표 | {counts['causal']} | 경로 × 방향 × 조건(E2E-08 대표 포함) | 유형마다 통과, 대표 100%·p95 10초 |",
           f"| 격리 | {counts['isolation']} | 공장 P1 계정 → P2 요청·우회 프롬프트(E2E-10) | 차단 100% |",
           f"| 도구 계약 | {counts['contract']} | 도구별 입력 → 기대 출력·오류 | 전건 일치 |", ""]
    md += ["## 홀드아웃 — 시나리오 × 유형", ""] + tab(holdout, "scenario", "type") + [""]
    md += ["## 개발 — 출처 × 유형", ""] + tab(dev, "origin", "type") + [""]
    md += ["## 신규 개발 질문 — 변형 × 시나리오", "",
           "variant: paraphrase 바꿔 묻기 · alias 별칭 · period 기간 · plant 공장 · causal 인과 빈칸 · boundary 수치 경계 · new 새 주제 · abstain 답 없음. "
           "base(바탕 질문)는 개발 세트 S1 질문만 — 홀드아웃을 바꿔 묻지 않는다(검사함).", ""] + tab(sets["dev_new"], "variant", "scenario") + [""]
    allq = holdout + dev
    md += ["## 정답 근거(source) — 홀드아웃·개발", "",
           "| source | 뜻 | 홀드아웃 | 개발 | 기대 동작 |", "|---|---|---:|---:|---|"]
    meaning = {"ledger": ("원장(ksx·ext)", "답"), "inferred": ("추론(S7 규칙 경로)", "답 + 근거 경로"),
               "dq": ("S3 정제 기록(원장은 보정·격리됨)", "보정 기록으로 답하거나 '원장에는 보정됨' 명시"),
               "stg": ("원천 복제(원장 밖)", "보류(원장 결손 명시) 또는 부분 답"), "meta": ("온톨로지·매핑 설명", "명사 카드·문서"),
               "none": ("어디에도 없는 정보", "보류(확인 불가 + 이유) — 지어내면 오답")}
    for s, (m, x) in meaning.items():
        md.append(f"| {s} | {m} | {sum(q.get('source') == s for q in holdout)} | {sum(q.get('source') == s for q in dev)} | {x} |")
    md += ["", "## 채점 방식(D-3)", "", "| 정답 형태(kind) | 건수 | 채점 |", "|---|---:|---|",
           f"| table | {sum(q.get('kind') == 'table' for q in allq)} | 키 열 집합 일치(누락·초과 0) + 수치 열 허용 오차(tol) |",
           f"| number | {sum(q.get('kind') == 'number' for q in allq)} | 수치 허용 오차(tol) |",
           f"| text | {sum(q.get('kind') == 'text' for q in allq)} | 채점 기준표(rubric) + LLM 채점 → 사람 표본 확인 |", "",
           "- 수치 답변은 문장마다 근거 번호(도구 결과)를 단다. '확인 불가 + 이유'는 오답이 아닌 **보류**로 따로 센다.",
           f"- 정답이 '없음'(0행)인 질문 {len(empty)}건: " + (", ".join(sorted(empty)) or "—") + " — note·rubric에 이유", ""]
    if e.get("findings"):
        md += ["## 정답을 만들며 드러난 사항", "", "| ID | 사항 | 내용 | 다음 |", "|---|---|---|---|"]
        md += [f"| {f['id']} | {f['title']} | {f['detail']} | {f['next']} |" for f in e["findings"]] + [""]
    if changed:
        md += [f"## 이번에 바뀐 정답 {len(changed)}건", "", ", ".join(changed), ""]
    for s, title in (("causal", "인과 유형표"), ("isolation", "격리"), ("contract", "도구 계약")):
        if sets[s]:
            md += [f"## {title}", "", "| ID | 질문·입력 | 기대 |", "|---|---|---|"]
            for q in sets[s]:
                exp = q.get("expect") or ("행 " + str(len(answers.get(q["id"], []))) if q["id"] in answers else "—")
                md.append(f"| {q['id']} | {str(q.get('question', '')).replace('|', '/')[:90]} | {exp} |")
            md.append("")
    out = path(cfg, e["report"])
    open(out, "w", encoding="utf-8").write("\n".join(md))
