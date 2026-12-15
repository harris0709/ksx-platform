"""ksx-kpi — KPI 조회 (구현안내서 표 30, S9 D-4).

  get_kpi        KPI 하나의 기간 값(차원별 + 전체) — 산식은 S1 KPI 정의서(kpi_catalog.yaml) 그대로, 데이터는 원장
  kpi_breakdown  같은 KPI를 산식이 정한 분석 차원(공정·설비·고객·품목 …)별로

산식을 모델이 만들지 않는다(12.4 "전용 도구 우선"): 카탈로그에 없는 KPI는 unknown_kpi, 산식에 없는 차원은 invalid_args.
데이터셋은 조회 계정 + 호출 사용자 범위(RLS)로 읽는다 — P1 사용자의 KPI는 P1 데이터로 계산된다.
"""
from __future__ import annotations

import csv
import math
import re
import sqlite3
from collections import OrderedDict
from datetime import date, timedelta

from ksxkg.base import DbError

from .core import Context, ToolError, db_error, ledger_rows, result, yaml_load

# 분석 차원 이름(도구 인자 by) → S1 KPI 정의서 dims 표기
BY = {"operation": "공정", "equipment": "설비", "item": "품목", "customer": "고객", "vendor": "협력업체",
      "defect_type": "불량유형", "cost_class": "비용 구분", "stock_class": "재고 구분", "age_band": "경과 구간", "segment": "구간"}
TOTALS = ("전체", "합계", "5 합계", "실패비용 합계")


def _d8(v):
    if v is None:
        return None
    s = str(v)
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) >= 8 and s[:8].isdigit() else s


class _Prod:
    def __init__(self):
        self.v, self.n = 1.0, 0

    def step(self, x):
        if x is not None:
            self.v *= float(x)
            self.n += 1

    def finalize(self):
        return self.v if self.n else None


def _subst(sql: str, params: dict) -> str:
    for k in sorted(params, key=len, reverse=True):
        sql = sql.replace(":" + k, "'" + str(params[k]).replace("'", "''") + "'")
    return sql


def spec(ctx: Context) -> dict:
    if "kpi_spec" not in ctx.cache:
        sp = yaml_load(ctx.path(ctx.mcp.get("kpi", f"mapping/{ctx.cfg.ent.lower()}/s9/kpi_ledger.yaml")))
        sp["_catalog"] = yaml_load(ctx.path(sp["catalog"]))
        ctx.cache["kpi_spec"] = sp
    return ctx.cache["kpi_spec"]


def _labels(ctx: Context, files: list[str]) -> dict:
    out = {}
    for f in files:
        txt = open(ctx.path(f), encoding="utf-8").read()
        for m in re.finditer(r'skos:notation "([^"]+)" ; skos:prefLabel "([^"]*)"@ko', txt):
            out.setdefault(m.group(1), m.group(2))
    return out


def _code_rows(ctx: Context, sp: dict, conf: dict) -> tuple[list[str], list[tuple]]:
    """원천 코드 그룹 → (grp_cd, cd, cd_nm): 원천 코드 행 + 표준 코드 행(grp_cd에 _STD). 이름은 표준 코드 이름."""
    lab = _labels(ctx, sp.get("vocab") or [])
    rows = []
    with open(ctx.path(sp["codes"]), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["src_system"] == conf.get("system", r["src_system"]) and r["src_group"] == conf["grp_cd"]:
                rows.append((conf["grp_cd"], r["src_code"], lab.get(r["ksx_code"], "")))
                rows.append((conf["grp_cd"].split("_")[0] + "_STD", r["ksx_code"], lab.get(r["ksx_code"], "")))
    rows.append((conf["grp_cd"].split("_")[0] + "_STD", "미상", "유형 기록 없음(주조·조립)"))
    return ["grp_cd", "cd", "cd_nm"], sorted(set(rows))


def compute(ctx: Context, as_of: str | None = None) -> dict:
    """원장 데이터셋 → S1 산식 → {KPI ID: [행]}. 호출 사용자 범위마다 한 번(같은 프로세스 안에서 캐시).
    as_of: 질의 시점(기본 = MCP as_of — 원장 마지막 기록, 결정 #72). S1 기준값 비교(kpicheck)는 S1 기준 일시(카탈로그 as_of)를 넘긴다."""
    sp = spec(ctx)
    cat = sp["_catalog"]
    as_of = as_of or ctx.as_of or cat["as_of"]
    key = ("kpi_results", as_of) + tuple(sorted(ctx.scope.session.items()))
    if key in ctx.cache:
        return ctx.cache[key]
    params = {"as_of": as_of, "as_of_date": as_of[:10], "as_of_ym": as_of[:7]}
    db = sqlite3.connect(":memory:")
    db.create_function("d8", 1, _d8)
    db.create_aggregate("prod", 1, _Prod)
    c = cat["calendar"]
    d0, d1 = date.fromisoformat(c["from"]), date.fromisoformat(c["to"])
    off = set(c.get("off_weekdays", [7]))
    db.execute("CREATE TABLE cal (d TEXT PRIMARY KEY, ym TEXT, is_work INTEGER)")
    db.executemany("INSERT INTO cal VALUES (?,?,?)",
                   [((d0 + timedelta(i)).isoformat(), (d0 + timedelta(i)).isoformat()[:7],
                     0 if (d0 + timedelta(i)).isoweekday() in off else 1) for i in range((d1 - d0).days + 1)])
    db.execute("CREATE TABLE months (ym TEXT)")
    db.executemany("INSERT INTO months VALUES (?)", [(m,) for m in cat["months"]])
    counts = {}
    for name, ds in sp["datasets"].items():
        if ds.get("codes"):
            cols, rows = _code_rows(ctx, sp, ds["codes"])
        else:
            sql = ds["sql"].replace("{as_of}", as_of)
            try:
                got = ledger_rows(ctx, sql, timeout_ms=60000)
                cols = list(got[0].keys()) if got else _columns(ctx, sql)
            except DbError as e:
                raise db_error(e)
            rows = [tuple(_norm(r.get(k)) for k in cols) for r in got]
        db.execute(f"CREATE TABLE {name} ({', '.join(cols)})")
        db.executemany(f"INSERT INTO {name} VALUES ({','.join('?' * len(cols))})", rows)
        counts[name] = len(rows)
    for v in cat.get("views", []):
        db.execute(_subst(v, params))
    over = sp.get("overrides") or {}
    out = OrderedDict()
    for k in cat["kpis"]:
        sql = (over.get(k["id"]) or {}).get("result") or k["result"]
        cur = db.execute(_subst(sql, params))
        names = [d[0] for d in cur.description]
        rows = []
        for r in cur.fetchall():
            m = dict(zip(names, r))
            rows.append({"period": m.get("period"), "dim": m.get("dim") or "", "value": _num(m.get("value")),
                         "num": _num(m.get("num")), "den": _num(m.get("den")), "note": m.get("note") or ""})
        db.execute(f"CREATE TABLE k_{k['id']} (period, dim, value, num, den, note)")   # 다른 KPI가 참조(S1과 같음)
        db.executemany(f"INSERT INTO k_{k['id']} VALUES (?,?,?,?,?,?)",
                       [(r["period"], r["dim"], r["value"], r["num"], r["den"], r["note"]) for r in rows])
        out[k["id"]] = rows
    res = {"rows": out, "datasets": counts, "as_of": as_of}
    ctx.cache[key] = res
    return res


def _columns(ctx: Context, sql: str) -> list[str]:
    """빈 결과의 열 이름 — 같은 질의를 행 없이(LIMIT 0) 감싸 json 키를 얻는다."""
    got = ledger_rows(ctx, f"select * from ({sql}) __c right join (select 1) __one on true limit 1")
    return [k for k in (got[0].keys() if got else []) if k != "?column?"]


def _norm(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, int):
        return float(v)
    return v


def _num(v):
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    return v


def kpi_def(ctx: Context, kpi: str) -> dict:
    cat = spec(ctx)["_catalog"]
    k = next((x for x in cat["kpis"] if x["id"] == kpi), None)
    if k is None:
        raise ToolError("unknown_kpi", f"KPI {kpi}는 KPI 카탈로그에 없음 — 산식을 만들지 않는다",
                        available=[f"{x['id']} {x['name']}" for x in cat["kpis"]])
    return k


def _period_rows(rows: list[dict], period: str | None) -> list[dict]:
    if not period:
        return rows
    hit = [r for r in rows if str(r["period"]) == period]
    return hit or [r for r in rows if str(r["period"]).startswith(period)]


def _prov(ctx: Context, k: dict, res: dict) -> dict:
    sp = spec(ctx)
    return {"kpi": k["id"], "name": k["name"], "formula": k["formula"], "unit": k["unit"], "definition": k["definition"],
            "catalog": sp["catalog"], "data": "원장(조회 계정 + 범위 RLS) — " + ", ".join(k.get("nouns") or []),
            "override": "결정 카드 산식(원장 기준)" if k["id"] in (sp.get("overrides") or {}) else "S1 산식 그대로",
            "as_of": res["as_of"], "note": (sp.get("expected_diff") or {}).get(k["id"], ""),
            "columns": columns(k)}


def columns(k: dict) -> dict:
    """행 키(period·dim·value·num·den·note) → 화면 표시 이름 — S1 KPI 정의서의 dims·단위·분자/분모 표기.
    행 키 자체는 도구 계약이라 바꾸지 않고, 이름만 provenance로 함께 준다(UI 머리글·LLM 답변 용어)."""
    dims = k.get("dims") or []
    short = k["name"].split("(")[0].split(" — ")[-1].strip()
    return {"period": "기간", "dim": dims[0] if dims else "구분", "value": f"{short}({k['unit']})",
            "num": k.get("num_label") or "분자", "den": k.get("den_label") or "분모", "note": "비고"}


def get_kpi(ctx: Context, kpi: str, period: str | None = None) -> dict:
    k = kpi_def(ctx, kpi)
    res = compute(ctx)
    rows = _period_rows(res["rows"][kpi], period)
    return result(rows, _prov(ctx, k, res), ctx.scope.describe(), False)


def kpi_breakdown(ctx: Context, kpi: str, by: str, period: str | None = None) -> dict:
    k = kpi_def(ctx, kpi)
    label = BY.get(by, by)
    dims = k.get("dims") or []
    native = dims[0] if dims else ""
    if label != native:
        raise ToolError("invalid_args", f"{kpi}의 산식은 '{native}'별로 계산된다 — 다른 차원({label})은 산식에 없음",
                        supported=[b for b, v in BY.items() if v == native] or [native])
    res = compute(ctx)
    rows = [r for r in _period_rows(res["rows"][kpi], period) if r["dim"] not in TOTALS]
    return result(rows, {**_prov(ctx, k, res), "by": by}, ctx.scope.describe(), False)


TOOLS = {"get_kpi": get_kpi, "kpi_breakdown": kpi_breakdown}
