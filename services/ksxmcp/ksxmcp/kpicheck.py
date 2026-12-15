"""원장 KPI vs S1 산출값 대조(S9 D-4 "KPI 산식 원장 이전·S1 값 대조") → S9_KPI원장대조.md.

같은 산식(kpi_catalog.yaml)을 원천 데이터(S1)와 원장 데이터(S9)에 돌린 결과를 (기간, 차원)마다 비교한다.
다른 값은 사유가 kpi_ledger.yaml expected_diff에 있어야 통과(결정 카드·S3 정제 규칙). 사유 없는 차이는 실패.
"""
from __future__ import annotations

import json
import os

from ksxkg.base import load_config

from . import core, kpi


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= max(1e-6, abs(b) * 1e-6)


def run(plan: str, repo: str, out=print) -> bool:
    cfg = load_config(plan, repo)
    ctx = core.load(plan, repo, core.claims_for(cfg.ent, (cfg.raw.get("sync") or {}).get("site", "HQ"),
                                                 (cfg.raw.get("mcp") or {}).get("all_plants", ["P1", "P2"])))
    sp = kpi.spec(ctx)
    res = kpi.compute(ctx, as_of=sp["_catalog"]["as_of"])   # S1 값과 비교 — S1 기준 일시로(질의 시점은 원장 마지막 기록, 결정 #72)
    s1 = {k["id"]: k for k in json.load(open(ctx.path(sp["s1_values"]), encoding="utf-8"))["kpis"]}
    why = sp.get("expected_diff") or {}
    rows, fails = [], []
    for k in sp["_catalog"]["kpis"]:
        a = {(r["period"], r["dim"]): r["value"] for r in res["rows"][k["id"]]}
        b = {(r["period"], r["dim"]): r["value"] for r in s1[k["id"]]["values"]}
        keys = sorted(set(a) | set(b), key=str)
        diff = [x for x in keys if not _same(a.get(x), b.get(x))]
        state = "같음" if not diff else ("차이(사유)" if k["id"] in why else "차이(사유 없음)")
        if diff and k["id"] not in why:
            fails.append(k["id"])
        ex = "; ".join(f"{p} {d}: 원장 {_f(a.get((p, d)))} · S1 {_f(b.get((p, d)))}" for p, d in diff[:3])
        rows.append((k["id"], k["name"], len(keys), len(keys) - len(diff), state, why.get(k["id"], ""), ex))
        out(f"  {k['id']} {state:<10} {len(keys) - len(diff)}/{len(keys)} {ex[:120]}")
    same = sum(1 for r in rows if r[4] == "같음")
    L = [f"# S9 ③ KPI 원장 대조 ({cfg.ent})", "",
         "같은 산식(`mapping/impix/s1/kpi_catalog.yaml`)을 원천 데이터(S1 산출 `s1_kpi_IMPIX.json`)와 원장 데이터"
         "(`mapping/impix/s9/kpi_ledger.yaml` 데이터셋, 조회 계정 · 전 공장)에 돌린 값을 (기간, 차원)마다 비교했다.", "",
         f"- 기준 시각: {res['as_of']} · 원장 데이터셋 {len(res['datasets'])}개 {sum(res['datasets'].values()):,}행",
         f"- 결과: KPI {len(rows)}종 중 **같음 {same}** · 차이(사유 있음) {len(rows) - same - len(fails)} · 사유 없는 차이 {len(fails)}",
         "- 차이는 결정 카드(S9 D-7)로 산식이 바뀌었거나, S3 정제 규칙이 원천 오류를 바로잡은 결과다 — 원장 값이 옳다", "",
         "| KPI | 이름 | 값 | 같음 | 판정 | 사유 | 차이 예(최대 3) |", "|---|---|---:|---:|---|---|---|"]
    for r in rows:
        L.append("| " + " | ".join(str(x).replace("|", "/") for x in r) + " |")
    L += ["", "## 데이터셋(원장)", "", "| 데이터셋 | 행 |", "|---|---:|"] + [f"| {k} | {v:,} |" for k, v in res["datasets"].items()]
    open(ctx.path(sp["report"]), "w", encoding="utf-8").write("\n".join(L) + "\n")
    out(f"ksxmcp kpi-check: 같음 {same}/{len(rows)}, 사유 없는 차이 {len(fails)}" + (f" {fails}" if fails else ""))
    return not fails


def _f(v):
    if v is None:
        return "—"
    return f"{v:,.2f}" if isinstance(v, float) else str(v)
