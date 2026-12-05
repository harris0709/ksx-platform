"""SOP 연결표(Excel) — 연결표 원본(sop_links.yaml)과 작성 값(sop_values.yaml)에서 현업 확인용 산출물을 만든다.

  python -m sopkit links --company mapping/impix [--out docs/SOP]

원본은 YAML이고 Excel은 사본이다(손으로 고치지 않는다). 현업은 노란 칸(확인·의견)만 채워 돌려주고,
컨설턴트가 그 결과를 원본에 반영한 뒤 다시 만든다. 원천 데이터의 '매핑 명세 → 현업 확인 → 승인 기록'과 같은 흐름.
시트: 안내 · ① 문서 대응 · ② 업무 용어 대조 · ③ 회사 기준값 · ④ 연결 개체
"""
from __future__ import annotations

import os

from .cli import _fmt, load_company, load_links, load_std

FONT = "맑은 고딕"


def _v(x):
    """숫자는 숫자로(Excel에서 '텍스트로 저장된 숫자'가 되지 않게), 나머지는 표시 문자열로."""
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else _fmt(x)


def build(std_dir: str, company: str, out_dir: str) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    stds = load_std(std_dir)
    vals, docs = load_company(company)
    links = load_links(company)
    ldocs = links.get("docs") or {}
    comp = vals.get("company") or links.get("company") or os.path.basename(company).upper()
    cur = {d["meta"]["doc_id"]: d["meta"] for d in docs if d["meta"].get("status") == "현행"}

    f_base, f_bold = Font(name=FONT, size=10), Font(name=FONT, size=10, bold=True)
    f_head = Font(name=FONT, size=10, bold=True, color="FFFFFF")
    f_title = Font(name=FONT, size=14, bold=True)
    fill_head = PatternFill("solid", start_color="44546A")
    fill_in = PatternFill("solid", start_color="FFFF00")
    thin = Side(style="thin", color="BFBFBF")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")

    def _print(ws):     # 인쇄: A4 가로, 폭 한 장
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True

    wb = Workbook()
    guide = wb.active
    guide.title = "안내"

    def sheet(title: str, heads: list[tuple[str, int]], rows: list[list], inputs: int = 0):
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
                ws.cell(row=r, column=c).border = box
        _print(ws)
        ws.freeze_panes = "B2"
        ws.auto_filter.ref = f"A1:{get_column_letter(len(heads))}{max(len(rows) + 1, 1)}"
        return ws

    # ① 문서 대응
    rows = []
    for did in sorted(ldocs):
        e, m = ldocs[did], cur.get(did, {})
        sid = e.get("standard", "")
        st = stds.get(sid, {}).get("meta", {})
        cl = ", ".join(f"{a}절→{b}절" for a, b in (e.get("clauses") or {}).items()) or "표준과 같음"
        rows.append([did, m.get("title", ""), m.get("version", ""), m.get("owner", ""), sid, st.get("title", ""),
                     e.get("standard_version", ""), e.get("basis", ""), cl, "\n".join(e.get("review") or []) or "—", None, None, None])
    ws1 = sheet("① 문서 대응", [("회사 문서", 13), ("제목", 26), ("판", 5), ("주관 부서", 14), ("대응 표준", 12), ("표준 제목", 26),
                                ("표준 판", 7), ("작성 방식", 10), ("절 대응(표준→회사)", 22), ("점검 결과", 46),
                                ("확인자", 10), ("확인일", 11), ("의견", 28)], rows, inputs=3)

    # ② 업무 용어 대조
    rows = []
    for i, t in enumerate(links.get("terms") or [], 1):
        rows.append([i, t.get("term", ""), ", ".join(t.get("docs") or []), t.get("answer", ""), t.get("source", ""),
                     t.get("standard", ""), t.get("result", ""), t.get("note", "") or "—", None, None, None])
    ws2 = sheet("② 업무 용어 대조", [("번호", 6), ("업무 용어", 18), ("나오는 문서", 18), ("현업 답변(화면·시스템 기준)", 38),
                                    ("원천 값", 26), ("원장 표준 값", 30), ("판정", 10), ("근거·일자", 30),
                                    ("현업 확인", 11), ("확인자", 10), ("의견", 28)], rows, inputs=3)
    n_terms = len(rows)
    dv = DataValidation(type="list", formula1='"확인,수정 필요"', allow_blank=True)
    ws2.add_data_validation(dv)
    if n_terms:
        dv.add(f"I2:I{n_terms + 1}")

    # ③ 회사 기준값 — 참조 작성 문서는 작성 값, 보유 문서는 본문에 기술
    rows = []
    std_doc = {e.get("standard"): did for did, e in ldocs.items()}
    for sid, s in stds.items():
        did = std_doc.get(sid)
        if not did:
            continue
        ent = (vals.get("docs") or {}).get(sid)
        for p in s["meta"].get("params") or []:
            unit = p.get("unit") or ""
            if ent is None:
                v, src, dec = "본문에 기술", "보유 문서", "보유 문서 기준"
            elif p["name"] in (ent.get("params") or {}):
                v, src, dec = _v(ent["params"][p["name"]]), "작성 값", "결정"
            else:
                v, src, dec = _v(p["default"]), "권장값 그대로", "현업 결정 대상"
            rows.append([sid, s["meta"]["title"], did, p.get("desc", ""), unit, _v(p["default"]), v, src, dec, None, None])
    ws3 = sheet("③ 회사 기준값", [("표준", 11), ("표준 제목", 26), ("회사 문서", 13), ("기준", 30), ("단위", 8), ("권장값", 18),
                                  (f"{comp} 값", 24), ("출처", 13), ("상태", 14), ("결정자", 10), ("의견", 28)], rows, inputs=2)
    n_params = len(rows)

    # ④ 연결 개체
    rows = []
    for did in sorted(ldocs):
        e = ldocs[did]
        rows.append([did, cur.get(did, {}).get("title", ""), ", ".join(e.get("nouns") or []), "\n".join(e.get("links") or []) or "—"])
    sheet("④ 연결 개체", [("회사 문서", 13), ("제목", 26), ("관련 명사", 40), ("연결 개체(명사:식별값)", 40)], rows)

    # 안내
    g = guide
    _print(g)
    g.column_dimensions["A"].width = 26
    g.column_dimensions["B"].width = 90
    g["A1"] = f"{comp} SOP 연결표 — 업무 운영 매뉴얼과 표준·데이터의 대응"
    g["A1"].font = f_title
    lines = [
        ("목적", "매뉴얼은 현업의 업무 말 그대로 두고, 그 문서가 어느 산업 표준에 대응하는지와 매뉴얼의 업무 용어가 데이터의 무엇인지를 이 표로 확인받는다."),
        ("원본", f"mapping/{os.path.basename(os.path.normpath(company))}/sop_links.yaml(연결표), sop_values.yaml(작성 값) — 이 Excel은 자동으로 만든 사본이다. 직접 고치지 않는다."),
        ("현업이 할 일", "노란 칸만 채운다. ② 업무 용어 대조의 '현업 확인'에서 확인 / 수정 필요를 고르고, 수정이 필요하면 의견에 실제 화면·업무 기준을 적는다. ③ 회사 기준값의 '현업 결정 대상'은 회사 기준을 의견에 적는다."),
        ("채우는 예", "② 보류 — 현업 확인: 확인, 확인자: 홍길동(품질경영팀), 의견: (비움) / 양품수량 — 현업 확인: 수정 필요, 의견: 'MES 화면 수량은 포장 후 재고와 다름'"),
        ("반영", "컨설턴트가 돌려받은 의견을 원본(YAML)에 반영하고 다시 만든다(python -m sopkit links). 결과는 S1·S2 승인 기록의 근거가 된다."),
        ("판정의 뜻", "일치: 업무 말 = 데이터 / 연결 추가: 시스템에 있으나 대응이 없어 추가 / 뜻 정정: 같은 말이 다른 뜻이라 정정 / 기록 없음: 매뉴얼에는 있으나 시스템에 기록되지 않음 — AI는 '기록이 없어 판단할 수 없음'으로 답한다"),
        ("작성 방식", "보유: 기업이 가진 매뉴얼을 표준으로 점검·보완 / 참조 작성: 기업에 없던 매뉴얼을 표준을 참조해 새로 씀"),
    ]
    r = 3
    for k, v in lines:
        lab = g.cell(row=r, column=1, value=k)
        lab.font, lab.alignment = f_bold, Alignment(vertical="top")
        c = g.cell(row=r, column=2, value=v)
        c.font, c.alignment = f_base, Alignment(wrap_text=True, vertical="top")
        r += 1
    r += 1
    g.cell(row=r, column=1, value="요약").font = f_bold
    r += 1
    summary = [
        ("회사 현행 문서", f"=COUNTA('① 문서 대응'!A2:A{len(ldocs) + 1})"),
        ("  보유", f"=COUNTIF('① 문서 대응'!H2:H{len(ldocs) + 1},\"보유\")"),
        ("  참조 작성", f"=COUNTIF('① 문서 대응'!H2:H{len(ldocs) + 1},\"참조 작성\")"),
        ("업무 용어", f"=COUNTA('② 업무 용어 대조'!B2:B{n_terms + 1})"),
    ]
    for res in ("일치", "연결 추가", "뜻 정정", "기록 없음"):
        summary.append((f"  {res}", f"=COUNTIF('② 업무 용어 대조'!G2:G{n_terms + 1},\"{res}\")"))
    summary += [("  현업 확인 완료", f"=COUNTIF('② 업무 용어 대조'!I2:I{n_terms + 1},\"확인\")"),
                ("회사 기준값(참조 작성 문서)", f"=COUNTIF('③ 회사 기준값'!H2:H{n_params + 1},\"<>보유 문서\")"),
                ("  현업 결정 대상", f"=COUNTIF('③ 회사 기준값'!I2:I{n_params + 1},\"현업 결정 대상\")")]
    for k, v in summary:
        g.cell(row=r, column=1, value=k).font = f_base
        c = g.cell(row=r, column=2, value=v)
        c.font, c.alignment = f_base, Alignment(horizontal="left")
        r += 1
    r += 1
    g.cell(row=r, column=1, value="범례").font = f_bold
    c = g.cell(row=r, column=2, value="노란 칸 — 현업이 채우는 칸(확인·확인자·의견)")
    c.fill, c.font = fill_in, f_base

    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{comp}_SOP_연결표.xlsx")
    wb.save(path)
    _ = (ws1, ws3)
    return path
