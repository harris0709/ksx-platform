"""sopkit(산업 표준 업무 운영 매뉴얼 → 기업 매뉴얼) 회귀 시험. pytest 또는 python으로 실행."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "sopkit"))

from sopkit import cli  # noqa: E402

STD = os.path.join(ROOT, "standards", "sop")
CO = os.path.join(ROOT, "mapping", "impix")
SECTIONS = ("1. 목적", "2. 적용 범위", "3. 용어 정의", "4. 책임과 권한", "5. 업무 절차", "6. 관리 기준",
            "7. 이상 발생 시 조치", "8. 기록 관리", "9. 관련 문서")


def test_standard_set():
    """표준 36건(매뉴얼 1·절차서 29·작업표준 6), 모든 문서가 같은 9절 + 작성·보완 가이드, 본문 기준값 = 머리말 params,
    본문은 업무 말(IT 표기 없음 — 2026-12-05)."""
    stds = cli.load_std(STD)
    assert len(stds) == 36
    lv = [s["meta"]["level"] for s in stds.values()]
    assert lv.count("매뉴얼") == 1 and lv.count("작업표준") == 6 and lv.count("절차서") == 29
    assert {"재고", "원가", "SCM"} <= {s["meta"]["area"] for s in stds.values()}       # 2026-12-04 컨설턴트 요청 영역
    for sid, s in stds.items():
        manual = s["body"].split("\n## 개정 이력")[0]
        for n in SECTIONS:
            assert f"## {n}\n" in manual, (sid, n)
        assert "\n## 작성·보완 가이드" in s["body"] and "보유 문서 점검" in s["body"], sid
        assert set(cli.PARAM.findall(manual)) == {p["name"] for p in s["meta"].get("params") or []}, sid
        assert cli.it_marks(manual) == [], (sid, cli.it_marks(manual))
        assert s["meta"]["version"] == (3 if sid == "STD-EQ-03" else 2), sid   # EQ-03 3판: 설비가동률·시간 가동률 구분(2026-12-06)


def test_it_marks():
    """매뉴얼에 쓰지 않는 IT 표기: 테이블·필드 이름, 영문 데이터 명칭, 규칙 번호, 부서·공정 코드. 품번·설비 번호·LOT 번호·약어는 업무 말."""
    bad = "MES tb_lot(lot_stat) → LotState HOLD, R-031, 주조가공팀(D110), 공정 P100, 창고 W900, EQ-003"
    found = " ".join(cli.it_marks(bad))
    for w in ("tb_lot", "lot_stat", "LotState", "R-031", "D110", "P100", "W900", "EQ-003"):
        assert w in found, w
    assert cli.it_marks("EWP-A100·HSG-A100 하우징, DCM-02, LOT E261003A1, MES·ERP, 8D, PPM, A 라인, 화면 표시 HIGH, {ppm_target}") == []


def test_render_and_josa():
    """작성 값 → 기업 매뉴얼 초안: 기준값·역할(조사 맞춤)·관련 문서 번호와 제목을 회사 것으로, 머리말은 문서관리 정보만."""
    assert cli._josa("조립팀", "가") == "이" and cli._josa("품질보증파트", "이") == "가"
    assert cli._josa("생산관리팀(원가 담당)", "는") == "은"
    out = cli.render(STD, CO, write=False)
    assert len(out) == 26
    text = out["SOP-EQ-033_v1.md"][0]
    head, body = text.split("---\n", 2)[1:]
    assert "매주 토요일 19시에 2시간" in body and "「설비 알람·고장 대응 절차」(SOP-EQ-010)" in body and "{" not in body
    assert "standard" not in head and "links" not in head and "owner: 설비보전팀" in head
    im = out["SOP-IM-020_v1.md"][0]
    assert "생산관리팀장의 승인" in im and "품질경영팀에 알려" in im and "「부적합품·보류 LOT 처리 절차」" in im   # 에·의 조사, 회사 제목
    for name, (t, _, _) in out.items():
        assert cli.it_marks(t.split("---\n", 2)[2]) == [], name


def test_links():
    """연결표: 현행 36건 모두 표준 대응, 보유 10 · 참조 작성 26, 보유 문서는 점검 결과, 업무 용어 대조 판정 4종 안."""
    links = cli.load_links(CO)
    d = links["docs"]
    assert len(d) == 36 and sum(e["basis"] == "보유" for e in d.values()) == 10
    assert all(e.get("review") for e in d.values() if e["basis"] == "보유")
    assert d["SOP-DC-001"]["clauses"]["7"] == "3" and d["SOP-QA-006"]["clauses"]["6"] == "4"
    assert {t["result"] for t in links["terms"]} <= {"일치", "연결 추가", "뜻 정정", "기록 없음"}
    held = next(t for t in links["terms"] if t["term"] == "보류")
    assert held["standard"] == "Lot.LotState = HOLD" and "MES" in held["answer"]


def test_term_codes():
    """연결표 업무 용어의 원장 코드 값 ↔ 공통코드 확정본(회사 적용) 자동 대조 — 없는 코드는 오류(2026-12-05)."""
    links = cli.load_links(CO)
    errs, n = cli.term_codes(ROOT, CO, links)
    assert errs == [] and n >= 7
    bad = {"terms": [{"term": "가짜", "standard": "Lot.LotState = NOPE"}]}
    errs, n = cli.term_codes(ROOT, CO, bad)
    assert n == 1 and "LotState NOPE" in errs[0]


def test_company_check():
    """IMPIX: 필수 문서 누락 0, 오류 0(표준 유효성·업무 말·연결표·초안 최신·보고서 최신)."""
    assert cli.check(STD, CO, ROOT, write=False) == 0


def test_word_markdown():
    """Word 참조본용 마크다운: 표준은 〔권장값〕과 회사가 정할 기준 표, 기업 매뉴얼은 문서관리 정보만(pandoc 없이)."""
    from sopkit import word
    s = cli.load_std(STD)["STD-QA-01"]
    md = word.std_md(s["meta"], s["body"])
    assert md.startswith("# STD-QA-01 공정검사·불량 기록 절차") and "〔3,000〕 PPM" in md and "| 공정 불량률 목표 | 3,000 | PPM |" in md
    assert "### 6. 관리 기준" in word.std_md(s["meta"], s["body"], level=2) and "nouns" not in md and "QM05" not in md
    _, docs = cli.load_company(CO)
    cur = [d for d in docs if d["meta"].get("status") == "현행"]
    assert len(cur) == 36 and len({d["meta"]["doc_id"] for d in cur}) == 36
    d = next(d for d in cur if d["meta"]["doc_id"] == "SOP-QA-006")
    md = word.sop_md(d["meta"], d["body"])
    assert "| 판 | 2 |" in md and "| 주관 부서 | 품질경영팀 |" in md and "STD-" not in md


def test_links_xlsx(tmp_path=None):
    """SOP 연결표 Excel: 시트 5개, 문서 36 · 업무 용어 18 · 회사 기준값(현업 결정 대상 23), 현업 확인란은 노란 칸."""
    import tempfile
    from openpyxl import load_workbook
    from sopkit import links_xlsx
    out = links_xlsx.build(STD, CO, str(tmp_path or tempfile.mkdtemp()))
    wb = load_workbook(out)
    assert wb.sheetnames == ["안내", "① 문서 대응", "② 업무 용어 대조", "③ 회사 기준값", "④ 연결 개체"]
    assert wb["① 문서 대응"].max_row == 37 and wb["② 업무 용어 대조"].max_row == 21 and wb["④ 연결 개체"].max_row == 37
    p = wb["③ 회사 기준값"]
    assert sum(1 for r in p.iter_rows(min_row=2, values_only=True) if r[8] == "현업 결정 대상") == 23
    t = wb["② 업무 용어 대조"]
    assert t["B2"].value == "보류" and t["G2"].value == "일치" and t["I2"].fill.start_color.rgb.endswith("FFFF00")


if __name__ == "__main__":     # 맨 끝에 둔다 — 중간에 두면 그 아래 시험은 스크립트 실행(CI)에서 빠진다
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)
