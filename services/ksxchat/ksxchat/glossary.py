"""AI 용어 사전(Excel) — 대화 AI의 데이터 사전이 아는 말과 그 뜻을 사람이 확인할 수 있게 내보낸다(2026-12-05).

  PYTHONPATH=services/ksxchat python -m ksxchat.glossary [--repo .] [--out mapping/impix/S9_AI용어사전_IMPIX.xlsx]

데이터 사전(dictionary.py)은 별도 파일이 아니라 산출물(명사 카드·S2 매핑 명세·공통코드 확정본·S1 원천 분석·연결표·원천 성격)을
질문마다 모아 쓴다. 이 Excel은 그 결과를 한눈에 보이는 사본이다 — 원천 산출물을 고치면 다시 만든다(손으로 고치지 않는다).
현업은 노란 칸(확인·의견)만 채워 돌려주고, 컨설턴트가 원천 산출물에 반영한다.
"""
from __future__ import annotations

import argparse
import os

from .dictionary import Dictionary

FONT = "맑은 고딕"


def build(repo: str, out: str) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    d = Dictionary(repo)
    f_base, f_bold = Font(name=FONT, size=10), Font(name=FONT, size=10, bold=True)
    f_head, f_title = Font(name=FONT, size=10, bold=True, color="FFFFFF"), Font(name=FONT, size=14, bold=True)
    fill_head, fill_in = PatternFill("solid", start_color="44546A"), PatternFill("solid", start_color="FFFF00")
    thin = Side(style="thin", color="BFBFBF")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")

    wb = Workbook()
    guide = wb.active
    guide.title = "안내"

    def page(ws):
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True

    def sheet(title, heads, rows, inputs=0, check_col=None):
        ws = wb.create_sheet(title)
        for c, (h, w) in enumerate(heads, 1):
            cell = ws.cell(row=1, column=c, value=h)
            cell.font, cell.fill, cell.border = f_head, fill_head, box
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            ws.column_dimensions[get_column_letter(c)].width = w
        for r, row in enumerate(rows, 2):
            for c, v in enumerate(row, 1):
                cell = ws.cell(row=r, column=c, value=v)
                cell.font, cell.border, cell.alignment = f_base, box, wrap
            for c in range(len(heads) - inputs + 1, len(heads) + 1):
                ws.cell(row=r, column=c).fill = fill_in
        if check_col and rows:
            dv = DataValidation(type="list", formula1='"확인,수정 필요"', allow_blank=True)
            ws.add_data_validation(dv)
            dv.add(f"{check_col}2:{check_col}{len(rows) + 1}")
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(heads))}{max(len(rows) + 1, 1)}"
        page(ws)
        return len(rows)

    # ① 매뉴얼 업무 용어(SOP 연결표)
    rows = [[b.get("term", ""), ", ".join(b.get("docs") or []), b.get("answer", ""), b.get("standard", ""), b.get("result", ""),
             b.get("note", "") or "—", b.get("noun") or "—", None, None] for b in d.biz]
    n1 = sheet("① 업무 용어(매뉴얼)", [("업무 용어", 20), ("나오는 매뉴얼", 18), ("현업 답변(화면·시스템 기준)", 38), ("원장 값", 32),
                                   ("판정", 10), ("근거·일자", 30), ("연결 명사", 18), ("현업 확인", 11), ("의견", 28)], rows, 2, "H")

    # ② 회사 코드(S2 공통코드 확정본 — 회사 적용)
    rows = [[r["group"], r.get("group_name", ""), r.get("company_code") or r["code"], r.get("company_name") or r.get("name", ""),
             r.get("name", ""), r.get("source", "") or "—", r.get("status", ""), None, None] for r in d.company_codes]
    n2 = sheet("② 회사 코드", [("코드 그룹", 26), ("그룹 이름", 16), ("코드", 12), ("회사 이름", 20), ("표준 이름", 20),
                              ("원천 대응(시스템·그룹·코드)", 40), ("상태", 12), ("현업 확인", 11), ("의견", 28)], rows, 2, "H")

    # ③ 열의 회사 뜻(S2 매핑 명세의 열 뜻)
    rows = []
    for noun in sorted(d.notes):
        ko = {a["en"]: a.get("ko", "") for a in (d.cards.get(noun) or {}).get("attributes") or []}
        nko = (d.cards.get(noun) or {}).get("ko", "")
        for col, notes in sorted(d.notes[noun].items()):
            rows.append([noun, nko, col, ko.get(col, ""), "\n".join(notes), None, None])
    n3 = sheet("③ 열의 회사 뜻", [("명사", 22), ("명사 이름", 16), ("열", 26), ("열 이름", 18), ("이 회사에서의 뜻(S2 매핑 명세·원천 설명)", 60),
                                 ("현업 확인", 11), ("의견", 28)], rows, 2, "F")

    # ④ 현장 용어(S1 원천 테이블의 업무 의미)
    rows = [[w, ", ".join(sorted(ns))] for w, ns in sorted(d.field.items()) if ns]
    n4 = sheet("④ 현장 용어", [("현장 말(S1 업무 의미)", 24), ("이어지는 명사", 60)], rows)

    # ⑤ 원천 성격·판단 규칙
    rows = []
    for k, v in sorted(d.views.items()):
        for line in (v if isinstance(v, list) else [v]):
            rows.append(["판단 규칙" if k.startswith("_") else "원천 성격", k.lstrip("_"), str(line)])
    for noun, lst in sorted(d.origin.items()):
        rows.append(["원천", noun, "; ".join(lst)])
    n5 = sheet("⑤ 원천·판단 규칙", [("구분", 12), ("명사·규칙", 24), ("내용", 100)], rows)

    # ⑥ 원천 ID 대응(S2 xref)
    rows = [[noun, x] for noun, lst in sorted(d.xref.items()) for x in lst]
    n6 = sheet("⑥ 원천 ID 대응", [("명사", 22), ("원천 → 표준 ID", 60)], rows)

    g = guide
    page(g)
    g.column_dimensions["A"].width = 26
    g.column_dimensions["B"].width = 100
    g["A1"] = "AI 용어 사전 — 대화 AI가 아는 말과 그 뜻"
    g["A1"].font = f_title
    info = [
        ("목적", "대화 AI는 질문을 해석할 때 데이터 사전으로 업무 말을 원장의 명사·열·코드로 바꾼다. 이 표는 AI가 어떤 말을 어떤 뜻으로 아는지 현업이 확인하게 한다."),
        ("원본", "이 Excel은 자동으로 만든 사본이다. 원본은 ① SOP 연결표(sop_links.yaml) ② S2 공통코드 확정본(company_codes.csv) ③ S2 매핑 명세 ④ S1 원천 분석 ⑤ 원천 성격(s9/source_views.yaml) ⑥ S2 ID 대응표(xref.csv)이고, 원본을 고치면 AI가 바로 그 뜻으로 읽는다."),
        ("현업이 할 일", "①~③의 노란 칸에서 확인 / 수정 필요를 고르고, 수정이 필요하면 의견에 실제 업무의 뜻을 적는다."),
        ("반영", "컨설턴트가 의견을 원본 산출물에 반영하고 다시 만든다(python -m ksxchat.glossary). 다음 시스템 검증 회차에서 효과를 본다."),
        ("판정의 뜻(①)", "일치 / 연결 추가(시스템에 있으나 대응이 없어 추가) / 뜻 정정(같은 말 다른 뜻) / 기록 없음(시스템에 기록이 없음 — AI가 지어내지 않음)"),
    ]
    r = 3
    for k, v in info:
        lab = g.cell(row=r, column=1, value=k)
        lab.font, lab.alignment = f_bold, Alignment(vertical="top")
        c = g.cell(row=r, column=2, value=v)
        c.font, c.alignment = f_base, Alignment(wrap_text=True, vertical="top")
        r += 1
    r += 1
    g.cell(row=r, column=1, value="요약").font = f_bold
    r += 1
    counts = [("① 업무 용어(매뉴얼)", f"=COUNTA('① 업무 용어(매뉴얼)'!A2:A{n1 + 1})"),
              ("② 회사 코드", f"=COUNTA('② 회사 코드'!A2:A{n2 + 1})"),
              ("③ 열의 회사 뜻", f"=COUNTA('③ 열의 회사 뜻'!A2:A{n3 + 1})"),
              ("④ 현장 용어", f"=COUNTA('④ 현장 용어'!A2:A{n4 + 1})"),
              ("⑤ 원천·판단 규칙", f"=COUNTA('⑤ 원천·판단 규칙'!A2:A{n5 + 1})"),
              ("⑥ 원천 ID 대응", f"=COUNTA('⑥ 원천 ID 대응'!A2:A{n6 + 1})"),
              ("현업 확인 완료(①~③)", f"=COUNTIF('① 업무 용어(매뉴얼)'!H2:H{n1 + 1},\"확인\")+COUNTIF('② 회사 코드'!H2:H{n2 + 1},\"확인\")"
                                    f"+COUNTIF('③ 열의 회사 뜻'!F2:F{n3 + 1},\"확인\")")]
    for k, v in counts:
        g.cell(row=r, column=1, value=k).font = f_base
        c = g.cell(row=r, column=2, value=v)
        c.font, c.alignment = f_base, Alignment(horizontal="left")
        r += 1
    r += 1
    g.cell(row=r, column=1, value="범례").font = f_bold
    c = g.cell(row=r, column=2, value="노란 칸 — 현업이 채우는 칸(확인·의견)")
    c.fill, c.font = fill_in, f_base
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    wb.save(out)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="ksxchat.glossary")
    ap.add_argument("--repo", default=os.getcwd())
    ap.add_argument("--out", default="mapping/impix/S9_AI용어사전_IMPIX.xlsx")
    a = ap.parse_args(argv)
    print("AI 용어 사전:", build(a.repo, os.path.join(a.repo, a.out) if not os.path.isabs(a.out) else a.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
