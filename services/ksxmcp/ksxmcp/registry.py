"""도구 목록 — 서버 5개 · 도구 23종(S9 D-4·D-9, #69 추론 사건). 스키마: S4 생성분(ontology·ledger) + S9 작성분(schemas/s9_tools.json).

call(ctx, "ksx-ledger.sql_query", args) — 인자 검증(JSON Schema) → 도구 실행 → {rows, provenance, scope, truncated}
오류는 {"error": {code, message, …}} — code는 계약 오류 코드(invalid_args·unknown_kpi·scope_denied·write_denied·not_found·unavailable).
"""
from __future__ import annotations

import json
import os
import re
import time

import jsonschema

from . import docs, kpi, ledger, ontology, timeseries
from .core import Context, ToolError

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODULES = {"ksx-ontology": ontology, "ksx-ledger": ledger, "ksx-kpi": kpi, "ksx-timeseries": timeseries, "ksx-docs": docs}
S4 = {"ksx-ontology": "ontologies/catalog/tools/ksx-ontology.json", "ksx-ledger": "ontologies/catalog/tools/ksx-ledger.json"}


def schemas(repo: str) -> dict[str, dict[str, dict]]:
    """{서버: {도구: {name, description, inputSchema}}}."""
    out: dict[str, dict[str, dict]] = {s: {} for s in MODULES}
    for srv, p in S4.items():
        for t in json.load(open(os.path.join(repo, p), encoding="utf-8"))["tools"]:
            out[srv][t["name"]] = t
    extra = json.load(open(os.path.join(HERE, "schemas", "s9_tools.json"), encoding="utf-8"))["servers"]
    for srv, ts in extra.items():
        for t in ts:
            out[srv][t["name"]] = t
    for srv, mod in MODULES.items():                       # 스키마와 구현이 짝이 맞아야 한다
        miss = set(out[srv]) ^ set(mod.TOOLS)
        if miss:
            raise RuntimeError(f"{srv}: 스키마·구현 불일치 {sorted(miss)}")
    return out


def lenient(srv: str, args: dict) -> dict:
    """대소문자만 고친다(kpi "qm05" → "QM05"). "EQ01 CycleTimeAverage"처럼 이름을 붙인 것은 고치지 않는다 —
    뜻이 다른 KPI로 바뀔 수 있어(사이클타임 ≠ EQ01) 스키마 오류로 돌려보내고 모델이 목록에서 다시 고르게 한다."""
    k = args.get("kpi")
    if srv == "ksx-kpi" and isinstance(k, str) and re.fullmatch(r"[A-Za-z]{2}\d{2}", k.strip()) and k != k.strip().upper():
        args = {**args, "kpi": k.strip().upper()}
    return args


def call(ctx: Context, tool: str, args: dict) -> dict:
    srv, _, name = tool.partition(".")
    sch = ctx.cache.setdefault("_schemas", None) or schemas(ctx.repo)
    ctx.cache["_schemas"] = sch
    t0 = time.time()
    try:
        if srv not in sch or name not in sch[srv]:
            raise ToolError("invalid_args", f"도구 {tool} 없음", available=[f"{s}.{n}" for s in sch for n in sch[s]])
        args = lenient(srv, args or {})
        try:
            jsonschema.validate(args, sch[srv][name]["inputSchema"])
        except jsonschema.ValidationError as e:
            raise ToolError("invalid_args", f"인자 오류: {e.message}", path=list(e.path)) from None
        out = MODULES[srv].TOOLS[name](ctx, **(args or {}))
    except ToolError as e:
        out = e.as_dict()
    out["elapsed_ms"] = int((time.time() - t0) * 1000)
    return out
