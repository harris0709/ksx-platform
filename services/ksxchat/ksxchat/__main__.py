"""ksxchat — S9 ④ 대화 서버(GraphRAG, D-10 A안 직접 구현) · 최소 대화 화면(D-11 A안).

  python -m ksxchat serve [--port 8090]                     대화 서버 + 화면(http://localhost:8090)
  python -m ksxchat ask "10월 공정별 PPM은?" --plants P1     명령줄 질문 한 건(로그인 없이 시험용 클레임, 같은 프로세스 도구)
  python -m ksxchat eval --set dev [--limit 30]             평가 세트 실행(evalrun) → out/eval/
  python -m ksxchat models                                   측정 후보 모델 목록(s9_plan chat.llm.models)
  python -m ksxchat recheck out/chat/2026-12-10.jsonl        기록의 답을 지금 검사기로 다시 검사(결정 #70)
  python -m ksxchat ground "질문" [--plants P1,P2]             질문 연결 결과(부분 그래프) 보기(결정 #75 P1) — --json이면 전체
  python -m ksxchat ground --set dev --only Q-SC01-03 …      평가 문항의 질문 연결을 한꺼번에 → out/ground/(LLM 없이, 홀드아웃 제외)
  python -m ksxchat mockllm [--port 8000]                    모의 LLM(OpenAI 호환) — 실제 API 없이 대화 배관·콘솔 화면 시험(결정 #122)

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
    ap.add_argument("cmd", choices=["serve", "ask", "eval", "models", "recheck", "ground", "evaldiff", "probe", "judge", "mockllm"])
    ap.add_argument("text", nargs="*")
    ap.add_argument("--plan", default=os.environ.get("S5_PLAN") or "mapping/impix/s9_plan.yaml")
    ap.add_argument("--repo", default=os.getcwd())
    ap.add_argument("--port", type=int, default=int(os.environ.get("KSX_CHAT_PORT", "8090")))
    ap.add_argument("--host", default=os.environ.get("KSX_CHAT_HOST", "127.0.0.1"))
    ap.add_argument("--plants", default="P1,P2")
    ap.add_argument("--set", default="dev", choices=["dev", "isolation", "causal", "holdout"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--concurrency", type=int, default=1, help="eval: 동시 요청 수(부하 시험, D-6 동시 10)")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--model")
    ap.add_argument("--json", action="store_true", help="ground: 부분 그래프 전체(JSON)")
    ap.add_argument("--i-know", action="store_true", help="홀드아웃 실행 확인(⑤ 최종 측정에서 한 번)")
    ap.add_argument("--until", help="judge: 이 시각(ISO)까지의 기록만 — 같은 날 기록 파일에 두 회차가 있을 때")
    ap.add_argument("--since", help="judge: 이 시각(ISO)부터의 기록만")
    ap.add_argument("--all", action="store_true", help="judge: 수치 문항도 판정(규칙 채점기와 비교)")
    ap.add_argument("--judge-model", help="judge: 판정 모델(모델 표 이름, 기본 eval.judge.model)")
    ap.add_argument("--labeled", action="store_true", help="judge: 보정 — 사람 판정(judge_labels.yaml)이 붙은 답만 모든 회차에서 판정")
    a = ap.parse_args(argv)
    if a.plan.endswith(("s5_plan.yaml", "s6_plan.yaml", "s7_plan.yaml", "s8_plan.yaml")):
        a.plan = "mapping/impix/s9_plan.yaml"
    if a.model:
        os.environ["KSX_LLM_MODEL"] = a.model
    if a.cmd == "mockllm":                          # 플랫폼 P2: 설정(plan)·원장 없이 뜬다
        from .mockllm import serve as mock_serve
        mock_serve(a.host, a.port if a.port != 8090 else 8000)
        return 0
    from .config import load
    if a.cmd == "recheck":
        from .recheck import run as recheck
        s = asyncio.run(recheck(a.plan, a.repo, a.text))
        print(json.dumps(s, ensure_ascii=False))
        return 0
    if a.cmd == "judge":                            # 결정 #93: 기록된 답을 판정 모델로 다시 판정(측정 없이)
        from .judgerun import run as judge_run
        s = asyncio.run(judge_run(a.plan, a.repo, a.text, a.until, a.since, a.all, a.judge_model, a.labeled))
        print(json.dumps(s, ensure_ascii=False))
        return 0
    if a.cmd == "evaldiff":                         # 결정 #78-4: 두 회차의 같은 답 수·정오가 바뀐 문항
        from .evalrun import diff_runs
        if len(a.text) != 2:
            print("evaldiff <결과A.jsonl> <결과B.jsonl>")
            return 2
        d = diff_runs(*a.text)
        print(f"문항 {d['n']} · 같은 답 {d['same']} · 정답 {d['ok_a']} → {d['ok_b']}")
        for i, x, y in d["flips"]:
            print(f"  {i:<12} {'OK' if x else 'NG'} → {'OK' if y else 'NG'}")
        return 0
    a.text = " ".join(a.text) if a.text else None
    if a.cmd == "ground" and a.only:
        return ground_report(a)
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
    if a.cmd == "probe":                            # 결정 #80: 도구 호출 확인(상용 API 상한 측정 전)
        from .llm import probe
        cc = load(a.plan, a.repo)
        r = probe(cc.llm)
        print(f"모델 {cc.llm.model} @ {cc.llm.url} — 키 {'있음' if cc.llm.api_key else '없음'}")
        print(json.dumps(r, ensure_ascii=False))
        print("도구 호출 OK" if r.get("ok") else "도구 호출 안 됨 — 이 모델은 측정할 수 없음(오류·문장 답 확인)")
        return 0 if r.get("ok") else 1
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
        p = Pipeline(cc.llm, hub, {"enterprise": cc.ent, "site": cc.site, "plants": plants}, cc.as_of, cc.settings, a.repo, None, cc.ent, cc.tool_llm)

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
        s = asyncio.run(run(a.plan, a.repo, a.set, a.limit, expand_only(a.only, a.repo), concurrency=a.concurrency))
        print(json.dumps(s, ensure_ascii=False))
        return 0
    return 2




def expand_only(only, repo: str):
    """--only @표본파일 — 파일의 #가 아닌 줄의 문항 ID(공백 구분)를 읽는다(결정 #108 표본 파일 형식)."""
    if not only:
        return only
    out = []
    for x in only:
        if x.startswith("@"):
            path = x[1:] if os.path.isabs(x[1:]) else os.path.join(repo, x[1:])
            for line in open(path, encoding="utf-8"):
                line = line.split("#", 1)[0]
                out += [t for t in line.replace(",", " ").split() if t]
        else:
            out.append(x)
    return out


def ground_report(a) -> int:
    """평가 문항의 질문 연결 결과를 한 파일로(결정 #75 P1 — LLM 없이 연결 품질을 먼저 본다). 홀드아웃은 보지 않는다(H4)."""
    import time
    from ksxkg.base import load_config

    from .config import load
    from .evalrun import items_for
    from .hub import LocalHub
    if a.set == "holdout":
        print("홀드아웃 문항의 질문 연결은 보지 않습니다(원칙 H4)")
        return 2
    cc, cfg = load(a.plan, a.repo), load_config(a.plan, a.repo)
    qs = [q for q in items_for(cfg, a.set) if q["id"] in set(a.only)]
    hubs: dict = {}
    os.makedirs(os.path.join(a.repo, "out", "ground"), exist_ok=True)
    path = os.path.join(a.repo, "out", "ground", f"ground_{a.set}_{time.strftime('%Y%m%d-%H%M')}.md")
    lines = [f"# 질문 연결 결과 — {a.set} {len(qs)}건 ({time.strftime('%Y-%m-%d %H:%M')})", ""]
    for q in qs:
        plants = list(q.get("scope") or ["P1", "P2"]) if isinstance(q.get("scope"), list) else ["P1", "P2"]
        key = tuple(plants)
        if key not in hubs:
            hubs[key] = LocalHub(a.plan, a.repo, {"enterpriseId": cc.ent, "siteId": cc.site, "plants": plants, "roles": []})
        t0 = time.time()
        out = asyncio.run(hubs[key].call("ksx-ontology", "ground_question", {"question": q["question"], "values": []}))
        ms = int((time.time() - t0) * 1000)
        row, prov = ((out.get("rows") or [{}])[0], out.get("provenance") or {}) if "error" not in out else ({}, {})
        summ = (f"개체 {len(row.get('entities') or [])} · 관계 {len(row.get('relations') or [])} · SOP {len(row.get('documents') or [])} · "
                f"사건 {[e['rule_id'] for e in row.get('inferred_events') or []]} · 정제 {[c['rule_id'] for c in row.get('cleansing') or []]} · {ms}ms")
        print(f"{q['id']:<10} {summ}" + (f"  오류 {out['error']}" if "error" in out else "") + "".join(f"  ※ {n}" for n in prov.get("notes") or []))
        lines += [f"## {q['id']} — {q['question']}", "", summ, "", "```", prov.get("text") or "(연결 없음)", "```", ""]
        lines += [f"※ {n}" for n in prov.get("notes") or []]
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"→ {os.path.relpath(path, a.repo)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
