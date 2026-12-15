"""ksxchat — S9 ④ 대화 서버(GraphRAG, D-10 A안 직접 구현) · 최소 대화 화면(D-11 A안).

  python -m ksxchat serve [--port 8090]                     대화 서버 + 화면(http://localhost:8090)
  python -m ksxchat ask "10월 공정별 PPM은?" --plants P1     명령줄 질문 한 건(로그인 없이 시험용 클레임, 같은 프로세스 도구)
  python -m ksxchat eval --set dev [--limit 30]             평가 세트 실행(evalrun) → out/eval/
  python -m ksxchat models                                   측정 후보 모델 목록(s9_plan chat.llm.models)
  python -m ksxchat recheck out/chat/2026-12-10.jsonl        기록의 답을 지금 검사기로 다시 검사(결정 #70)
  python -m ksxchat ground "질문" [--plants P1,P2]             질문 연결 결과(부분 그래프) 보기(결정 #75 P1) — --json이면 전체

LLM: KSX_LLM_URL(기본 chat.llm.url) · KSX_LLM_MODEL(기본 chat.llm.model). GPU 서버는 infra/gpu/runpod/gpu.sh llm …
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ksxchat")
    ap.add_argument("cmd", choices=["serve", "ask", "eval", "models", "recheck", "ground"])
    ap.add_argument("text", nargs="*")
    ap.add_argument("--plan", default=os.environ.get("S5_PLAN") or "mapping/impix/s9_plan.yaml")
    ap.add_argument("--repo", default=os.getcwd())
    ap.add_argument("--port", type=int, default=int(os.environ.get("KSX_CHAT_PORT", "8090")))
    ap.add_argument("--host", default=os.environ.get("KSX_CHAT_HOST", "127.0.0.1"))
    ap.add_argument("--plants", default="P1,P2")
    ap.add_argument("--set", default="dev", choices=["dev", "isolation", "causal", "holdout"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--model")
    ap.add_argument("--json", action="store_true", help="ground: 부분 그래프 전체(JSON)")
    ap.add_argument("--i-know", action="store_true", help="홀드아웃 실행 확인(⑤ 최종 측정에서 한 번)")
    a = ap.parse_args(argv)
    if a.plan.endswith(("s5_plan.yaml", "s6_plan.yaml", "s7_plan.yaml", "s8_plan.yaml")):
        a.plan = "mapping/impix/s9_plan.yaml"
    if a.model:
        os.environ["KSX_LLM_MODEL"] = a.model
    from .config import load
    if a.cmd == "recheck":
        from .recheck import run as recheck
        s = asyncio.run(recheck(a.plan, a.repo, a.text))
        print(json.dumps(s, ensure_ascii=False))
        return 0
    a.text = " ".join(a.text) if a.text else None
    if a.cmd == "ground":
        from .hub import LocalHub
        cc = load(a.plan, a.repo)
        plants = [p for p in a.plants.split(",") if p]
        hub = LocalHub(a.plan, a.repo, {"enterpriseId": cc.ent, "siteId": cc.site, "plants": plants, "roles": []})
        values = []
        try:                                               # 개체 색인(nodes) 후보 — 임베딩 서버가 있을 때만
            from .config import hint_fn
            fn = hint_fn(a.plan, a.repo)
            if fn:
                values = [h[2:].split("(")[0] for h in fn(a.text or "", plants) if h.startswith("값 ")]
        except Exception:  # noqa: BLE001
            pass
        out = asyncio.run(hub.call("ksx-ontology", "ground_question", {"question": a.text or "", "values": values}))
        if "error" in out:
            print(json.dumps(out["error"], ensure_ascii=False))
            return 1
        prov = out.get("provenance") or {}
        if a.json:
            print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
        else:
            print(f"질문: {a.text}\n낱말: {', '.join(prov.get('terms') or [])}" + (f"\n색인 후보: {', '.join(values)}" if values else ""))
            print(prov.get("text") or "(연결 없음)")
            for n in prov.get("notes") or []:
                print("※ " + n)
        return 0
    if a.cmd == "models":
        cc = load(a.plan, a.repo)
        for k, v in ((cc.raw.get("chat") or {}).get("llm", {}).get("models") or {}).items():
            print(f"{k:<28} {v.get('gpu', ''):<6} {v.get('hf', '')}  ({v.get('license', '')})")
        return 0
    if a.cmd == "serve":
        import uvicorn

        from .app import build
        cc = load(a.plan, a.repo)
        print(f"대화 서버 http://{a.host}:{a.port} — 모델 {cc.llm.model} @ {cc.llm.url}, 도구 {cc.hub}, 기준 시각 {cc.as_of}")
        uvicorn.run(build(cc), host=a.host, port=a.port, log_level="warning")
        return 0
    if a.cmd == "ask":
        from .hub import LocalHub
        from .pipeline import Pipeline
        cc = load(a.plan, a.repo)
        plants = [p for p in a.plants.split(",") if p]
        hub = LocalHub(a.plan, a.repo, {"enterpriseId": cc.ent, "siteId": cc.site, "plants": plants, "roles": []})
        p = Pipeline(cc.llm, hub, {"enterprise": cc.ent, "site": cc.site, "plants": plants}, cc.as_of, cc.settings, a.repo, None, cc.ent)

        async def go():
            async for ev in p.run(a.text or ""):
                t = ev["type"]
                if t == "tool_call":
                    print(f"\n  → [R{ev['n']}] {ev['server']}.{ev['tool']} {json.dumps(ev['args'], ensure_ascii=False)}")
                elif t == "tool_result":
                    print(f"    {ev['row_count']}행" + (f" 오류 {ev['error']['code']}: {ev['error']['message'][:120]}" if ev.get("error") else ""))
                elif t == "delta":
                    print(ev["text"], end="", flush=True)
                elif t == "discard":
                    print("\n  (초안 폐기)")
                elif t == "final":
                    m = ev["metrics"]
                    print(f"\n\n[{'근거 확인' if ev['verified'] else '확정 못 함'}] 도구 {m['tool_calls']}회 · 첫 글자 "
                          f"{(m['ttft_ms'] or 0) / 1000:.1f}초 · 전체 {m['total_ms'] / 1000:.1f}초 · {ev['check'].get('problems') or ''}")
            return 0
        return asyncio.run(go())
    if a.cmd == "eval":
        if a.set == "holdout" and not a.i_know:
            print("홀드아웃은 ⑤ 최종 측정에서 한 번만 — 실행하려면 --i-know")
            return 2
        from .evalrun import run
        s = asyncio.run(run(a.plan, a.repo, a.set, a.limit, a.only))
        print(json.dumps(s, ensure_ascii=False))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
