"""업무 운영 매뉴얼을 Word(.docx)로 내보낸다 — 사람이 읽고 배포하는 참조본.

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

from .cli import PARAM, _fmt, load_company, load_std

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
    """표준 매뉴얼 — 본문의 회사 기준 자리는 〔권장값〕으로 보이고, 회사가 정할 기준 표를 붙인다(플랫폼 연결 정보는 넣지 않는다)."""
    title, rest = _strip_h1(body)
    h = "#" * level
    params = {p["name"]: p for p in meta.get("params") or []}
    rest = PARAM.sub(lambda x: f"〔{_fmt(params[x.group(1)]['default'])}〕" if x.group(1) in params else x.group(0), rest)
    rows = [("문서 번호", meta.get("std_id")), ("판", meta.get("version")), ("수준", meta.get("level")),
            ("업무 영역", meta.get("area")), ("적용", meta.get("required")), ("업종", meta.get("industry")),
            ("참고 근거", meta.get("basis"))]
    md = [f"{h} {meta.get('std_id')} {title or meta.get('title')}\n", "| 항목 | 내용 |", "|---|---|"]
    md += [f"| {k} | {_cell(v)} |" for k, v in rows]
    if params:
        md += ["", "**회사가 정할 기준** — 본문의 〔 〕는 업계 권장값이다. 회사 기준을 정해 바꿔 쓴다.", "",
               "| 기준 | 권장값 | 단위 |", "|---|---|---|"]
        md += [f"| {_cell(p.get('desc'))} | {_cell(p.get('default'))} | {_cell(p.get('unit'))} |" for p in params.values()]
    return "\n".join(md) + "\n\n" + _demote(rest, level) + "\n"


def sop_md(meta: dict, body: str, level: int = 1) -> str:
    title, rest = _strip_h1(body)
    h = "#" * level
    rows = [("문서 번호", meta.get("doc_id")), ("판", meta.get("version")), ("상태", meta.get("status")),
            ("시행일", meta.get("effective")), ("주관 부서", meta.get("owner"))]
    md = [f"{h} {meta.get('doc_id')} {title or meta.get('title')}\n", "| 항목 | 내용 |", "|---|---|"]
    md += [f"| {k} | {_cell(v)} |" for k, v in rows]
    return "\n".join(md) + "\n\n" + _demote(rest, level) + "\n"


BOOK_INTRO = """# 이 매뉴얼의 사용법

자동차 부품 제조(주조·가공·세척·전장 조립·시험) 기업이 실제로 운영하는 표준 업무 운영 매뉴얼 36건이다(매뉴얼 1, 절차서 29, 작업표준 6). 근거 체계는 IATF 16949:2016 · ISO 9001:2015, SCOR, 재고자산 원가(K-IFRS 1002)이며 조항 번호는 참고다.

| 절 | 내용 |
|---|---|
| 1. 목적 · 2. 적용 범위 | 이 업무를 왜, 어디에 적용하는가 |
| 3. 용어 정의 · 4. 책임과 권한 | 현업이 쓰는 말의 뜻, 누가 무엇을 하는가 |
| 5. 업무 절차 · 6. 관리 기준 | 일의 순서, 판단 기준과 목표값(〔 〕는 권장값) |
| 7. 이상 발생 시 조치 · 8. 기록 관리 · 9. 관련 문서 | 기준을 벗어났을 때 할 일, 남길 기록, 함께 볼 문서 |
| 작성·보완 가이드 | 보유 문서 점검 질문, 새로 작성할 때 덧붙일 내용, 회사가 정할 기준 |

## 이미 가진 매뉴얼이 있으면 — 보완

회사 문서의 형식과 표현은 그대로 둔다. 같은 업무의 표준 문서 끝 '작성·보완 가이드 — 보유 문서 점검' 질문으로 빠진 내용(관리 기준 수치, 이상 시 조치, 기록, 책임)을 찾아 보완하고 개정판을 낸다. 이전 판은 폐기 판으로 보관한다.

## 가진 매뉴얼이 없으면 — 작성

표준 문서를 참조해 회사 문서를 만든다. 역할 이름을 회사 부서 이름으로, 〔권장값〕을 회사 기준으로 바꾸고, 회사의 설비·제품·창고와 고유 운영 방식을 덧붙인다. 정하지 못한 기준은 권장값으로 시작하고 현업이 다시 정한다.
"""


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
            _pandoc(std_md(s["meta"], s["body"]), p, ref, f"산업 표준 업무 운영 매뉴얼 — {sid}")
            made.append(p)
        for d in cur:
            m = d["meta"]
            p = os.path.join(cdir, f"{m['doc_id']}_v{m['version']}.docx")
            _pandoc(sop_md(m, d["body"]), p, ref, f"{name} 업무 운영 매뉴얼 — {m['doc_id']}")
            made.append(p)
        book = BOOK_INTRO + "\n" + PAGE
        book += PAGE.join(std_md(s["meta"], s["body"]) for s in std.values())
        p = os.path.join(out_dir, "산업표준SOP_전체.docx")
        _pandoc(book, p, ref, f"산업 표준 업무 운영 매뉴얼(자동차 부품 제조) — 전체 {len(std)}건", toc=True)
        made.append(p)
        book = PAGE.join(sop_md(d["meta"], d["body"]) for d in cur)
        p = os.path.join(out_dir, f"{name}_SOP_전체.docx")
        _pandoc(book, p, ref, f"{name} 업무 운영 매뉴얼 — 현행 {len(cur)}건", toc=True)
        made.append(p)
    return made
