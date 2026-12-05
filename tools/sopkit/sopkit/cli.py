"""sopkit — 산업 표준 업무 운영 매뉴얼(standards/sop)과 기업 매뉴얼(mapping/<기업>/sop).

  python -m sopkit render --company mapping/impix      작성 값(sop_values.yaml) + 표준 → 기업에 없던 매뉴얼의 초안
  python -m sopkit word   --company mapping/impix      Word 참조본(docs/SOP) — 표준·기업 현행 매뉴얼 문서별 + 전체 묶음
  python -m sopkit links  --company mapping/impix      SOP 연결표 Excel(docs/SOP/<기업>_SOP_연결표.xlsx) — 현업 확인용 사본
  python -m sopkit check  --company mapping/impix      차이 보고서(S1_SOP적용현황.md) — 누락 문서·권장값 기준·보유 문서 점검 결과,
                                                       매뉴얼에 남은 IT 표기, 연결표(sop_links.yaml) 유효성, 초안이 표준·값과 같은지(CI)
매뉴얼은 업무 말로만 쓴다. 업무 말과 데이터의 연결(표준 대응·명사·개체·업무 용어)은 연결표 sop_links.yaml에 둔다.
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


def load_links(company: str) -> dict:
    """연결표(sop_links.yaml) — 문서별 표준 대응·절 대응·명사·개체·점검 결과, 업무 용어 → 데이터."""
    try:
        return yaml.safe_load(open(os.path.join(company, "sop_links.yaml"), encoding="utf-8")) or {}
    except OSError:
        return {}


# 매뉴얼 본문에 쓰지 않는 IT 표기(업무 말로 쓴다 — 연결은 sop_links.yaml)
IT_MARKS = [(re.compile(r"\btb_[a-z0-9_]+"), "테이블 이름"),
            (re.compile(r"(?<![{\w])[a-z]+_[a-z0-9_]+(?![}\w])"), "필드 이름"),
            (re.compile(r"\b[A-Z][a-z]+(?:[A-Z][a-z0-9]+)+\b"), "영문 데이터 명칭"),
            (re.compile(r"(?<![\w-])R-\d{3}\b"), "추론 규칙 번호"),
            (re.compile(r"(?<![\w-])[DPAW]\d{3}\b"), "부서·공정·창고 코드"),
            (re.compile(r"(?<![\w-])EQ-\d{3}"), "코드 값")]


def it_marks(text: str) -> list[str]:
    text = PARAM.sub("", text)
    found = []
    for rx, what in IT_MARKS:
        for m in rx.finditer(text):
            found.append(f"{what} '{m.group(0)}'")
    return sorted(set(found))


TERM_CODE = re.compile(r"(?:([A-Za-z]\w*)\.)?([A-Z][A-Za-z]+)\s*=\s*([A-Z][A-Z0-9_\-]*)\b")


def term_codes(repo: str, company: str, links: dict) -> tuple[list[str], int]:
    """연결표 업무 용어의 '명사.속성 = 코드' → 공통코드 확정본의 회사 적용 코드에 있는지. (오류 목록, 대조한 코드 수)"""
    import csv
    p = os.path.join(company, "company_codes.csv")
    if not os.path.exists(p):
        return [], 0
    applied: dict[str, set] = {}
    for r in csv.DictReader(open(p, encoding="utf-8")):
        if r.get("apply") == "Y":
            applied.setdefault(r["group"], set()).add(r.get("company_code") or r["code"])
    cards = {}
    for f in glob.glob(os.path.join(repo, "ontologies/catalog/nouns/*.json")):
        try:
            c = json.load(open(f, encoding="utf-8"))
            cards[c["noun"].split(":")[-1]] = {x["attr"]: x["group"] for x in c.get("codes") or []}
        except (OSError, ValueError, KeyError):
            pass
    errs, n = [], 0
    for t in links.get("terms") or []:
        for noun, attr, val in TERM_CODE.findall(str(t.get("standard") or "")):
            group = attr if attr in applied else (cards.get(noun) or {}).get(attr)
            if not group:
                continue
            n += 1
            if val not in applied.get(group, set()):
                errs.append(f"연결표 용어 '{t.get('term')}': 원장 값 {group} {val}이 공통코드 확정본(회사 적용)에 없음")
    return errs, n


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


def company_ids(vals: dict, links: dict, docs: list | None = None, stds: dict | None = None) -> dict:
    """표준 번호 → (회사 문서 번호, 제목) — 작성 값의 문서 + 연결표의 표준 대응. 제목은 회사 현행 문서(없으면 작성 값·표준)."""
    titles = {d["meta"]["doc_id"]: d["meta"].get("title") for d in docs or [] if d["meta"].get("status") == "현행"}
    out = {}
    for sid, e in (vals.get("docs") or {}).items():
        if e.get("doc_id"):
            out[sid] = (e["doc_id"], e.get("title") or ((stds or {}).get(sid, {}).get("meta", {}).get("title")))
    for did, e in ((links or {}).get("docs") or {}).items():
        if e.get("standard"):
            out.setdefault(e["standard"], (did, titles.get(did)))
    return {k: (d, titles.get(d) or t) for k, (d, t) in out.items()}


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
        body = re.sub(re.escape(k) + r"(이|가|은|는|을|를|과|와|으로|로|에게|에서|에|의|도|만)?(?![가-힣])",
                      lambda x, v=roles[k]: v + (_josa(v, x.group(1)) if x.group(1) in PAIRS else x.group(1)) if x.group(1) else v, body)
    for k, v in (ent.get("replace") or {}).items():
        body = body.replace(k, v)
    if ids:     # 관련 문서는 회사 문서 번호·제목으로
        body = re.sub(r"「([^」]+)」(\(|, )(" + STD_ID.pattern + r")",
                      lambda x: f"「{ids[x.group(3)][1] or x.group(1)}」{x.group(2)}{ids[x.group(3)][0]}" if x.group(3) in ids else x.group(0), body)
        body = STD_ID.sub(lambda x: ids[x.group(0)][0] if x.group(0) in ids else x.group(0), body)
    if ent.get("extra"):
        body += f"\n## 10. {comp} 운영 기준\n\n" + str(ent["extra"]).strip() + "\n"
    head = {"doc_id": ent["doc_id"], "version": ent.get("version", 1), "status": "현행", "title": title,
            "effective": str(ent.get("effective") or vals.get("effective", "")), "owner": ent.get("owner") or vals.get("owner", "")}
    hist = ent.get("history") or [[head["version"], head["effective"], "제정 — 산업 표준 매뉴얼을 참조해 작성"]]
    body += "\n## 개정 이력\n\n| 판 | 일자 | 내용 |\n|---|---|---|\n" + "".join(f"| {a} | {b} | {c} |\n" for a, b, c in hist)
    text = "---\n" + yaml.safe_dump(head, allow_unicode=True, sort_keys=False, width=200) + "---\n" + body
    return f"{ent['doc_id']}_v{head['version']}.md", text, used


def render(std_dir: str, company: str, write: bool = True) -> dict:
    stds = load_std(std_dir)
    vals, docs = load_company(company)
    ids = company_ids(vals, load_links(company), docs, stds)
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
    links = load_links(company)
    ldocs = links.get("docs") or {}
    comp = vals.get("company") or links.get("company") or os.path.basename(company)
    errs, warns = [], []
    cards = {os.path.basename(f)[:-5].replace("_", ":") for f in glob.glob(os.path.join(repo, "ontologies/catalog/nouns/*.json"))}
    core = {c for c in cards if ":" not in c}
    names = {c.split(":")[-1] for c in cards}
    try:
        kpis = {k["id"] for k in (yaml.safe_load(open(os.path.join(company, "s1", "kpi_catalog.yaml"), encoding="utf-8")) or {}).get("kpis", [])}
    except OSError:
        kpis = set()
    rules = {os.path.basename(f).split("_")[0] for f in glob.glob(os.path.join(repo, "ontologies/rules/R-*.rq"))}
    # 표준 매뉴얼 — 머리말(플랫폼 연결) 유효성, 본문은 업무 말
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
        pnames = {p["name"] for p in m.get("params") or []}
        manual = s["body"].split("\n## 개정 이력")[0]
        miss = set(PARAM.findall(manual)) - pnames
        if miss:
            errs.append(f"{sid}: 본문 기준값 {sorted(miss)}가 머리말 params에 없음")
        for t in it_marks(manual):
            errs.append(f"{sid}: 매뉴얼 본문에 IT 표기 {t} — 업무 말로 쓰고 연결은 연결표에")
    # 기업 매뉴얼 — 현행 문서는 연결표에 있어야 하고, 본문은 업무 말
    cover: dict = {}
    seen, current = set(), {}
    for d in docs:
        m = d["meta"]
        key = (m["doc_id"], str(m.get("version")))
        if key in seen:
            errs.append(f"{m['doc_id']} v{m.get('version')} 중복")
        seen.add(key)
        if m.get("status") != "현행":
            continue
        if m["doc_id"] in current:
            errs.append(f"{m['doc_id']}: 현행 판이 둘 이상")
        current[m["doc_id"]] = d
        for k in ("standard", "nouns", "links", "generated"):
            if k in m:
                errs.append(f"{m['doc_id']}: 머리말에 {k} — 데이터 연결 정보는 연결표(sop_links.yaml)에 둔다")
        if PARAM.search(d["body"]):
            errs.append(f"{m['doc_id']}: 채우지 않은 기준값 {sorted(set(PARAM.findall(d['body'])))}")
        for t in it_marks(d["body"]):
            errs.append(f"{m['doc_id']}: 본문에 IT 표기 {t} — 업무 말로 쓰고 연결은 연결표에")
        e = ldocs.get(m["doc_id"])
        if not e:
            errs.append(f"{m['doc_id']}: 연결표(sop_links.yaml)에 없음")
            continue
        sid = e.get("standard")
        if sid and sid not in stds:
            errs.append(f"연결표 {m['doc_id']}: standard {sid}가 표준에 없음")
            continue
        if sid:
            cover.setdefault(sid, []).append(d)
            if e.get("standard_version") and int(e["standard_version"]) < int(stds[sid]["meta"]["version"]):
                warns.append(f"{m['doc_id']}: 표준 {sid}가 v{stds[sid]['meta']['version']}로 개정됨 — 기업 문서 검토 필요")
    for did, e in ldocs.items():
        if did not in current:
            errs.append(f"연결표 {did}: 현행 매뉴얼이 없음")
        for n in e.get("nouns") or []:
            if n not in names:
                errs.append(f"연결표 {did}: 명사 {n}이 명사 카드에 없음")
        for ln in e.get("links") or []:
            lab, _, v = str(ln).partition(":")
            if not v or lab not in names:
                errs.append(f"연결표 {did}: 개체 {ln} — '명사:식별값' 형식이 아니거나 명사가 없음")
    for t in links.get("terms") or []:
        for did in t.get("docs") or []:
            if did not in current:
                errs.append(f"연결표 용어 '{t.get('term')}': 문서 {did}가 없음")
    # 업무 용어의 원장 코드 값 ↔ S2 공통코드 확정본(회사 적용 코드) — 원장 CommonCodeMaster와 같은 근거(2026-12-05 D-13 ③ 이후 자동 대조)
    code_ok, code_n = term_codes(repo, company, links)
    for msg in code_ok:
        errs.append(msg)
    # 추론 규칙의 근거 조항(ontologies/rules/basis.yaml) — 표준 절이 있고, 기업 현행 문서에서 그 조항을 찾을 수 있어야 한다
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
                errs.append(f"basis.yaml {rid}: 표준 {sid} {sec}절 없음")
                continue
            if rid not in (stds[sid]["meta"].get("rules") or []):
                warns.append(f"basis.yaml {rid}: 표준 {sid} 머리말 rules에 {rid}가 없음")
            for d in cover.get(sid) or []:
                clause = str(((ldocs.get(d["meta"]["doc_id"]) or {}).get("clauses") or {}).get(sec, sec))
                if clause not in sec_re.findall(d["body"]):
                    errs.append(f"basis.yaml {rid}: {comp} {d['meta']['doc_id']}에 {clause}절이 없음(표준 {sid} {sec}절 — 연결표 clauses 확인)")
    rendered = render(std_dir, company, write=False)
    for name, (text, _, _) in rendered.items():
        p = os.path.join(company, "sop", name)
        if not os.path.exists(p) or open(p, encoding="utf-8").read() != text:
            errs.append(f"{name}: 참조 작성 문서가 표준·작성 값과 다름 — sopkit render를 다시 실행")
    # 보고서
    lines = [f"# S1 SOP 적용 현황 — {comp}", "",
             f"산업 표준 업무 운영 매뉴얼(`standards/sop`, {len(stds)}건) 대비 {comp} 매뉴얼(`{os.path.relpath(company, repo)}/sop`). "
             "`python -m sopkit check --company …`가 만든다 — 직접 고치지 않는다. 보유: 기업이 가진 매뉴얼을 표준으로 점검·보완, "
             "참조 작성: 기업에 없던 매뉴얼을 표준을 참조해 새로 씀.", "",
             "| 표준 | 제목 | 수준 | 구분 | 회사 문서 | 방식 | 기준값(회사 값 / 권장값) |", "|---|---|---|---|---|---|---|"]
    missing, dflt = [], []
    for sid, s in stds.items():
        m = s["meta"]
        cs = cover.get(sid) or []
        ent = (vals.get("docs") or {}).get(sid) or {}
        how = ", ".join(sorted({(ldocs.get(d["meta"]["doc_id"]) or {}).get("basis", "") for d in cs})) if cs else "**없음**"
        if not cs and m.get("required") == "필수":
            missing.append(sid)
        mark = ", ".join(f"{d['meta']['doc_id']} v{d['meta'].get('version')}" for d in cs) or "—"
        pc = ""
        if ent and cs:
            pv = ent.get("params") or {}
            n_c = sum(1 for p in m.get("params") or [] if p["name"] in pv)
            pc = f"{n_c} / {len(m.get('params') or []) - n_c}"
            dflt += [(sid, p) for p in m.get("params") or [] if p["name"] not in pv]
        elif cs:
            pc = "본문에 기술"
        lines.append(f"| {sid} | {m['title']} | {m['level']} | {m.get('required')} | {mark} | {how} | {pc} |")
    lines += ["", f"- 필수 문서 누락: {', '.join(missing) if missing else '없음'}",
              f"- 업계 권장값을 그대로 쓴 기준: {len(dflt)}건 — 현업 결정 대상", ""]
    if dflt:
        lines += ["| 표준 | 기준 | 권장값 | 뜻 |", "|---|---|---|---|"]
        lines += [f"| {sid} | {p['name']} | {_fmt(p['default'])}{(' ' + p['unit']) if p.get('unit') else ''} | {p.get('desc', '')} |" for sid, p in dflt]
        lines.append("")
    rv = [(did, e) for did, e in ldocs.items() if e.get("review")]
    if rv:
        lines += ["## 보유 문서 점검 결과", "", "| 회사 문서 | 표준 | 점검 결과 |", "|---|---|---|"]
        lines += [f"| {did} | {e.get('standard', '')} | {'<br>'.join(e['review'])} |" for did, e in rv]
        lines.append("")
    tm = links.get("terms") or []
    if tm:
        lines += ["## 업무 용어 → 데이터 대조(S2)", "", f"원장 코드 값 {code_n}건을 공통코드 확정본(회사 적용 코드)과 자동 대조했다.", "",
                  "| 업무 용어 | 현업 답변 | 판정 | 문서 |", "|---|---|---|---|"]
        lines += [f"| {t['term']} | {t.get('answer', '')} | {t.get('result', '')} | {', '.join(t.get('docs') or [])} |" for t in tm]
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
    print(f"sopkit check: 표준 {len(stds)} · {comp} 현행 {len(current)}(표준 대응 {len(cover)}) · 필수 누락 {len(missing)} · 권장값 {len(dflt)} · 오류 {len(errs)}")
    return 1 if errs else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="sopkit")
    ap.add_argument("cmd", choices=["render", "check", "word", "links"])
    ap.add_argument("--std", default="standards/sop")
    ap.add_argument("--company", required=True)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--out", default="docs/SOP")
    a = ap.parse_args(argv)
    if a.cmd == "links":
        from .links_xlsx import build
        print("sopkit links:", build(a.std, a.company, a.out))
        return 0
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
