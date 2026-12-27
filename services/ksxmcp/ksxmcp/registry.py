"""도구 목록 — 서버 5개 · 도구 26종(S9 D-4·D-9, #69 추론 사건, #75 질문 연결 — 해석 단계 전용, #144 LOT 추적 묶음, #148 오더 진행 묶음). 스키마: S4 생성분(ontology·ledger) + S9 작성분(schemas/s9_tools.json).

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


QTY = re.compile(r"\d[\d,.]*\s*(EA|ea|개|PCS|pcs|kg|KG|g|t|톤|L|ℓ|m|mm|분|시간|초|일|%)")


def drop_nulls(args: dict) -> dict:
    """원칙 G-1(결정 #73): 선택 인자에 준 null은 주지 않은 것으로 본다. OpenAI 엄격 함수 호출 형식으로 배운 모델(gpt-oss)은
    고르지 않은 대안 인자를 null로 적는다(lotID/itemID 중 itemID: null, equipmentID/errorCode 중 errorCode: null — 로그 9건).
    JSON 스키마에서 null은 '생략'이 아니라 다른 타입이라 인자 오류가 났다. 필수 인자의 null은 지운 뒤 '필수 인자 없음'으로 그대로 돌려보낸다."""
    return {k: v for k, v in (args or {}).items() if v is not None}


def quantity_as_id(args: dict) -> tuple[str, str] | None:
    """원칙 G-1b(결정 #73): 숫자+단위(200EA·50kg·30분)는 수량이지 식별자가 아니다 — ID 인자(…ID)에 온 수량 표기를 찾는다.
    6회차 Q-SC02-18: '하우징 LOT 200EA'의 200EA를 lotID로 넘김. 원장 ID는 문자로 시작(H261005A1·EQ-003-01·MO261005001)."""
    for k, v in (args or {}).items():
        if k.endswith("ID") and isinstance(v, str) and QTY.fullmatch(v.strip()):
            return k, v
    return None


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
        args = lenient(srv, drop_nulls(args))
        qa = quantity_as_id(args)
        if qa:
            raise ToolError("invalid_args", f"{qa[0]}={qa[1]!r}은(는) 수량(숫자+단위)이지 식별자가 아닙니다 — "
                            f"ID를 모르면 {qa[0]}을(를) 빼고 품목·기간 등 다른 인자로 조회하세요", path=[qa[0]])
        try:
            jsonschema.validate(args, sch[srv][name]["inputSchema"])
        except jsonschema.ValidationError as e:
            raise ToolError("invalid_args", f"인자 오류: {e.message}", path=list(e.path)) from None
        out = MODULES[srv].TOOLS[name](ctx, **(args or {}))
    except ToolError as e:
        out = e.as_dict()
    out["elapsed_ms"] = int((time.time() - t0) * 1000)
    return out
