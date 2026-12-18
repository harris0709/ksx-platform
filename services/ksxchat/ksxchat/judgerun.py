"""판정 모델로 기록된 답을 다시 판정(결정 #93) — 측정을 다시 하지 않고 대화 기록의 답 전체를 판정한다.

python -m ksxchat judge out/chat/2026-12-17.jsonl [--until 2026-12-17T20:00:00] [--all]
  → out/eval/judge_<시각>.md: 문항마다 규칙 채점 · 판정 모델 · 사람 판정(judge_labels.yaml) 나란히, 사람 판정과의 일치도(kappa)
홀드아웃은 판정하지 않는다(원칙 H4 — 판정 지시를 다듬는 데 쓰지 않는다).
"""
from __future__ import annotations

import hashlib
import json
import os
import time

import yaml

from .judge import VERSION, Judge, agree, kind_of, needs_judge

LABELS = "mapping/impix/s9/eval/judge_labels.yaml"


def answer_sha(text: str) -> str:
    return hashlib.sha256((text or "").strip().encode()).hexdigest()[:12]


def records(paths: list[str], until: str | None = None, since: str | None = None, every: bool = False) -> list[dict]:
    """모델·질문마다 가장 늦은 기록(도구를 부른 것만) — until·since로 회차를 고른다(같은 날 기록 파일에 두 회차가 있을 때).
    every: 늦은 것만이 아니라 모든 기록(보정 — 사람 판정이 붙은 여러 회차의 답을 함께 판정)."""
    last: dict = {}
    allr: list[dict] = []
    for p in paths:
        for line in open(p, encoding="utf-8"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not r.get("tools") or (until and r.get("at", "") > until) or (since and r.get("at", "") < since):
                continue
            allr.append(r)
            k = ((r.get("metrics") or {}).get("model"), r.get("question"))
            if k not in last or r["at"] >= last[k]["at"]:
                last[k] = r
    return allr if every else list(last.values())


def load_labels(repo: str) -> dict:
    p = os.path.join(repo, LABELS)
    if not os.path.exists(p):
        return {}
    out = {}
    for x in yaml.safe_load(open(p, encoding="utf-8")) or []:
        out[(x["id"], x["sha"])] = x
    return out


async def run(plan: str, repo: str, paths: list[str], until: str | None = None, since: str | None = None,
              judge_all: bool = False, judge_model: str | None = None, labeled: bool = False) -> dict:
    from ksxkg import evalset
    from ksxkg.base import load_config

    from .config import llm_for, load
    from .evalrun import name_aliases, score
    from .hub import LocalHub
    from .recheck import _key

    cc = load(plan, repo)
    cfg = load_config(plan, repo)
    jconf = (cfg.raw.get("eval") or {}).get("judge") or {}
    name = judge_model or os.environ.get("KSX_JUDGE_MODEL") or jconf.get("model", "openai-top")
    jllm = llm_for(cfg.raw, name, env_override=False)
    if not jllm.api_key and "api." in jllm.url:
        raise SystemExit(f"판정 모델 {name}의 키가 없습니다(.env) — 판정하지 않습니다")
    judge = Judge(jllm, repo)
    sets = evalset.load_all(cfg)
    hold = set((yaml.safe_load(open(os.path.join(repo, "mapping/impix/s9/eval/split.yaml"), encoding="utf-8")) or {}).get("holdout") or [])
    qmap = {_key(q.get("question") or q.get("q")): q for q in sets["s1"] + sets["dev_new"] if not q.get("retired")}
    answers = json.load(open(os.path.join(repo, "mapping/impix/s9/eval/answers.json"), encoding="utf-8"))
    hub = LocalHub(plan, repo, {"enterpriseId": cc.ent, "siteId": cc.site, "plants": ["P1", "P2"], "roles": []})
    try:
        names = await name_aliases(hub)
    finally:
        await hub.close()
    labels = load_labels(repo)
    rows, seen = [], set()
    for r in records(paths, until, since, every=labeled):
        q = qmap.get(_key(r["question"]))
        if not q or q["id"] in hold:
            continue
        if labeled:                                   # 보정: 사람 판정이 붙은 답만, 같은 답은 한 번
            k2 = (q["id"], answer_sha(r.get("answer")))
            if k2 not in labels or k2 in seen:
                continue
            seen.add(k2)
        gold = answers.get(q["id"])
        kind = kind_of(q, gold)
        if not needs_judge(q, gold) and not judge_all:     # 결정 #111: 값 문항이라도 rubric이 있으면 판정
            continue
        used = [f"{t['server']}.{t['tool']}" for t in r["tools"]]
        rule = score(q, {"answer": r.get("answer") or "", "verified": r.get("verified")}, used, answers, names).get("answer_ok")
        j = judge(q, gold, r.get("answer") or "")
        sha = answer_sha(r.get("answer"))
        lab = labels.get((q["id"], sha))
        rows.append({"id": q["id"], "model": (r.get("metrics") or {}).get("model"), "at": r.get("at"), "kind": kind, "sha": sha,
                     "rule": rule, "judge": j.get("verdict"), "reason": j.get("reason"), "cached": j.get("cached", False),
                     "label": (lab or {}).get("verdict"), "label_status": (lab or {}).get("status"),
                     "calibrate": (lab or {}).get("calibrate", True)})
    rows.sort(key=lambda x: (x["model"] or "", x["id"]))
    # 결정 #99: calibrate:false(시스템 오류로 '확정 못 함'이 된 답 — 판단할 거리 없이 일치만 부풀림)는 보정에서 뺀다
    conf = [(x["label"], x["judge"]) for x in rows if x["label"] and x["label_status"] == "confirmed" and x["calibrate"] is not False]
    prop = [(x["label"], x["judge"]) for x in rows if x["label"]]
    rule_pairs = [("pass" if x["rule"] else "fail", x["judge"]) for x in rows if x["rule"] is not None]
    s = {"judge_model": jllm.model, "version": VERSION,
         "n": len(rows), "pass": sum(1 for x in rows if x["judge"] == "pass"), "partial": sum(1 for x in rows if x["judge"] == "partial"),
         "fail": sum(1 for x in rows if x["judge"] == "fail"), "failed": sum(1 for x in rows if not x["judge"]),
         "vs_human_confirmed": agree(conf), "vs_human_all": agree(prop), "vs_rule": agree(rule_pairs)}
    report(repo, s, rows)
    return s


def report(repo: str, s: dict, rows: list[dict]):
    d = os.path.join(repo, "out", "eval")
    os.makedirs(d, exist_ok=True)
    tag = time.strftime("%Y%m%d-%H%M")
    k = lambda a: "—" if not a.get("n") else f"{a['n']}건 · 일치 {a['agree'] * 100:.0f}% · kappa {a['kappa']}"  # noqa: E731
    L = [f"# 판정 모델 판정 — {s['judge_model']} · 판정 지시 {s['version']}", "",
         "결정 #93: '없음'·'보류'·서술형은 판정 모델이 답 전체의 문맥으로 판정한다. 사람 판정과의 kappa ≥ 0.6을 확인하기 전에는 선별용(점수 아님).", "",
         f"- 판정 {s['n']}건: 통과 {s['pass']} · 부분 {s['partial']} · 불통과 {s['fail']} · 판정 실패 {s['failed']}",
         f"- 사람 판정(확정)과 일치: {k(s['vs_human_confirmed'])}",
         f"- 사람 판정(초안 포함)과 일치: {k(s['vs_human_all'])}",
         f"- 규칙 채점기와 일치(규칙이 판정한 문항): {k(s['vs_rule'])}", "",
         "| 모델 | ID | 종류 | 규칙 | 판정 모델 | 사람 | 이유 |", "|---|---|---|---|---|---|---|"]
    mark = {True: "✅", False: "❌", None: "—"}
    vmark = {"pass": "✅", "partial": "◐", "fail": "❌", None: "⚠"}
    for x in rows:
        diff = (x["label"] and x["judge"] and (x["label"] == "pass") != (x["judge"] == "pass")) or \
               (x["rule"] is not None and x["judge"] and x["rule"] != (x["judge"] == "pass"))
        lab = (vmark.get(x["label"], "") + ("" if x["label_status"] == "confirmed" else "(초안)")) if x["label"] else "—"
        L.append(f"| {x['model']} | {x['id']}{' ⚑' if diff else ''} | {x['kind']} | {mark[x['rule']]} | {vmark.get(x['judge'])} | {lab} | "
                 f"{(x['reason'] or '').replace('|', '/')[:160]} |")
    L += ["", "⚑ = 판정 모델이 사람 판정 또는 규칙 채점기와 다름 — 컨설턴트 확인 대상(F6 정답 이견 심사와 같은 흐름)"]
    open(os.path.join(d, f"judge_{tag}.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    with open(os.path.join(d, f"judge_{tag}.jsonl"), "w", encoding="utf-8") as f:
        for x in rows:
            f.write(json.dumps(x, ensure_ascii=False) + "\n")
    print(f"판정 결과: out/eval/judge_{tag}.md")
