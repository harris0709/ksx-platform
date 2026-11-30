"""ksxmcp — S9 ③ MCP 도구 서버 5개(도구 17종)와 시험.

  python -m ksxmcp serve ksx-ledger                        MCP 서버(stdio) — KSX_CLAIMS(검증된 클레임 JSON) 필수
  python -m ksxmcp call ksx-kpi.get_kpi '{"kpi":"QM05","period":"2026-10"}' --plants P1
  python -m ksxmcp contract [--only TC-KPI-01 ksx-docs]   도구 계약 시험 → S9_도구계약결과.md
  python -m ksxmcp kpi-check                               원장 KPI vs S1 산출값 대조 → S9_KPI원장대조.md
  python -m ksxmcp tools                                   서버·도구 목록

계획: --plan 또는 S5_PLAN(기본 mapping/impix/s9_plan.yaml). 저장소: 현재 디렉터리(/repo).
"""
from __future__ import annotations

import argparse
import json
import os
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ksxmcp")
    ap.add_argument("cmd", choices=["serve", "call", "contract", "kpi-check", "tools"])
    ap.add_argument("target", nargs="?")
    ap.add_argument("args", nargs="?", default="{}")
    ap.add_argument("--plan", default=os.environ.get("S5_PLAN") or "mapping/impix/s9_plan.yaml")
    ap.add_argument("--repo", default=os.getcwd())
    ap.add_argument("--plants", default="P1,P2", help="call: 시험용 클레임의 공장(쉼표)")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args(argv)
    if a.plan.endswith(("s5_plan.yaml", "s6_plan.yaml", "s7_plan.yaml", "s8_plan.yaml")):
        a.plan = "mapping/impix/s9_plan.yaml"
    from . import contract, core, registry
    if a.cmd == "serve":
        from .server import serve
        serve(a.target, a.plan, a.repo)
        return 0
    if a.cmd == "tools":
        for s, ts in registry.schemas(a.repo).items():
            print(f"{s}: {', '.join(ts)}")
        return 0
    if a.cmd == "call":
        from ksxkg.base import load_config
        cfg = load_config(a.plan, a.repo)
        ctx = core.load(a.plan, a.repo, core.claims_for(cfg.ent, (cfg.raw.get("sync") or {}).get("site", "HQ"),
                                                         [p for p in a.plants.split(",") if p]))
        print(json.dumps(registry.call(ctx, a.target, json.loads(a.args)), ensure_ascii=False, indent=1, default=str))
        return 0
    if a.cmd == "contract":
        return 0 if contract.run(a.plan, a.repo, a.only) else 1
    if a.cmd == "kpi-check":
        from .kpicheck import run
        return 0 if run(a.plan, a.repo) else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
