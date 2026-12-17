"""검사기 재검사 — 대화 기록(out/chat/{날짜}.jsonl)의 답을 지금 검사기로 다시 검사해 이전 판정과 비교(원칙 E1·E2, 결정 #70).

  python -m ksxchat recheck out/chat/2026-12-10.jsonl [다른 기록 …]   → out/eval/recheck_{시각}.md

기록에는 도구 결과의 행이 없다(행 수만) — 기록된 도구 호출(인자 그대로)을 지금 원장에 다시 실행해 근거를 만든다.
원장이 기록 뒤에 고쳐졌으면 근거가 달라질 수 있어, 재실행이 오류가 난 호출은 따로 센다.
모델·질문마다 가장 늦은 기록 하나를 쓴다. 검사한 글은 통과한 답이면 답, 막힌 답이면 마지막 초안(확정 못 함 안내가 아니라 모델의 답).
답 일치는 지금 정답(answers.json)으로 이전 답·새 답을 같은 채점기로 잰다 — 검사 판정만 바뀐 효과를 본다.
"""
from __future__ import annotations

import json
import os
import re
import time

from ksxkg import evalset
from ksxkg.base import load_config

from . import check as chk
from .config import load as load_chat
from .evalrun import score
from .hub import LocalHub
from .pipeline import FALLBACK


def _key(q: str) -> str:
    """질문 문구 비교 — 괄호 안 원천 코드("보류(H)", "알람(A101)")를 뺀 문구(결정 #66에서 질문 문구에서 뺌)."""
    return re.sub(r"\s+", "", re.sub(r"\([^)]*\)", "", q or ""))


def latest(paths: list[str]) -> list[dict]:
    """모델·질문마다 가장 늦은 기록(도구를 부른 것만)."""
    last: dict = {}
    for p in paths:
        for line in open(p, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not r.get("tools"):
                continue
            k = ((r.get("metrics") or {}).get("model"), r.get("question"))
            if k not in last or r["at"] >= last[k]["at"]:
                last[k] = r
    return sorted(last.values(), key=lambda r: ((r.get("metrics") or {}).get("model") or "", r["at"]))


async def run(plan: str, repo: str, paths: list[str], out=print) -> dict:
    cc = load_chat(plan, repo)
    cfg = load_config(plan, repo)
    answers = json.load(open(os.path.join(repo, cfg.raw["eval"]["answers"]), encoding="utf-8"))
    allq = evalset.load_all(cfg)
    qmap = {_key(q["question"]): q for q in allq["s1"] + allq["dev_new"]}
    hubs: dict = {}
    rows, rerun_err = [], 0
    for r in latest(paths):
        plants = sorted((r.get("scope") or {}).get("plants") or ["P1", "P2"])
        if tuple(plants) not in hubs:
            hubs[tuple(plants)] = LocalHub(plan, repo, {"enterpriseId": cc.ent, "siteId": cc.site, "plants": plants, "roles": []})
        hub = hubs[tuple(plants)]
        sources = []
        for t in r["tools"]:
            if t.get("error"):
                outp = {"error": t["error"]}
            else:
                outp = await hub.call(t["server"], t["tool"], t.get("args") or {})
                if "error" in outp:
                    rerun_err += 1
            sources.append({"n": t["n"], "server": t["server"], "tool": t["tool"], "args": t.get("args") or {},
                            "rows": outp.get("rows") or [], "provenance": outp.get("provenance"), "error": outp.get("error"),
                            "truncated": outp.get("truncated")})
        text = r["answer"] if r.get("verified") else ((r.get("drafts") or [{}])[-1].get("text") or "")
        # 결정 #89 ⑦: 파이프라인과 같은 최종 판정 — 마지막 답 → 앞선 초안 순, 통과 못 하면 결론 밖 문제 문장만 빼서(settle)
        cands = [text] + [d.get("text") or "" for d in (r.get("drafts") or [])]
        new = chk.settle([chk.normalize(t) for t in cands], sources, r["question"])
        q = qmap.get(_key(r["question"]))
        a_old = a_new = None
        if q and q["id"] in answers:
            fin_old = {"answer": r["answer"], "verified": r.get("verified"), "metrics": r.get("metrics")}
            fin_new = {"answer": new["text"] if new["ok"] else FALLBACK.format(problems="; ".join(new["problems"]),
                                                                               errors=chk.failure_note(sources)),
                       "verified": new["ok"], "metrics": r.get("metrics")}
            a_old = score(q, fin_old, [], answers).get("answer_ok")
            a_new = score(q, fin_new, [], answers).get("answer_ok")
        rows.append({"model": (r.get("metrics") or {}).get("model"), "id": q["id"] if q else "?", "retired": bool(q and q.get("retired")),
                     "question": r["question"], "old": bool(r.get("verified")), "new": new["ok"], "a_old": a_old, "a_new": a_new,
                     "old_problems": (r.get("check") or {}).get("problems") or [], "problems": new["problems"],
                     "notes": new.get("notes") or [], "attached": new.get("attached") or []})
    for h in hubs.values():
        await h.close()
    s = summarize(rows, rerun_err)
    write(repo, s, rows)
    return s


def summarize(rows: list[dict], rerun_err: int) -> dict:
    by: dict = {}
    for x in rows:
        if x["retired"]:
            continue
        m = by.setdefault(x["model"], {"n": 0, "old": 0, "new": 0, "freed_ok": 0, "freed_wrong": 0, "freed_unscored": 0, "newly_blocked": 0,
                                       "a_old": 0, "a_new": 0, "attached": 0})
        m["n"] += 1
        m["old"] += x["old"]
        m["new"] += x["new"]
        m["a_old"] += bool(x["a_old"])
        m["a_new"] += bool(x["a_new"])
        m["attached"] += bool(x["attached"])
        if x["new"] and not x["old"]:
            m["freed_ok" if x["a_new"] else ("freed_unscored" if x["a_new"] is None else "freed_wrong")] += 1
        if x["old"] and not x["new"]:
            m["newly_blocked"] += 1
    return {"models": by, "rerun_errors": rerun_err}


def write(repo: str, s: dict, rows: list[dict]):
    d = os.path.join(repo, "out", "eval")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, f"recheck_{time.strftime('%Y%m%d-%H%M')}.md")
    o = lambda v: {True: "O", False: "X", None: "—"}[v]  # noqa: E731
    L = ["# 검사기 재검사 — 이전 판정 vs 지금 검사기(결정 #70, 원칙 E1·E2)", "",
         f"도구 재실행 오류 {s['rerun_errors']}건(원장이 기록 뒤에 바뀐 호출). 퇴역 문항은 집계에서 뺌.", "",
         "| 모델 | 문항 | 검사 통과 이전→지금 | 새로 통과(답 맞음 / 틀림 / 미채점) | 새로 막힘 | 답 일치 이전→지금 | 번호를 붙인 답 |",
         "|---|---:|---|---|---:|---|---:|"]
    for m, v in s["models"].items():
        L.append(f"| {m} | {v['n']} | {v['old']} → {v['new']} | {v['freed_ok']} / {v['freed_wrong']} / {v['freed_unscored']} | "
                 f"{v['newly_blocked']} | {v['a_old']} → {v['a_new']} | {v['attached']} |")
    L += ["", "## 판정이 바뀐 답", "", "| 모델 | ID | 검사 | 답 | 이전 사유 | 지금 사유·알림 | 붙인 번호 |", "|---|---|---|---|---|---|---|"]
    cut = lambda xs: "; ".join(xs)[:160].replace("|", "/")  # noqa: E731
    for x in rows:
        if x["old"] == x["new"] and not x["attached"]:
            continue
        att = "; ".join(f"{a['why']} {''.join(f'R{c}' for c in a['cites'])}" for a in x["attached"])
        L.append(f"| {x['model']} | {x['id']}{' (퇴역)' if x['retired'] else ''} | {o(x['old'])}→{o(x['new'])} | "
                 f"{o(x['a_old'])}→{o(x['a_new'])} | {cut(x['old_problems'])} | {cut(x['problems'] + x['notes'])} | {att} |")
    L += ["", "## 지금도 막힌 답", "", "| 모델 | ID | 답(지금 채점) | 사유 |", "|---|---|---|---|"]
    for x in rows:
        if not x["new"] and not x["retired"]:
            L.append(f"| {x['model']} | {x['id']} | {o(x['a_new'])} | {cut(x['problems'])} |")
    open(path, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print(f"재검사 결과: {os.path.relpath(path, repo)}")
