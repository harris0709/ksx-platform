"""sopkit(산업 표준 SOP → 기업 적용본) 회귀 시험. pytest 또는 python으로 실행."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools", "sopkit"))

from sopkit import cli  # noqa: E402

STD = os.path.join(ROOT, "standards", "sop")
CO = os.path.join(ROOT, "mapping", "impix")


def test_standard_set():
    """원본 36건(매뉴얼 1·절차서 29·작업표준 6), 모든 문서가 같은 7절 구성, 본문 파라미터 = 머리말 params."""
    stds = cli.load_std(STD)
    assert len(stds) == 36
    lv = [s["meta"]["level"] for s in stds.values()]
    assert lv.count("매뉴얼") == 1 and lv.count("작업표준") == 6 and lv.count("절차서") == 29
    areas = {s["meta"]["area"] for s in stds.values()}
    assert {"재고", "원가", "SCM"} <= areas                       # 2026-12-04 컨설턴트 요청 영역
    for sid, s in stds.items():
        for n in ("1. 목적·적용 범위", "4. 기준·판정", "6. 기록과 데이터", "7. 관련 KPI·규칙·문서"):
            assert f"## {n}" in s["body"], (sid, n)
        assert set(cli.PARAM.findall(s["body"])) == {p["name"] for p in s["meta"].get("params") or []}, sid


def test_render_and_josa():
    """값 파일 → 적용본: 파라미터·역할(조사 맞춤)·관련 문서 번호를 회사 값으로, 채우지 않은 자리 없음."""
    assert cli._josa("조립팀(D120)", "가") == "이" and cli._josa("품질보증파트(D210)", "이") == "가"
    assert cli._josa("생산관리팀(D300, 원가 겸임)", "는") == "은"
    out = cli.render(STD, CO, write=False)
    assert len(out) == 26
    text = out["SOP-EQ-033_v1.md"][0]
    assert "매주 토요일 19:00에 1회 2시간" in text and "SOP-EQ-010 설비 알람·고장 대응" in text and "{" not in text.split("---", 2)[2]
    assert "generated: sopkit" in text and "standard: STD-EQ-02" in text


def test_company_check():
    """IMPIX: 필수 문서 누락 0, 오류 0(원본 유효성·적용본 최신·보고서 최신)."""
    assert cli.check(STD, CO, ROOT, write=False) == 0


if __name__ == "__main__":     # 맨 끝에 둔다
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)


def test_word_markdown():
    """Word 참조본용 마크다운: 머리말 표·파라미터 표·7절이 들어가고, 묶음에서는 절 제목이 한 단계 내려간다(pandoc 없이)."""
    from sopkit import word
    stds = cli.load_std(STD)
    s = stds["STD-QA-01"]
    md = word.std_md(s["meta"], s["body"])
    assert md.startswith("# STD-QA-01 공정검사·불량 기록") and "| ppm_target | 3,000 |" in md and "## 7. 관련 KPI·규칙·문서" in md
    assert "### 4. 기준·판정" in word.std_md(s["meta"], s["body"], level=2)
    _, docs = cli.load_company(CO)
    cur = [d for d in docs if d["meta"].get("status") == "현행"]
    assert len(cur) == 36 and len({d["meta"]["doc_id"] for d in cur}) == 36
    d = next(d for d in cur if d["meta"]["doc_id"] == "SOP-QA-006")
    md = word.sop_md(d["meta"], d["body"])
    assert "| 판 | 2 |" in md and "STD-QA-02 (판 1)" in md and "사내 작성" in md
