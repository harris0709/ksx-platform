"""sopkit — 산업 표준 SOP 원본과 기업 적용본.

  python -m sopkit render --company mapping/impix      기업 값 파일(sop_values.yaml) + 원본 → 적용본(현행) 생성
  python -m sopkit word   --company mapping/impix      Word 참조본(docs/SOP) — 원본·현행 적용본 문서별 + 전체 묶음
  python -m sopkit check  --company mapping/impix      차이 보고서(S1_SOP적용현황.md) — 누락 문서·기본값 파라미터·KPI/규칙/명사 유효성,
                                                       생성 적용본이 원본·값 파일과 같은지(CI). --write: 보고서를 다시 쓴다
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys

import yaml

PARAM = re.compile(r"\{([a-z_][a-z0-9_]*)\}")
GEN = "sopkit"


def front(text: str) -> tuple[dict, str]:
    if text.startswith("---\n"):
        end = text.index("\n---\n", 4)
        return yaml.safe_load(text[4:end]) or {}, text[end + 5:]
    return {}, text


def load_std(std_dir: str) -> dict:
    out = {}
    for f in sorted(glob.glob(os.path.join(std_dir, "STD-*.md"))):
        m, body = front(open(f, encoding="utf-8").read())
        out[m["std_id"]] = {"meta": m, "body": body, "file": f}
    return out


def load_company(company: str) -> tuple[dict, list]:
    vals = yaml.safe_load(open(os.path.join(company, "sop_values.yaml"), encoding="utf-8")) or {}
    docs = []
    for f in sorted(glob.glob(os.path.join(company, "sop", "*.md"))):
        m, body = front(open(f, encoding="utf-8").read())
        if m.get("doc_id"):
            docs.append({"meta": m, "body": body, "file": f})
    return vals, docs


def _fmt(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, int) and abs(v) >= 1000:
        return f"{v:,}"
    return str(v)


PAIRS = {"이": ("이", "가"), "가": ("이", "가"), "은": ("은", "는"), "는": ("은", "는"), "을": ("을", "를"), "를": ("을", "를"),
         "과": ("과", "와"), "와": ("과", "와"), "으로": ("으로", "로"), "로": ("으로", "로")}


def _josa(word: str, j: str) -> str:
    """역할 이름을 회사 부서로 바꿀 때 조사를 맞춘다 — 괄호 안은 보지 않고 마지막 한글의 받침으로(팀 → 이, 파트 → 가)."""
    base = re.sub(r"\([^)]*\)", "", word).rstrip()
    ch = next((c for c in reversed(base) if "가" <= c <= "힣"), "")
    fin = (ord(ch) - 0xAC00) % 28 if ch else 0
    with_final, without = PAIRS[j]
    if j in ("으로", "로"):
        return "로" if fin in (0, 8) else "으로"
    return with_final if fin else without


STD_ID = re.compile(r"\bSTD-[A-Z]{2}-(?:\d{2}|[A-Z]{2})\b")


def company_ids(vals: dict, docs: list) -> dict:
    """표준 번호 → 회사 문서 번호(값 파일의 생성 문서 + 머리말 standard:로 연결된 사내 현행 문서)."""
    out = {sid: e["doc_id"] for sid, e in (vals.get("docs") or {}).items() if e.get("doc_id")}
    for d in docs:
        m = d["meta"]
        if m.get("standard") and m.get("status") == "현행" and m.get("generated") != GEN:
            out.setdefault(m["standard"], m["doc_id"])
    return out


def render_one(std: dict, ent: dict, vals: dict, ids: dict | None = None) -> tuple[str, str, dict]:
    """원본 + 기업 값 → (파일명, 본문, 사용한 파라미터 {name: (값, 출처)})."""
    m = std["meta"]
    comp = vals.get("company", "")
    used = {}
    pv = ent.get("params") or {}
    for p in m.get("params") or []:
        if p["name"] in pv:
            used[p["name"]] = (pv[p["name"]], "회사 값")
        else:
            used[p["name"]] = (p["default"], "업계 권장값")
    body = std["body"]
    body = body.split("\n## 개정 이력")[0].rstrip() + "\n"
    title = ent.get("title") or m["title"]
    body = re.sub(r"^# .*$", f"# {title}", body, count=1, flags=re.M)
    body = PARAM.sub(lambda x: _fmt(used[x.group(1)][0]) if x.group(1) in used else x.group(0), body)
    roles = dict(vals.get("roles") or {})
    roles.update(ent.get("roles") or {})
    for k in sorted(roles, key=len, reverse=True):
        body = re.sub(re.escape(k) + r"(이|가|은|는|을|를|과|와|으로|로)?(?![가-힣])",
                      lambda x, v=roles[k]: v + _josa(v, x.group(1)) if x.group(1) else v, body)
    for k, v in (ent.get("replace") or {}).items():
        body = body.replace(k, v)
    if ids:
        body = STD_ID.sub(lambda x: ids.get(x.group(0), x.group(0)), body)     # 관련 문서는 회사 문서 번호로
    if ent.get("extra"):
        body += f"\n## 8. {comp} 적용\n\n" + str(ent["extra"]).strip() + "\n"
    nouns = [n.split(":", 1)[-1] for n in m.get("nouns") or []]
    head = {"doc_id": ent["doc_id"], "version": ent.get("version", 1), "status": "현행", "title": title,
            "effective": str(ent.get("effective") or vals.get("effective", "")), "owner": ent.get("owner") or vals.get("owner", ""),
            "standard": m["std_id"], "standard_version": m["version"], "generated": GEN,
            "nouns": ent.get("nouns") or nouns, "links": ent.get("links") or vals.get("links") or []}
    text = ("---\n" + yaml.safe_dump(head, allow_unicode=True, sort_keys=False, width=200) + "---\n"
            f"<!-- {GEN} render: {m['std_id']} v{m['version']} + {comp} sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->\n" + body)
    return f"{ent['doc_id']}_v{head['version']}.md", text, used


def render(std_dir: str, company: str, write: bool = True) -> dict:
    stds = load_std(std_dir)
    vals, docs = load_company(company)
    ids = company_ids(vals, docs)
    out = {}
    for sid, ent in (vals.get("docs") or {}).items():
        if ent.get("mode", "render") != "render":
            continue
        if sid not in stds:
            raise SystemExit(f"sopkit: 값 파일의 {sid}는 표준 원본에 없다")
        name, text, used = render_one(stds[sid], ent, vals, ids)
        out[name] = (text, used, sid)
        if write:
            open(os.path.join(company, "sop", name), "w", encoding="utf-8").write(text)
    return out


def check(std_dir: str, company: str, repo: str, write: bool = False) -> int:
    stds = load_std(std_dir)
    vals, docs = load_company(company)
    comp = vals.get("company", os.path.basename(company))
    errs, warns = [], []
    cards = {os.path.basename(f)[:-5].replace("_", ":") for f in glob.glob(os.path.join(repo, "ontologies/catalog/nouns/*.json"))}
    core = {c for c in cards if ":" not in c}
    try:
        kpis = {k["id"] for k in (yaml.safe_load(open(os.path.join(company, "s1", "kpi_catalog.yaml"), encoding="utf-8")) or {}).get("kpis", [])}
    except OSError:
        kpis = set()
    rules = {os.path.basename(f).split("_")[0] for f in glob.glob(os.path.join(repo, "ontologies/rules/R-*.rq"))}
    for sid, s in stds.items():
        m = s["meta"]
        for n in m.get("nouns") or []:
            if n.startswith("ext:"):
                if not any(c.endswith(":" + n[4:]) for c in cards):
                    warns.append(f"{sid}: 확장 명사 {n[4:]} — {comp}에 확장 명사가 없음(해당 업무 데이터 없음)")
            elif n not in core:
                errs.append(f"{sid}: 명사 {n}이 KS X 9101 명사 카드에 없음")
        for k in m.get("kpis") or []:
            if kpis and k not in kpis:
                errs.append(f"{sid}: KPI {k}가 S1 KPI 정의서에 없음")
        for r in m.get("rules") or []:
            if r not in rules:
                errs.append(f"{sid}: 추론 규칙 {r}이 ontologies/rules에 없음")
        names = {p["name"] for p in m.get("params") or []}
        miss = set(PARAM.findall(s["body"])) - names
        if miss:
            errs.append(f"{sid}: 본문 파라미터 {sorted(miss)}가 머리말 params에 없음")
    # 기업 적용본 — 표준별 현행 문서
    cover: dict = {}
    seen = set()
    for d in docs:
        m = d["meta"]
        key = (m["doc_id"], str(m.get("version")))
        if key in seen:
            errs.append(f"{m['doc_id']} v{m.get('version')} 중복")
        seen.add(key)
        sid = m.get("standard")
        if sid and sid not in stds:
            errs.append(f"{os.path.basename(d['file'])}: standard {sid}가 표준 원본에 없음")
        if sid and m.get("status") == "현행":
            cover.setdefault(sid, []).append(d)
            if m.get("standard_version") and int(m["standard_version"]) < int(stds[sid]["meta"]["version"]):
                warns.append(f"{m['doc_id']}: 원본 {sid}가 v{stds[sid]['meta']['version']}로 개정됨 — 적용본 검토 필요")
        if m.get("status") == "현행" and PARAM.search(d["body"]):
            errs.append(f"{m['doc_id']}: 채우지 않은 파라미터 {sorted(set(PARAM.findall(d['body'])))}")
    # 추론 규칙의 근거 조항(ontologies/rules/basis.yaml) — 원본 절이 있고, 기업 현행 문서에서 그 조항을 찾을 수 있어야 한다
    try:
        basis = yaml.safe_load(open(os.path.join(repo, "ontologies/rules/basis.yaml"), encoding="utf-8")) or {}
    except OSError:
        basis = {}
    sec_re = re.compile(r"^## (\d+)\. ", re.M)
    for rid, bs in basis.items():
        if rid not in rules:
            errs.append(f"basis.yaml: 규칙 {rid}이 ontologies/rules에 없음")
        for b in bs:
            sid, sec = b["standard"], str(b["section"])
            if sid not in stds or sec not in sec_re.findall(stds[sid]["body"]):
                errs.append(f"basis.yaml {rid}: 원본 {sid} {sec}절 없음")
                continue
            if rid not in (stds[sid]["meta"].get("rules") or []):
                warns.append(f"basis.yaml {rid}: 원본 {sid} 머리말 rules에 {rid}가 없음")
            cs = cover.get(sid) or []
            clause = str((((vals.get("docs") or {}).get(sid) or {}).get("clauses") or {}).get(sec, sec))
            if cs and not any(clause in sec_re.findall(d["body"]) for d in cs):
                errs.append(f"basis.yaml {rid}: {comp} {cs[0]['meta']['doc_id']}에 {clause}절이 없음(원본 {sid} {sec}절 — sop_values clauses 확인)")
    rendered = render(std_dir, company, write=False)
    for name, (text, _, _) in rendered.items():
        p = os.path.join(company, "sop", name)
        if not os.path.exists(p) or open(p, encoding="utf-8").read() != text:
            errs.append(f"{name}: 생성 적용본이 원본·값 파일과 다름 — sopkit render를 다시 실행")
    for sid, ent in (vals.get("docs") or {}).items():
        if ent.get("mode") == "authored" and sid not in cover:
            errs.append(f"{sid}: 값 파일은 사내 작성이라 했으나 standard: {sid}인 현행 문서가 없음")
    # 보고서
    lines = [f"# S1 SOP 적용 현황 — {comp}", "",
             f"산업 표준 SOP(`standards/sop`, {len(stds)}건) 대비 {comp} 적용본(`{os.path.relpath(company, repo)}/sop`). "
             "`python -m sopkit check --company …`가 만든다 — 직접 고치지 않는다.", "",
             "| 표준 | 제목 | 수준 | 구분 | 회사 문서 | 방식 | 파라미터(회사 값 / 권장값) |", "|---|---|---|---|---|---|---|"]
    missing, dflt = [], []
    for sid, s in stds.items():
        m = s["meta"]
        cs = cover.get(sid) or []
        ent = (vals.get("docs") or {}).get(sid) or {}
        if not cs:
            mark, how = "—", "**없음**"
            if m.get("required") == "필수":
                missing.append(sid)
        else:
            mark = ", ".join(f"{d['meta']['doc_id']} v{d['meta'].get('version')}" for d in cs)
            how = "표준 적용(생성)" if any(d["meta"].get("generated") == GEN for d in cs) else "사내 작성"
        pc = ""
        if any(d["meta"].get("generated") == GEN for d in cs):
            pv = ent.get("params") or {}
            n_c = sum(1 for p in m.get("params") or [] if p["name"] in pv)
            n_d = len(m.get("params") or []) - n_c
            pc = f"{n_c} / {n_d}"
            dflt += [(sid, p) for p in m.get("params") or [] if p["name"] not in pv]
        elif cs:
            pc = "본문에 기술"
        lines.append(f"| {sid} | {m['title']} | {m['level']} | {m.get('required')} | {mark} | {how} | {pc} |")
    lines += ["", f"- 필수 문서 누락: {', '.join(missing) if missing else '없음'}",
              f"- 업계 권장값을 그대로 쓴 파라미터: {len(dflt)}건 — 현업 확인 대상", ""]
    if dflt:
        lines += ["| 표준 | 파라미터 | 권장값 | 뜻 |", "|---|---|---|---|"]
        lines += [f"| {sid} | {p['name']} | {_fmt(p['default'])}{(' ' + p['unit']) if p.get('unit') else ''} | {p.get('desc', '')} |" for sid, p in dflt]
        lines.append("")
    lines += ["## 검사", ""] + [f"- 오류: {e}" for e in errs] + [f"- 참고: {w}" for w in warns] + ([] if errs or warns else ["- 이상 없음"])
    report = "\n".join(lines) + "\n"
    rp = os.path.join(company, "S1_SOP적용현황.md")
    if write:
        open(rp, "w", encoding="utf-8").write(report)
    elif not os.path.exists(rp) or open(rp, encoding="utf-8").read() != report:
        errs.append("S1_SOP적용현황.md가 최신이 아님 — sopkit check --write")
    for e in errs:
        print("  ✗", e)
    print(f"sopkit check: 표준 {len(stds)} · {comp} 현행 적용 {len(cover)} · 필수 누락 {len(missing)} · 권장값 {len(dflt)} · 오류 {len(errs)}")
    return 1 if errs else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sopkit")
    ap.add_argument("cmd", choices=["render", "check", "word"])
    ap.add_argument("--std", default="standards/sop")
    ap.add_argument("--company", required=True)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--out", default="docs/SOP")
    a = ap.parse_args(argv)
    if a.cmd == "word":
        from .word import export
        made = export(a.std, a.company, a.out)
        print(f"sopkit word: {len(made)}건 → {a.out}")
        return 0
    if a.cmd == "render":
        out = render(a.std, a.company)
        print(f"sopkit render: {len(out)}건 → {a.company}/sop")
        return 0
    return check(a.std, a.company, a.repo, a.write)
