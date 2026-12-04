"""SOP 문서를 Word(.docx)로 내보낸다 — 사람이 읽고 배포하는 참조본.

  python -m sopkit word --company mapping/impix [--out docs/SOP]

원본은 마크다운(standards/sop, <기업>/sop)이고 Word는 그 사본이다. SOP를 고치면 마크다운을 고치고 이 명령을 다시 돌린다.
- 산업표준SOP/STD-*.docx        산업 표준 SOP 원본(기준) 문서별
- <기업>_SOP/SOP-*_vN.docx       기업 적용본 중 현행 문서별(폐기·초안 제외)
- 산업표준SOP_전체.docx · <기업>_SOP_전체.docx   한 권 묶음(목차 포함)
pandoc이 필요하다. 한글 글꼴은 맑은 고딕으로 지정한다(Word에서 열 때).
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import zipfile

from .cli import _fmt, load_company, load_std

FONT = "맑은 고딕"
BORDERS = ("<w:tblBorders>" + "".join(f'<w:{e} w:val="single" w:sz="4" w:space="0" w:color="A6A6A6"/>'
           for e in ("top", "left", "bottom", "right", "insideH", "insideV")) + "</w:tblBorders>")
PAGE = '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```\n'


def _reference(tmp: str) -> str:
    """pandoc 기본 참조 문서에 한글 글꼴·A4를 넣는다."""
    ref = os.path.join(tmp, "ref.docx")
    with open(ref, "wb") as f:
        f.write(subprocess.run(["pandoc", "--print-default-data-file", "reference.docx"], check=True, capture_output=True).stdout)
    out = os.path.join(tmp, "ref_ko.docx")
    with zipfile.ZipFile(ref) as zi, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for item in zi.infolist():
            data = zi.read(item.filename)
            if item.filename == "word/styles.xml":
                s = data.decode("utf-8")
                s = re.sub(r"<w:rFonts [^>]*/>", f'<w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}" w:cs="{FONT}"/>', s)
                if "<w:rPrDefault><w:rPr>" in s and "w:eastAsia" not in s.split("</w:rPrDefault>")[0]:
                    s = s.replace("<w:rPrDefault><w:rPr>", f'<w:rPrDefault><w:rPr><w:rFonts w:ascii="{FONT}" w:hAnsi="{FONT}" w:eastAsia="{FONT}" w:cs="{FONT}"/>', 1)
                s = re.sub(r'(<w:style w:type="table" w:default="1" w:styleId="Table">.*?<w:tblPr>)',
                           r"\1" + BORDERS, s, count=1, flags=re.S)
                data = s.encode("utf-8")
            if item.filename == "word/document.xml":
                s = data.decode("utf-8")
                s = re.sub(r"<w:pgSz [^>]*/>", '<w:pgSz w:w="11906" w:h="16838"/>', s)
                data = s.encode("utf-8")
            zo.writestr(item, data)
    return out


def _cell(v) -> str:
    if isinstance(v, list):
        v = ", ".join(_fmt(x) for x in v)
    return _fmt(v).replace("|", "\\|").replace("\n", " ") if v not in (None, "") else "—"


def _strip_h1(body: str) -> tuple[str, str]:
    m = re.match(r"\s*# (.+)\n", body)
    return (m.group(1).strip(), body[m.end():]) if m else ("", body)


def std_md(meta: dict, body: str, level: int = 1) -> str:
    title, rest = _strip_h1(body)
    h = "#" * level
    rows = [("문서 번호", meta.get("std_id")), ("판", meta.get("version")), ("수준", meta.get("level")),
            ("업무 영역", meta.get("area")), ("적용", meta.get("required")), ("업종", meta.get("industry")),
            ("근거", meta.get("basis")), ("관련 명사", meta.get("nouns")), ("관련 KPI", meta.get("kpis")),
            ("관련 규칙", meta.get("rules"))]
    md = [f"{h} {meta.get('std_id')} {title or meta.get('title')}\n", "| 항목 | 내용 |", "|---|---|"]
    md += [f"| {k} | {_cell(v)} |" for k, v in rows]
    params = meta.get("params") or []
    if params:
        md += ["", "**파라미터**(본문 `{이름}` 자리 — 기업 값 파일에 값을 적지 않으면 권장값을 쓴다)", "",
               "| 이름 | 권장값 | 단위 | 뜻 |", "|---|---|---|---|"]
        md += [f"| {p.get('name')} | {_cell(p.get('default'))} | {_cell(p.get('unit'))} | {_cell(p.get('desc'))} |" for p in params]
    return "\n".join(md) + "\n\n" + _demote(rest, level) + "\n"


def sop_md(meta: dict, body: str, level: int = 1) -> str:
    title, rest = _strip_h1(body)
    h = "#" * level
    rows = [("문서 번호", meta.get("doc_id")), ("판", meta.get("version")), ("상태", meta.get("status")),
            ("시행일", meta.get("effective")), ("주관 부서", meta.get("owner")),
            ("산업 표준", f"{meta.get('standard', '—')} (판 {meta.get('standard_version', '—')})"),
            ("작성 방식", "표준 원본 + 값 파일로 생성" if meta.get("generated") else "사내 작성"),
            ("관련 명사", meta.get("nouns")), ("연결 개체", meta.get("links"))]
    md = [f"{h} {meta.get('doc_id')} {title or meta.get('title')}\n", "| 항목 | 내용 |", "|---|---|"]
    md += [f"| {k} | {_cell(v)} |" for k, v in rows]
    return "\n".join(md) + "\n\n" + _demote(rest, level) + "\n"


def _demote(body: str, level: int) -> str:
    """본문 ## 절 제목을 문서 제목 아래 단계로 맞춘다."""
    if level == 1:
        return body
    return re.sub(r"^(#+) ", lambda m: "#" * (len(m.group(1)) + level - 1) + " ", body, flags=re.M)


def _pandoc(md: str, out: str, ref: str, title: str, toc: bool = False) -> None:
    os.makedirs(os.path.dirname(out), exist_ok=True)
    cmd = ["pandoc", "-f", "markdown-yaml_metadata_block", "-t", "docx", "--reference-doc", ref, "-o", out,
           "-M", f"title={title}", "--quiet"]
    if toc:
        cmd += ["--toc", "--toc-depth=1", "-M", "toc-title=목차"]
    subprocess.run(cmd, input=md.encode("utf-8"), check=True)


def export(std_dir: str, company: str, out_dir: str) -> list[str]:
    if not shutil.which("pandoc"):
        raise SystemExit("sopkit word: pandoc이 없습니다")
    std = load_std(std_dir)
    _, docs = load_company(company)
    cur = sorted((d for d in docs if d["meta"].get("status") == "현행"), key=lambda d: d["meta"]["doc_id"])
    name = os.path.basename(os.path.normpath(company)).upper()
    made = []
    with tempfile.TemporaryDirectory() as tmp:
        ref = _reference(tmp)
        sdir, cdir = os.path.join(out_dir, "산업표준SOP"), os.path.join(out_dir, f"{name}_SOP")
        for d in (sdir, cdir):
            if os.path.isdir(d):
                for f in os.listdir(d):
                    if f.endswith(".docx"):
                        os.remove(os.path.join(d, f))
        for sid, s in std.items():
            p = os.path.join(sdir, f"{sid}.docx")
            _pandoc(std_md(s["meta"], s["body"]), p, ref, f"산업 표준 SOP — {sid}")
            made.append(p)
        for d in cur:
            m = d["meta"]
            p = os.path.join(cdir, f"{m['doc_id']}_v{m['version']}.docx")
            _pandoc(sop_md(m, d["body"]), p, ref, f"{name} SOP — {m['doc_id']}")
            made.append(p)
        intro = open(os.path.join(std_dir, "README.md"), encoding="utf-8").read()
        intro = _demote(re.sub(r"^# .+\n", "", intro, count=1), 2)
        book = "# 산업 표준 SOP 체계 안내\n\n" + intro + "\n" + PAGE
        book += PAGE.join(std_md(s["meta"], s["body"]) for s in std.values())
        p = os.path.join(out_dir, "산업표준SOP_전체.docx")
        _pandoc(book, p, ref, f"산업 표준 SOP(자동차 부품 제조) — 전체 {len(std)}건", toc=True)
        made.append(p)
        book = PAGE.join(sop_md(d["meta"], d["body"]) for d in cur)
        p = os.path.join(out_dir, f"{name}_SOP_전체.docx")
        _pandoc(book, p, ref, f"{name} SOP — 현행 {len(cur)}건(산업 표준 적용본)", toc=True)
        made.append(p)
    return made
