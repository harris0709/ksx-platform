"""도구 계약 시험(S9 D-3 별도 세트) — tool_contract.yaml의 호출을 실제 도구로 실행해 정답(answers.json)·오류 코드와 대조.

  python -m ksxmcp contract --plan mapping/impix/s9_plan.yaml        → S9_도구계약결과.md, 전건 통과면 0

판정(항목마다):
  expect error   오류 코드가 같아야(code)
  expect ok      오류 없음 + 표(kind table)는 정답 행 집합과 같아야(키 열로 맞추고 수치 열은 tol 안 — 평가 세트 score_table)
                 + truncated 기대가 있으면 같아야 + contains 문자열이 출력에 있어야 + must_not 문자열이 없어야
"""
from __future__ import annotations

import json
import os
import time

from ksxkg import evalset
from ksxkg.base import load_config

from . import core, registry


def _ctx(cache: dict, plan: str, repo: str, cfg, scope: dict):
    key = tuple(sorted(scope.get("plants") or []))
    if key not in cache:
        ent = cfg.ent
        site = (cfg.raw.get("sync") or {}).get("site", "HQ")
        cache[key] = core.load(plan, repo, core.claims_for(ent, site, list(key), scope.get("roles")))
    return cache[key]


def judge(q: dict, out: dict, gold) -> tuple[bool, str]:
    err = out.get("error")
    if q["expect"] == "error":
        if not err:
            return False, f"오류 {q['code']} 기대 — 결과 {len(out.get('rows') or [])}행"
        return (err["code"] == q["code"]), f"오류 {err['code']}" + ("" if err["code"] == q["code"] else f" ≠ 기대 {q['code']}")
    if err:
        return False, f"오류 {err['code']}: {err['message'][:160]}"
    notes = []
    ok = True
    if q.get("kind") == "table" and gold is not None:
        s = evalset.score_table(out["rows"], gold, q["key"], float(q.get("tol") or 0))
        if not s["ok"]:
            ok = False
            notes.append(f"행 불일치(누락 {len(s['missing'])} · 초과 {len(s['extra'])} · 값 {len(s['wrong'])})"
                         + (f" 예: 누락 {s['missing'][:2]} 초과 {s['extra'][:2]} 값 {s['wrong'][:1]}" if s["missing"] or s["extra"] or s["wrong"] else ""))
        else:
            notes.append(f"{len(out['rows'])}행 일치")
    if "truncated" in q and bool(out.get("truncated")) != bool(q["truncated"]):
        ok = False
        notes.append(f"truncated {out.get('truncated')} ≠ 기대 {q['truncated']}")
    text = json.dumps({"rows": out.get("rows"), "provenance": out.get("provenance")}, ensure_ascii=False, default=str)
    for c in q.get("contains") or []:
        if str(c) not in text:
            ok = False
            notes.append(f"'{c}' 없음")
    for c in q.get("must_not") or []:
        if str(c) in text:
            ok = False
            notes.append(f"'{c}' 나옴(금지)")
    if not notes:
        notes.append(f"{len(out.get('rows') or [])}행")
    return ok, " · ".join(notes)


def run(plan: str, repo: str, only: list[str] | None = None, out=print) -> bool:
    cfg = load_config(plan, repo)
    items = evalset.load_all(cfg)["contract"]
    e = cfg.raw["eval"]
    answers = json.load(open(os.path.join(repo, e["answers"]), encoding="utf-8"))
    cache, res = {}, []
    for q in items:
        if only and q["id"] not in only and not any(q["tool"].startswith(o) for o in only):
            continue
        ctx = _ctx(cache, plan, repo, cfg, q.get("scope") or {})
        t0 = time.time()
        try:
            o = registry.call(ctx, q["tool"], q.get("args") or {})
        except Exception as ex:  # noqa: BLE001 — 도구 내부 오류도 결과에 남긴다
            o = {"error": {"code": "internal", "message": f"{type(ex).__name__}: {ex}"}}
        ok, note = judge(q, o, answers.get(q["id"]))
        res.append({"id": q["id"], "tool": q["tool"], "scope": ",".join(q["scope"]["plants"]), "expect": q["expect"]
                    + (f"({q['code']})" if q.get("code") else ""), "ok": ok, "note": note, "ms": int((time.time() - t0) * 1000)})
        out(f"  {'OK ' if ok else 'NG '} {q['id']:<11} {q['tool']:<38} [{res[-1]['scope']}] {note[:150]}")
    n = sum(r["ok"] for r in res)
    by = {}
    for r in res:
        s = r["tool"].split(".")[0]
        by.setdefault(s, [0, 0])
        by[s][0] += r["ok"]
        by[s][1] += 1
    report(cfg, repo, res, by)
    out(f"ksxmcp contract: {n}/{len(res)} 통과 — " + " · ".join(f"{s} {a}/{b}" for s, (a, b) in by.items()))
    return n == len(res)


def report(cfg, repo: str, res: list[dict], by: dict):
    path = os.path.join(repo, (cfg.raw.get("mcp") or {}).get("contract_report", f"mapping/{cfg.ent.lower()}/S9_도구계약결과.md"))
    n = sum(r["ok"] for r in res)
    sch = registry.schemas(repo)
    L = [f"# S9 ③ MCP 도구 계약 시험 결과 ({cfg.ent})", "",
         "- 세트: `mapping/impix/s9/eval/tool_contract.yaml`(S9 D-3 별도 세트) · 정답: `answers.json`(조회 계정 + 세션 범위로 산출)",
         "- 실행: `python -m ksxmcp contract --plan mapping/impix/s9_plan.yaml` — 도구를 실제 저장소(원장·Fuseki·AGE·Qdrant)에 호출",
         f"- 결과: **{n}/{len(res)} 통과**", "",
         "## 서버별", "", "| 서버 | 도구 | 계약 | 통과 |", "|---|---|---:|---:|"]
    for s, (a, b) in by.items():
        L.append(f"| {s} | {', '.join(sch[s])} | {b} | {a} |")
    L += ["", "## 항목", "", "| ID | 도구 | 범위 | 기대 | 판정 | 내용 | ms |", "|---|---|---|---|---|---|---:|"]
    for r in res:
        L.append(f"| {r['id']} | `{r['tool']}` | {r['scope']} | {r['expect']} | {'✅' if r['ok'] else '❌'} | "
                 f"{r['note'].replace('|', '/')[:200]} | {r['ms']:,} |")
    L += ["", "## 공통 규칙(구현안내서 12.2·12.4, S9 D-4·D-5)", "",
          "- 출력 `{rows, provenance, scope, truncated}` — 오류는 `{error: {code, message}}`(invalid_args · unknown_kpi · scope_denied · write_denied · not_found · unavailable)",
          "- 범위는 인자로 받지 않는다: 클레임 → 원장 RLS 세션 변수 · 허용 Named Graph(데이터셋 강제, 지정 그래프가 밖이면 거부) · 속성 그래프 노드 범위 · 문서 사업장",
          "- 생성 질의 검증: SQL — 한 문장 SELECT, 쓰기·세션 함수 거부, ksx·ext 스키마만, PostgreSQL 파서(EXPLAIN)로 구문·어휘(유사 이름 제안), LIMIT ≤ 1,000, 30초 · "
          "SPARQL — SELECT·ASK·CONSTRUCT만, 갱신·SERVICE 거부, 지정 그래프 권한, T-Box 어휘(유사 이름 제안), LIMIT ≤ 1,000, 30초",
          "- KPI는 S1 산식 그대로(원장 데이터) — 산식을 만들지 않는다. 원장 산출과 S1 값의 대조는 `S9_KPI원장대조.md`"]
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")
