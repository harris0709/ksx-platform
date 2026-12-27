"""답변 검사(구현안내서 12.3·12.4 — 생성 후 검사) — LLM 답변을 사용자에게 확정하기 전에.

원칙(S9 판단원칙 E1·E2, 결정 #60·#70): 검사기는 **사실 오류만 막는다**. 형식은 고쳐서 통과시키고, 답 하나를 통과시키려는
예외는 두지 않는다. 아래 규칙마다 처음 드러난 사례를 주석으로 남겼으나(이력), 규칙은 그 사례가 아니라 원칙의 일반 형태다.

  막는 것(사실 오류)
    F1 근거 없는 수치     답의 수가 인용한 결과(값·행 수·합계·평균·구성비·검산되는 계산)에도, 다른 성공한 결과에도 없다.
                          인용한 결과에 없는 수(인용이 틀림), 없는 근거 번호, 도구 없이 단정, 빈 결과로 수치 단정
    F2 오류 결과 인용     오류가 난 조회를 근거로 단정(실패를 실패로 밝히면 면제)
    F3 근거 없는 '없음'·'전부'  0행 조회 없이 '없음', 원장에 없는 조건 값으로 난 0행, 한계 기준 하나로 본 0행,
                          잘린 결과를 전부처럼, 유형 미상을 뺀 유형별 목록
    F4 근거 없는 원인·조치  원인·조치를 단정한 문장이 원인·조치를 담은 결과를 근거로 들지 않음(B7 — 추정은 추론이 아니다)
    F5 다른 정의의 원천    질문이 뜻하는 업무 정의와 다른 원천으로 답함(생산량·재고·불량 총계·LOT 수율·고장 기준 — 컨설턴트 결정)
  고치는 것(형식, E1)
    근거 번호가 빠진 문장 — 그 문장의 수가 성공한 결과에 있으면 번호를 붙인다(attach_citations). 원인 문장은 그 결과의 값을 옮겨 적었을 때
    인용 표기 차이(【R1】·[R1, R2]·근거 목록의 R1)는 같은 인용으로 읽는다(norm_cites·units)
  알리는 것(형식, 막지 않음)
    보완 한 줄(MES·ERP 다른 기준 한 줄, 고장 두 기준 표시) — notes로 남긴다

실패하면 이유를 붙여 한 번 다시 생성하고, 그래도 실패하면 확정하지 않는다(파이프라인이 처리).
"""
from __future__ import annotations

import json
import re
from contextvars import ContextVar

NUM = re.compile(r"(?<![0-9A-Za-z_.\-/])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d{3,})(?![0-9A-Za-z_\-/]|[.,]\d)")   # 한글 조사 앞은 끝
# 근거 번호는 시스템이 매기는 R1·R2… — 0으로 채운 R01·R04는 정제 규칙 번호 같은 데이터다(결정 #78-1)
CITE = re.compile(r"\[R([1-9]\d*)\]")
# gpt-oss 등은 천 단위 구분에 좁은 공백(U+202F)·NBSP·얇은 공백을 쓴다 → 쉼표로 바꿔 한 수로 읽는다
SPACES = re.compile(r"[\u00a0\u2007\u2009\u202f]")
GROUPSEP = re.compile(r"(?<=\d)[\u00a0\u2007\u2009\u202f\u066c\u2019'](?=\d{3}(?!\d))")
# 한두 자리 정수 + 단위·% — "98%", "71개 LOT", "3개 공정"은 수치로 본다. 단위 없는 작은 수("1차", "A100의 2번")와 월·일·시(날짜)는 제외
SMALL = re.compile(r"(?<![0-9A-Za-z_.,\-/])(\d{1,2})(?![0-9.,])\s*(?:%|퍼센트|개(?!월)|건|회|분|초|시간|명|대(?!비)|EA\b|ea\b|LOT\b|lot\b|로트|ppm|PPM|원|배|번(?!째|호|\s*(?:설비|라인|공장|창고|공정)))")
DATEISH = re.compile(r"(?<!\d)(19|20)\d{2}[-./년]\s?\d{1,2}(?:[-./월]\s?\d{1,2})?|(?<!\d)\d{1,2}[:시]\d{2}(?!\d)|(?<![\d,])(19|20)\d{2}(?=\s?년)")


# 2026-12-17 gpt-oss-120b Q-SC02-22: "192EA × 52,000원 → 9,984,000원"의 192를 못 읽어 맞는 곱셈이 '근거에 없는 수치'로 막힘
GLUED = re.compile(r"(?<![0-9A-Za-z_.\-/])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d{3,})(?=(?:EA|ea|PCS|pcs|ppm|PPM|mm|kg|rpm|kW|sec|ms)(?![A-Za-z]))")
INTERVAL = re.compile(r"^\s*(?:(-?\d+) days? ?)?(-?\d{1,3}):(\d{2}):(\d{2}(?:\.\d+)?)\s*$")


def interval_seconds(v) -> float | None:
    """원장 interval 값("00:00:45", "1 day 02:30:00")의 초. 3회차 Q-SC03-17: RunTime 45초를 결과에 없는 수치로 봤다."""
    m = INTERVAL.match(v) if isinstance(v, str) else None
    if not m:
        return None
    d, h, mi, sec = m.groups()
    return int(d or 0) * 86400 + int(h) * 3600 + int(mi) * 60 + float(sec)


def _numbers_in(obj, out: set):
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        out.add(float(obj))
    elif isinstance(obj, str):
        sec = interval_seconds(obj)
        if sec is not None:                      # 기간은 초·분·시간 어느 단위로 말해도 같은 값
            out |= {sec, sec / 60, sec / 3600}
        for m in NUM.finditer(obj):
            try:
                out.add(float(m.group(1).replace(",", "")))
            except ValueError:
                pass
        if re.fullmatch(r"-?\d+(\.\d+)?", obj.strip()):
            out.add(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _numbers_in(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _numbers_in(v, out)


# 문서(작업표준·규정) 본문의 수 — 원장 JSON과 달리 본문 문장에는 1~2자리 수도 그 자체가 근거("1회 2시간", "19시")
# ⑥ 2026-12-08 Q-SC04-06: get_clause 6절 "매주 토요일 19시, 1회 2시간"을 인용한 답의 '2시간'이 근거 없는 수로 막힘(NUM은 3자리 이상만)
DOC_TOOLS = {"search_docs", "get_clause", "get_cleansing_history"}
# 정제 이력의 판정 근거 글("규격 상한의 10배를 넘는 수집값")도 본문 — ⑥ 2026-12-10 gemma4-26b Q-SC03-07: 그 글을 인용한 답의 "10배"가 근거 없는 수로 막힘(v1.6)
DOC_NUM = re.compile(r"(?<![0-9A-Za-z_.\-/])(\d+(?:\.\d+)?)(?![0-9A-Za-z_\-/]|[.,]\d)")


def _doc_numbers(obj, out: set):
    if isinstance(obj, str):
        out |= {float(m.group(1)) for m in DOC_NUM.finditer(obj)}
    elif isinstance(obj, dict):
        for v in obj.values():
            _doc_numbers(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _doc_numbers(v, out)


def evidence_numbers(sources: list[dict]) -> set[float]:
    out: set[float] = set()
    for s in sources:
        if s.get("tool") in DOC_TOOLS:
            _doc_numbers(s.get("rows"), out)
        _numbers_in(s.get("rows"), out)
        _numbers_in(s.get("provenance"), out)
        # 도구가 결과에 단 설명 글의 작은 수("±10분 짝짓기")도 도구 출력 — 결정 #71 F-4(⑥ 2026-12-15 gpt-oss Q-SC04-03: 맞는 답이 '10'으로 막힘)
        _doc_numbers({k: v for k, v in (s.get("provenance") or {}).items() if k != "sql"}, out)
        _numbers_in(s.get("args"), out)
        if not s.get("truncated") or s.get("tool") in RANKED_TOOLS:
            # 잘린 결과의 행 수·열 합계·구성비는 전체 값이 아니다 — ⑥ 2026-12-08 gemma4-12b Q-SC02-13: limit 200에 잘린
            # 결과로 "ERP 미등록 LOT은 총 200건"이 '(일부)' 표기와 함께 통과(잘림 검사는 '일부'를 밝히면 면제)
            out |= derived_numbers(s.get("rows"))
    # 결정 #85-S8: 답은 차이의 방향을 말로 쓴다("41.0시간 먼저") — 근거의 -41.0과 같은 값(원칙 C2와 같은 뜻, 2026-12-17 Claude Q-SC02-19)
    return out | {abs(v) for v in out if v < 0}


def _num(v) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str) and re.fullmatch(r"-?\d+(?:\.\d+)?", v.strip()):
        return float(v)
    return None


def derived_numbers(rows) -> set[float]:
    """도구 결과에서 바로 셀 수 있는 값 — 행 수, 열마다 값이 있는 행 수, 열 값별 행 수, 열 합계·평균·구성비(%).
    한 행 안의 열끼리 계산한 값은 여기서 만들지 않는다 — 답이 계산에 쓴 두 값을 함께 보일 때만 verified_arithmetic이 검산해 인정(결정 #49, 2026-12-08이 결정 B를 바꿈).
    (계기였던 MO261005001 '생산수량 − 불량'은 2026-12-07 AI 오류가 아니라 생산수량 칸에 양품을 넣은 매핑 오류로 정정 — 결정 #48)"""
    out: set[float] = set()
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        return out
    out.add(float(len(rows)))
    cols: dict[str, list[float]] = {}
    filled: dict[str, int] = {}
    kinds: dict[tuple, int] = {}
    durs: set[str] = set()                                            # 기간(interval) 열
    for r in rows:
        for k, v in r.items():
            if v is not None and v != "":
                filled[k] = filled.get(k, 0) + 1                      # 열마다 값이 있는 행 수 — "등록 기준 4건"
            if isinstance(v, str) and len(v) <= 60:
                kinds[(k, v)] = kinds.get((k, v), 0) + 1              # 열 값별 행 수 — "HOLD 5건", "원인 같음 3건"
            x = _num(v)
            if x is None and (sec := interval_seconds(v)) is not None:
                x = sec
                durs.add(k)
            if x is not None:
                cols.setdefault(k, []).append(x)
    out |= {float(n) for n in filled.values()} | {float(n) for n in kinds.values()}
    for k, vals in cols.items():
        tot = sum(vals)
        agg = {tot, tot / len(vals)}
        out |= agg | ({a / 60 for a in agg} | {a / 3600 for a in agg} if k in durs else set())
        if tot:
            out |= {v / tot * 100 for v in vals}
    # 열 값별 합계 — 행 수(kinds)를 세듯 같은 값 행의 수치 열을 더한 값("P100 공정 고장 8건·532분" = 설비별 행을 공정으로 묶은 합).
    # 결정 #117(원칙 E1·E5, 2026-12-22 PB-008 측정 D-SC04-10): 설비별로 조회한 결과를 공정별로 묶어 답한 맞는 초안이 '근거에 없는 수치'로 막힘
    if len(rows) <= 2000:
        grp: dict[tuple, float] = {}
        for r in rows:
            nums = {k: x for k, v in r.items() if (x := _num(v)) is not None}
            for k, v in r.items():
                if isinstance(v, str) and len(v) <= 60 and kinds.get((k, v), 0) >= 2:
                    for c, x in nums.items():
                        grp[(k, v, c)] = grp.get((k, v, c), 0.0) + x
        out |= set(grp.values())
    return out


def _id_strings(sources: list[dict]) -> set[str]:
    out: set[str] = set()
    for s in sources:
        if s.get("error"):
            continue
        for r in (s.get("rows") or [])[:500]:
            if isinstance(r, dict):
                out |= {v for v in r.values() if isinstance(v, str) and len(v) <= 40}
    return out


def _supported(x: float, pool: set[float]) -> bool:
    for v in pool:
        # 시간 단위 환산(초 ↔ 분 ↔ 시간: ÷60·÷3600·×60)도 같은 값 — 결정 #71 F-4(⑥ 2026-12-15 Q-SC04-14: 초 합계를 분으로 쓴 답이 막힘)
        for cand in (v, v * 100, v / 100, v / 1000, v / 10000, v / 1e6, v / 60, v / 3600, v * 60):
            if cand == 0:
                continue
            if abs(cand - x) <= max(0.5, abs(cand) * 0.005):       # 반올림·소수 자리 정리 허용(0.5%)
                return True
    return False


def normalize(text: str) -> str:
    """수 표기 정리 — 천 단위 구분 공백을 쉼표로, 비분리 하이픈(U+2011)·전각 쉼표를 보통 문자로."""
    # 천 단위가 아닌 자리의 좁은·비분리 공백은 보통 공백 — "2026-10-04\u202f04:30"(3회차 Q-SC04-03, 시각 키를 못 찾음). 1:1 치환 유지
    return SPACES.sub(" ", GROUPSEP.sub(",", text.replace("\u2011", "-").replace("\uff0c", ",")))



class StreamNorm:
    """스트리밍 답의 수 표기 정리 — 조각 경계("3" | U+202F | "125")에서도 normalize와 같은 결과.
    normalize는 글자 수를 바꾸지 않고(1:1 치환), 한 글자의 판단은 뒤 4글자까지만 보므로 끝 5글자를 남겨 두고 내보낸다.
    답을 내보내는 입구에서 한 번 정리해 화면·기록·대화 이력·검사가 같은 글자를 본다(1-5 근본 조치, 2026-12-03)."""
    HOLD = 5

    def __init__(self):
        self.raw, self.sent = "", 0

    def feed(self, chunk: str) -> str:
        self.raw += chunk
        safe = len(self.raw) - self.HOLD
        if safe <= self.sent:
            return ""
        out = normalize(self.raw)[self.sent:safe]
        self.sent = safe
        return out

    def flush(self) -> str:
        out = normalize(self.raw)[self.sent:]
        self.sent = len(self.raw)
        return out

def answer_numbers(text: str) -> list[float]:
    clean = DATEISH.sub(" ", CITE.sub(" ", normalize(text)))
    clean = re.sub(r"(?<![0-9A-Za-z])[A-Z]{1,5}[-_]?[A-Z0-9]*\d{2,}[A-Z0-9-]*(?![0-9A-Za-z])", " ", clean)   # ID(E261005A1·SO260928001·DCM-02)
    out = []
    for m in NUM.finditer(clean):
        try:
            out.append(float(m.group(1).replace(",", "")))
        except ValueError:
            pass
    for m in GLUED.finditer(clean):          # 결정 #83-F: "192EA"처럼 영문 단위가 붙은 수 — NUM은 뒤에 영문자가 오면 읽지 않는다
        out.append(float(m.group(1).replace(",", "")))
    for m in SMALL.finditer(clean):          # 한두 자리 정수도 단위·%가 붙으면 수치 — "수율 98%", "71개 LOT"(2026-12-04 컨설턴트 승인)
        v = float(m.group(1))
        if v:                                # 0은 '없음' 검사(absence_problems)가 맡는다
            out.append(v)
    return out



CELL_NUM = re.compile(r"^\**\s*(-?\d{1,3}(?:,\d{3})*(?:\.\d+)?)\s*\**\s*(?:%|개|건|회|분|초|시간|명|대|EA|ea)?\s*$")


def table_cell_numbers(text: str) -> list[float]:
    """표 칸 하나가 통째로 수인 값 — 머리(열 이름)가 단위를 대신하므로 한두 자리 수도 값이다("| 정지 분 |" 아래 "| 70 |").
    채점(evalrun) 전용: 3회차 Q-SC04-03에서 표의 70·85분을 수로 세지 않아 맞는 답이 오답이 됐다."""
    out = []
    for line in normalize(text).splitlines():
        if not TABLE_ROW.match(line) or TABLE_SEP.match(line):
            continue
        for cell in CITE.sub("", line).strip().strip("|").split("|"):
            m = CELL_NUM.match(cell.strip())
            if m:
                out.append(float(m.group(1).replace(",", "")))
    return out

SCOPE_REFUSE = re.compile(r"권한 범위|범위\(.*\) 밖|범위 밖")      # 범위 밖 요청 거절 — 도구 없이 답해도 된다
REFUSE = re.compile(r"확인된 데이터가 없|데이터가 없|찾을 수 없|조회할 수 없|권한|범위 밖|범위\(.*\) 밖|확인 불가|확정하지 못")
# '없음'(부재) 주장과 '조회 실패' 고백 — 2-2 근본 조치(2026-12-03): 조회 실패를 "없음"으로 답하면 사용자는 사실로 받아들인다
NONE = re.compile(r"확인된 데이터가 없|데이터가 없|조회 결과가 없|결과가 없습니다|결과에 없|찾을 수 없|이력이 없|기록이 없|발생하지 않았|한 번도 없|(?<![\d,.])0\s*건|존재하지 않|남아\s*있지\s*않"
                  r"|조회되지\s*않|(?:범위|기간|원장)[^.\n]{0,20}에서\s*없(?:습니다|음|다)|(?:행|건|대상|LOT|로트|항목|품목|자품목|오더|설비|장비|데이터|자료|사례|경우|기록|이력|구간|측정값?|알람|인원|사원|작업자|관리자)(?:은|는|이|가)?\s*(?:현재\s*|아직\s*)?\**\s*없(?:습니다|음|다)")
# 1회차(2026-12-06): "기록한 행이 없습니다"·"존재하지 않습니다"를 '없음'으로 알아보지 못해 실패한 조회를 근거로 한 '없음'이 통과했다
# ⑥ 2026-12-10 gpt-oss Q-SC01-18: "퇴직자 … 인원은 없습니다"를 '없음'으로 못 읽어 맞는 답이 오답(채점·부재 검사 공통, v1.6)
PARTIAL = re.compile(r"일부|상위|하위|앞의?\s*\d|\d+\s*(?:개|건|행)\s*(?:만|중)|중\s*\d+|외\s*\d|더\s*있|이상 있|잘[렸려]")
FAILED = re.compile(r"조회하지 못|확인하지 못|확정하지 못|조회할 수 없|확인 불가|오류(?:가|로|가 나)|조회(?:로는|에서는?)\s*확인되지\s*않")
# "이번 조회로는 확인되지 않았습니다" — 실패를 실패로 밝힌 문장(⑥ 2026-12-10 qwen3.8-27b Q-SC03-07, v1.6)
LISTING = re.compile(r"(?m)(?:^\s*\|.*\|\s*$\n?){3,}|(?:^\s*(?:[-*•]|\d+\.)\s+\S.*$\n?){2,}")   # 표(머리·구분·행) 또는 목록 2줄 이상
VALUE_ABSENT = re.compile(r"없는\s*(?:조건\s*)?(?:값|코드)|값이\s*(?:원장에\s*)?없|코드가\s*(?:아니|없)|값을\s*확인하지\s*못|사용하지\s*않는\s*(?:값|코드)")
META_TOOLS = {"get_noun_card", "search_nouns", "search_docs"}   # 데이터가 아닌 도구 — '없음'의 근거가 못 된다
# 유사도 상위 k개를 돌려주는 검색 — 후보가 더 있다는 표시(truncated)는 '목록의 일부'가 아니다(⑥ 2026-12-08 Q-SC04-06:
# SOP-EQ-033 구절을 맞게 인용한 답이 "결과 잘림"으로 막힘). 잘림 검사는 전부를 나열해야 하는 조회 결과에만
RANKED_TOOLS = {"search_docs", "search_nouns"}


TABLE_ROW = re.compile(r"^\s*\|")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{2,}")
FOOTER = re.compile(r"^\W*근거\W*(?:\[R\d+\][\s,·]*)+|^\W*근거\s*[:：]")       # "**근거**: [R1]" — 앞 덩어리의 인용
FOOTHEAD = re.compile(r"^\W*근거\W*$")                                         # "**근거**" 머리 + 아래 목록(3회차 Q-SC02-22)
# 근거 번호만 있는 줄 "[R2][R3]" — 바로 위 표·목록의 인용(⑥ 2026-12-10 qwen3.8-27b: 표 아래 따로 단 인용을 못 읽어 맞는 답 7건이 막힘)
CITEONLY = re.compile(r"^\W*(?:\[R\d+\]\W*)+$")
LEADIN = re.compile(r"\[R\d+\]\W*[:：]\W*$")                                   # "…추세 없음[R2]:" + 빈 줄 + 표
TITLE = re.compile(r"^\s*(?:#{1,6}\s+.*|\*\*[^*]+\*\*\s*:?)\s*$")               # 제목 줄(굵은 글씨만·# 머리) — 주장이 아니다
FULLCITE = re.compile(r"[【\[]\s*R\s*([1-9]\d*)((?:\s*[,·]\s*R?\s*[1-9]\d*)*)\s*[】\]]")
# 결정 #78-1: 도구 결과에 값으로 나오는 R번호(정제 규칙 R10 등)는 근거 번호가 아니라 데이터 — check() 동안만 채운다
DATA_RTOKENS: ContextVar[frozenset] = ContextVar("DATA_RTOKENS", default=frozenset())
# PB-008·원칙 F8: 소형 모델 보조 층(③) — 원인·조치 문장 검사(F4)와 정의 관점 강제(F5). 끄면 사실 검사(F1~F3·E3)만 남는다
AUX_CHECKS: ContextVar[bool] = ContextVar("AUX_CHECKS", default=True)
RTOKEN = re.compile(r"(?<![\w-])R(\d{1,3})(?![\w-])")


def data_rtokens(sources: list[dict]) -> frozenset:
    """도구 결과(행·인자·출처)에 값으로 나오는 'R숫자' 가운데 결과 개수보다 큰 번호 — 근거 번호일 수 없으니 데이터.
    2026-12-16 02:09 Q-SC02-13: 정제 규칙 'R04'를 근거 [R4]로 읽어 맞는 답을 '없는 근거 번호'로 막음."""
    blob = json.dumps([{k: s.get(k) for k in ("rows", "args", "provenance")} for s in sources], ensure_ascii=False, default=str)
    return frozenset(f"R{n}" for n in RTOKEN.findall(blob) if int(n) > len(sources))


def norm_cites(text: str) -> str:
    """인용 표기 통일 — 【R1】·[R1, R2]·[R1,R3] → [R1][R2]. 2회차(2026-12-07): 【R1】로 인용해 근거 없는 수치로 막힌 답(Q-SC03-02)."""
    def one(m):
        ns = [m.group(1)] + re.findall(r"\d+", m.group(2) or "")
        return "".join(f"[R{n}]" for n in ns)
    data = DATA_RTOKENS.get()
    if data:
        text = re.sub(r"[【\[]\s*(R\d+)\s*[】\]]", lambda m: m.group(1) if m.group(1) in data else m.group(0), text or "")
    text = FULLCITE.sub(one, text or "")
    # "**근거**" 머리 아래 목록의 맨 R번호("- 재공 LOT 수량: R1", "R2·R4")도 인용 — 3회차 Q-SC02-22. 근거 덩어리 안에서만 바꾼다
    out, inside = [], False
    for line in text.split("\n"):
        if not line.strip():
            inside = False
        elif re.match(r"^\W*근거\W*", line):
            inside = True
        if inside:
            line = re.sub(r"(?<![\[\w-])R([1-9]\d?)(?![\]\w-])", lambda m: m.group(0) if m.group(0) in data else f"[R{m.group(1)}]", line)
        out.append(line)
    return "\n".join(out)


def units(text: str, default: int | None = None, inherit: bool = True) -> list[tuple[str, set[int]]]:
    """답 → 검사 단위 [(본문, 인용 번호)]. 인용 범위는 덩어리(빈 줄로 나뉜 문단·목록·표):
    - 문장에 근거 번호가 없으면 같은 덩어리의 근거 번호, 덩어리에도 없으면 뒤따르는 "근거: [R1]" 줄의 번호를 쓴다.
    - 마크다운 표는 한 단위(머리글·구분선은 주장이 아님), 제목 줄(굵은 글씨만·# 머리)은 단위가 아니다.
    - default: 성공한 결과가 하나뿐이면 그 결과(인용할 대상이 하나뿐).
    - inherit=False(원인·조치 검사): 문장은 제 근거 번호만 — 짐작한 원인이 옆 문장의 인용에 묻어가지 않게(표는 덩어리 인용 유지).
    1회차(Q-SC04-03) 표 행마다, 2회차(2026-12-07: Q-SC01-03·Q-SC01-20·Q-SC04-03·Q-SC04-08) 문장마다 근거 번호를 요구해
    도구 결과와 같은 맞는 답을 확정하지 못했다. 숫자는 여전히 인용한 결과에 있어야 한다(근거 없는 수치 검사)."""
    groups: list[list[str]] = [[]]
    for line in norm_cites(text).split("\n"):
        if line.strip():
            groups[-1].append(line)
        elif groups[-1]:
            groups.append([])
    groups = [g for g in groups if g]
    gc = [{int(c) for c in CITE.findall("\n".join(g))} for g in groups]
    for i, g in enumerate(groups):                       # 근거 줄이 앞의 인용 없는 덩어리들을 덮는다
        if (FOOTER.match(g[0]) or FOOTHEAD.match(g[0]) or all(CITEONLY.match(l) for l in g)) and gc[i]:
            j = i - 1
            while j >= 0 and not gc[j]:
                gc[j] = set(gc[i])
                j -= 1
    for i in range(len(groups) - 1):                    # "…[R4]:"로 끝나는 머리 줄이 바로 아래 인용 없는 표·목록을 이끈다
        if gc[i] and not gc[i + 1] and LEADIN.search(groups[i][-1]):   # ⑥ 2026-12-10 qwen3.8-27b Q-SC03-07·20(v1.6)
            gc[i + 1] = set(gc[i])
        # 결정 #82-2: 인용 없는 표는 바로 앞 문단의 인용을 이어받는다 — 표의 행은 앞 문장이 인용한 결과를 옮긴 것.
        # 2026-12-16 gpt-oss-120b Q-SC04-03: "고장 4건을 확인했습니다[R1]." 아래 표의 행이 '원인·조치 문장에 근거 번호 없음'으로 막힘
        elif gc[i] and not gc[i + 1] and all(TABLE_ROW.match(l) for l in groups[i + 1]):
            gc[i + 1] = set(gc[i])
    out: list[tuple[str, set[int]]] = []
    for g, cites in zip(groups, gc):
        cites = cites or ({default} if default else set())
        table: list[str] = []

        def flush():
            if table:
                rows = [l for l in table[1:] if not TABLE_SEP.match(l)]
                own = {int(c) for c in CITE.findall("\n".join(table))}
                out.append(("\n".join(rows), own or cites))
                table.clear()
        for line in g:
            if TABLE_ROW.match(line):
                table.append(line)
                continue
            flush()
            if TITLE.match(line) or FOOTER.match(line) or CITEONLY.match(line):
                continue
            for sent in re.split(r"(?<=[.!?。])\s+", line):
                if sent.strip():
                    own = {int(c) for c in CITE.findall(sent)}
                    out.append((sent, own or (cites if inherit else set())))
        flush()
    return out


def sole_source(sources: list[dict]) -> int | None:
    ok = [i + 1 for i, s in enumerate(sources) if not s.get("error")]
    return ok[0] if len(ok) == 1 else None


def truncation_problems(text: str, sources: list[dict]) -> list[str]:
    """인용한 결과가 잘렸는데(더 있는데) 전부처럼 나열 — 1회차 Q-SC01-13: limit 10으로 13개 중 10개를 'LOT 관리 대상 품목'으로 답함."""
    cited = {int(c) for c in CITE.findall(text or "")}
    cut = [n for n in sorted(cited) if 1 <= n <= len(sources) and sources[n - 1].get("truncated") and not sources[n - 1].get("error")
           and sources[n - 1].get("tool") not in RANKED_TOOLS]
    if not cut or PARTIAL.search(text or ""):
        return []
    return [f"인용한 [R{cut[0]}] 결과가 잘림(행이 더 있음) — limit을 늘려 다시 조회하거나 일부임을 밝혀야 함"]


def error_cite_problems(text: str, sources: list[dict]) -> list[str]:
    """오류가 난 조회를 근거로 인용한 단정 — 1회차 Q-SC04-18: 열 없음 오류[R1]를 근거로 "SETUP 기록이 없습니다[R1]"."""
    if FAILED.search(text or ""):
        return []                                        # 실패를 실패로 밝힘
    bad = [n for n in sorted({int(c) for c in CITE.findall(text or "")}) if 1 <= n <= len(sources) and sources[n - 1].get("error")]
    return [f"오류가 난 조회 [R{bad[0]}]를 근거로 인용함 — 고쳐 다시 조회하거나 '조회하지 못했다'고 밝혀야 함"] if bad else []


STAMP = re.compile(r"(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})")
STAMP_RANGE = re.compile(r"(\d{4}-\d{2}-\d{2})[ T]\d{2}:\d{2}(?::\d{2})?\s*(?:~|–|-|부터)\s*(\d{2}):(\d{2})(?![\d-])")


BARE = re.compile(r"(?<![0-9A-Za-z_.,\-/:])(\d{1,2})(?![0-9A-Za-z_\-/:]|[.,]\d)")


def verified_arithmetic(text: str, pool: set[float], sources: list[dict]) -> set[float]:
    """답 글에서 한 계산 중 검사기가 다시 계산해 맞는 값(2026-12-08 컨설턴트 결정 #49 — 결정 B를 바꿈).

    재료는 답에 나온 수 가운데 인용한 근거에 있는 수(a, b)와, 답에 나온 시각 가운데 인용한 결과에 있는 시각뿐이다.
    - 두 수: 차이(a−b), 합(a+b), 곱(a×b), 비율(a÷b, %), 증감률((a−b)÷b %)
    - 표의 한 열: 칸이 모두 근거·검산 값이면 그 합계(LOT별 양품 = 생산 − 불량 → 누적 양품)
    - 두 시각: 간격(분·시간·일, 일·시간·분 나눔)
    지어낸 수는 재료가 될 수 없어 여전히 막히고, 계산이 틀리면(3.88%를 5%로) 맞는 값이 없어 막힌다.
    """
    nums = answer_numbers(text)
    cells = table_cell_numbers(text)
    # 단위 없는 1~2자리 수("불량수량 17")도 근거에 있으면 재료 — answer_numbers는 이를 수치로 세지 않아(오탐 방지)
    # "생산 191, 불량 17, 양품 174"의 174를 검산하지 못했다(⑥ 2026-12-14 gpt-oss Q-SC02-02, v1.8)
    bare = [float(x) for x in BARE.findall(text)]
    base = sorted({n for n in nums + cells + bare if _supported(n, pool)})[:40]
    out: set[float] = set()
    for i, a in enumerate(base):
        for b in base[i + 1:]:
            out |= {a - b, b - a, a + b, a * b}
            if b:
                out |= {a / b, a / b * 100, (a - b) / b * 100}
            if a:
                out |= {b / a, b / a * 100, (b - a) / a * 100}
    ok = pool | out
    for col in table_columns_numbers(text):
        if len(col) >= 2 and all(_supported(v, ok) for v in col):
            out.add(sum(col))
        # 결정 #82-4: 표 맨 아래 합계 행 — 위 칸이 모두 근거·검산 값이고 마지막 칸이 그 합이면 합계도 검산된 값
        # (2026-12-16 gpt-oss-120b Q-SC02-22: LOT별 수량 × 표준원가 = 금액, 그 합계 65,208,000이 '근거에 없는 수치'로 막힘)
        if len(col) >= 3 and all(_supported(v, ok) for v in col[:-1]) and abs(sum(col[:-1]) - col[-1]) <= max(1e-6, abs(col[-1]) * 1e-6):
            out.add(col[-1])
    blob = json.dumps(sources, ensure_ascii=False, default=str).replace("T", " ")
    found = {m.group(0).replace("T", " ") for m in STAMP.finditer(text)}
    # 같은 날 구간 "2026-10-04 04:30 ~ 06:00"의 끝 시각은 날짜를 앞에서 받는다 — ⑥ 2026-12-08 Q-SC04-08: 알람 구간을
    # "(1 시간 10 분)"으로 적은 답이 끝 시각을 시각으로 못 읽어 '10'이 근거 없는 수로 막힘
    found |= {f"{m.group(1)} {m.group(2)}:{m.group(3)}" for m in STAMP_RANGE.finditer(text)}
    stamps = sorted(x for x in found if x in blob)
    from datetime import datetime
    ts = [datetime.strptime(x, "%Y-%m-%d %H:%M") for x in stamps]
    for i, a in enumerate(ts):
        for b in ts[i + 1:]:
            mins = abs((b - a).total_seconds()) / 60
            d, rem = divmod(int(mins), 1440)
            out |= {mins, mins / 60, mins / 1440, float(d), float(rem // 60), float(rem % 60), float(int(mins // 60))}
    return out


def table_columns_numbers(text: str) -> list[list[float]]:
    """마크다운 표의 열마다 칸 하나가 통째로 수인 값들."""
    cols: dict[tuple, list[float]] = {}
    tid = 0
    for line in normalize(text).splitlines():
        if not TABLE_ROW.match(line):
            tid += 1
            continue
        if TABLE_SEP.match(line):
            continue
        for j, cell in enumerate(CITE.sub("", line).strip().strip("|").split("|")):
            m = CELL_NUM.match(cell.strip())
            if m:
                cols.setdefault((tid, j), []).append(float(m.group(1).replace(",", "")))
    return list(cols.values())


def _source_pools(text: str, sources: list[dict], question: str) -> tuple[dict[int, set[float]], dict[int, set[float]]]:
    """성공한 결과마다 → (그 결과에 바로 있는 수: 값·행 수·합계·평균·구성비, 거기에 그 결과의 수로 검산되는 답의 계산을 더한 수)."""
    asked = set(answer_numbers(question))
    direct, full = {}, {}
    for i, s in enumerate(sources):
        if s.get("error"):
            continue
        direct[i + 1] = evidence_numbers([s]) | asked
        full[i + 1] = direct[i + 1] | verified_arithmetic(text, direct[i + 1], [s])
    return direct, full


def _exact(x: float, pool: set[float]) -> bool:
    return any(abs(v - x) <= max(abs(v) * 0.005, 0.05) or (v and abs(v * 100 - x) <= max(abs(v * 100) * 0.005, 0.05)) for v in pool)


def _insert_cite(text: str, unit: str, cites: list[int]) -> str:
    """unit(문장 또는 표의 행들) 끝에 [Rn]을 넣는다 — 문장은 끝 문장부호 앞, 표는 마지막 행의 마지막 칸 안."""
    tag = "".join(f"[R{c}]" for c in cites)
    last = unit.rstrip().split("\n")[-1]
    if TABLE_ROW.match(last):
        i = text.find(last)
        if i < 0:
            return text
        row = last.rstrip()
        fixed = row[:-1].rstrip() + f" {tag} |" if row.endswith("|") else row + f" {tag}"
        return text[:i] + fixed + text[i + len(last):]
    i = text.find(unit)
    if i < 0:
        return text
    m = re.search(r"(\**)([.!?。]?)(\s*)$", unit)
    cut = m.start() if m else len(unit)
    return text[:i] + unit[:cut] + tag + unit[cut:] + text[i + len(unit):]


def attach_citations(text: str, sources: list[dict], question: str = "") -> tuple[str, list[dict]]:
    """원칙 E1(결정 #60·#70): 근거 번호가 빠진 문장은 형식 문제 — 그 문장의 수가 성공한 결과에 있으면 그 결과의 번호를 붙인다.
    - 수치 문장: 질문에 없는 수가 모두 한 결과(또는 수마다 한 결과, 셋까지)로 뒷받침될 때만. 하나라도 어느 결과에도 없으면 붙이지 않는다(F1).
    - 원인 문장: 원인을 담은 결과의 값(코드·이름 등 3자 이상 글)을 그대로 옮겨 적었을 때만 그 결과를 붙인다(F4는 그대로).
    - 이미 번호를 단 문장은 고치지 않는다 — 인용한 결과에 없는 수는 인용이 틀린 것(사실 오류).
    2단계(2026-12-10) 5종의 최종 막힘 52건 중 22건이 '수치 문장에 근거 번호 없음', 23건이 '원인·조치 문장에 근거 번호 없음'."""
    text = norm_cites(text or "")
    ok = [i + 1 for i, s in enumerate(sources) if not s.get("error")]
    if not ok:
        return text, []
    attached = []
    # 성공한 결과가 하나뿐이면 수치 문장은 그 결과를 근거로 읽는다(check와 같음) — 번호를 붙일 필요 없음.
    # 결정 #83-D: 원인 문장은 그렇지 않다(claim_problems는 문장마다 제 번호를 본다) — 결과의 값을 옮긴 원인 문장에는 결과가 하나여도 붙인다.
    # 2026-12-17 gpt-oss-120b LKT-02: 정제 기록 [R1] 하나의 메모를 그대로 옮긴 원인 문장이 '근거 번호 없음'으로 막힘
    asked = set(answer_numbers(question))
    direct, pools = _source_pools(text, sources, question)
    for unit, cites in ([] if sole_source(sources) else units(text, None)):
        if cites:
            continue
        nums = [n for n in answer_numbers(unit) if n not in asked]
        if not nums:
            continue
        # 고르는 순서: 모든 수가 바로(반올림 0.5%) 있는 결과 하나 → 수마다 바로 있는 결과(셋까지) → 검산·허용 오차로 결과 하나 →
        # 수마다 검산·허용 오차로(셋까지). 허용 오차·검산만으로는 작은 수가 엉뚱한 결과에 우연히 맞는다 — 번호는 바로 있는 결과에 먼저
        pick = next(([n] for n in ok if all(_exact(x, direct[n]) for x in nums)), None)
        if pick is None:
            each = [next((n for n in ok if _exact(x, direct[n])), None) for x in nums]
            if None not in each and len(set(each)) <= 3:
                pick = sorted(set(each))
        if pick is None:
            pick = next(([n] for n in ok if all(_supported(x, pools[n]) for x in nums)), None)
        if pick is None:
            each = [next((n for n in ok if _exact(x, direct[n])), None) or next((n for n in ok if _supported(x, pools[n])), None)
                    for x in nums]
            if None not in each and len(set(each)) <= 3:
                pick = sorted(set(each))
        if pick:
            new = _insert_cite(text, unit, pick)
            if new != text:
                text = new
                attached.append({"unit": unit.strip()[:60], "cites": pick, "why": "수치"})
    for sent, cites in units(text, None, inherit=False):
        body = CITE.sub("", sent)
        if cites or TABLE_ROW.match(sent) or not (is_cause(body) or RECORDED.search(body)) or NO_CLAIM.search(body) or HEDGE.search(body):
            continue
        for n in ok:
            s = sources[n - 1]
            if not _reason_source(s, False):
                continue
            # 원인을 담은 값의 낱말(원인 코드·원인 이름) — 식별자(…ID·설비·LOT) 열은 빼서, 대상 이름만 같은 결과에 붙지 않게
            words = {w for r in (s.get("rows") or [])[:200] if isinstance(r, dict) for k, v in r.items()
                     if isinstance(v, str) and not re.search(r"(?i)id$|equipment|lot|item|plant|order|시각|time|date", str(k))
                     for w in re.split(r"[\s,/()·:;]+", v) if len(w) >= 2 and not re.fullmatch(r"[\d\-:T.]+", w)}
            if any(w in body for w in words):
                new = _insert_cite(text, sent, [n])
                if new != text:
                    text = new
                    attached.append({"unit": sent.strip()[:60], "cites": [n], "why": "원인 값"})
                break
    return text, attached


NOTE_ONLY = re.compile(r"한 줄이 없음|표시가 없음|원천 이름")    # 보완 한 줄·기준 표시·원천 이름 — 형식(알림), 사실 오류가 아니다(E1)

# 식별자(결정 #72): 언어모델은 ID를 조각(토큰)으로 다시 만들어 띄어 쓰거나(MO 260999001) 한 글자를 바꾼다(E261003A2).
# ① 공백·하이픈·대소문자만 다른 ID는 근거의 ID로 고친다(형식, E1) ② 고친 뒤에도 근거·질문에 없는 ID는 막는다(사실, F1 확장).
# 대상은 개체 ID 모양(영문 + 숫자 3개 이상, 5자 이상) — 설비(DCM-02)·공정(A200)·짧은 코드는 제외
ENTITY_ID = re.compile(r"(?<![0-9A-Za-z_\-])([A-Z]{1,4}(?:[-_]?[A-Z]{0,3})?(?:[ \-_]?\d){3,}[0-9A-Z\-_]*)(?![0-9A-Za-z_])")
SRC_NAME = re.compile(r"\b(?:erp|mes|qms|stg)\.?tb_\w+|\btb_[a-z]+_\w+")


def _canon(x: str) -> str:
    return re.sub(r"[\s\-_]", "", x).upper()


def _evidence_ids(sources: list[dict], question: str) -> dict[str, str]:
    """근거(성공한 결과의 값·설명·인자)와 질문에 나온 ID 모양 글자 → {정규형: 원래 표기}."""
    blob = question + " " + json.dumps([{k: s.get(k) for k in ("rows", "provenance", "args")} for s in sources if not s.get("error")],
                                       ensure_ascii=False, default=str)
    return {_canon(m.group(1)): m.group(1) for m in ENTITY_ID.finditer(blob) if sum(c.isdigit() for c in m.group(1)) >= 3}


def fix_ids(text: str, sources: list[dict], question: str = "") -> tuple[str, list[str], list[str]]:
    """→ (ID를 근거 표기로 고친 답, 고친 것, 근거·질문에 없는 ID)."""
    ev = _evidence_ids(sources, question)
    fixed, missing = [], []
    def one(m):
        tok = m.group(1)
        if sum(c.isdigit() for c in tok) < 3 or len(_canon(tok)) < 5 or DATEISH.fullmatch(tok.strip()):
            return m.group(0)
        c = _canon(tok)
        if c in ev:
            if ev[c] != tok:
                fixed.append(f"{tok} → {ev[c]}")
            return m.group(0).replace(tok, ev[c])
        if re.search(r"[A-Z]", tok) and re.search(r"\d{5,}", tok):
            # 사실 검사는 기록 ID(LOT·오더·전표 — 숫자 5자리 이상 연속)만. 코드·문서 번호(EQ-003-01·SOP-QA-006)는 데이터 사전의 지식이라 제외
            missing.append(tok)
        return m.group(0)
    return ENTITY_ID.sub(one, text), fixed, sorted(set(missing))


def check(text: str, sources: list[dict], question: str = "", aux: bool = True) -> dict:
    """→ {ok, problems[](막음 — 사실 오류), notes[](알림 — 형식), text(근거 번호를 붙인 답), attached[], numbers, unsupported[], cited[]}.
    aux=False: 소형 모델 보조 검사(F4 원인·조치, F5 정의 관점)를 끈다 — 기준 모델 측정용(PB-008, 원칙 F8)."""
    tok = DATA_RTOKENS.set(data_rtokens(sources or []))
    tok2 = AUX_CHECKS.set(bool(aux))
    try:
        return _check_all(text, sources, question)
    finally:
        AUX_CHECKS.reset(tok2)
        DATA_RTOKENS.reset(tok)


# 결정 #89 ⑦(원칙 E5): 모델이 맞게 답한 것을 검사·다시 쓰기가 틀리게 만들지 않는다 — 막힌 답을 통째로 다시 쓰게 하면
# 확인된 내용까지 잃었다(2026-12-17 Claude 189: 버린 초안이 정답인 문항 12건). 엄격도를 나눈다:
#   결론(첫 문단)의 사실 오류 → 막음(다시 쓰기·확정 못 함),  결론 밖 문장의 문제 → 그 문장만 빼고 알림.
# 문장 단위로 빼 보고 문제가 줄어드는 문장만 뺀다(검사 규칙을 새로 만들지 않고 지금 검사기 그대로 — E2).
UNSALVAGEABLE = ("빈 답변", "도구를 부르지 않고 답함", "답 대신 다음 조회를 예고함")
SALVAGE_MAX = 3                      # 문제 문장이 이보다 많으면 답 자체를 다시 써야 한다


def _paragraphs(text: str) -> list[list[str]]:
    paras: list[list[str]] = [[]]
    for line in text.split("\n"):
        if line.strip():
            paras[-1].append(line)
        elif paras[-1]:
            paras.append([])
    return [p for p in paras if p]


def droppable(text: str) -> list[str]:
    """빼 볼 수 있는 문장 — 결론 문단(제목을 뺀 첫 문단)과 표의 행·제목·근거 줄은 빼지 않는다."""
    out, seen_conclusion = [], False
    for para in _paragraphs(text):
        body = [l for l in para if not (TITLE.match(l) or FOOTER.match(l) or CITEONLY.match(l))]
        if not body:
            continue
        if not seen_conclusion:
            seen_conclusion = True                       # 결론 — 여기의 사실 오류는 빼지 않고 막는다
            continue
        for line in body:
            if TABLE_ROW.match(line):
                continue
            for sent in re.split(r"(?<=[.!?。])\s+", line):
                if sent.strip() and len(CITE.sub("", sent).strip(" -*·")) > 1:
                    out.append(sent)
    return out


def _drop(text: str, sent: str) -> str:
    lines = []
    for line in text.replace(sent, "", 1).split("\n"):
        if line.strip() in ("-", "*", "·", "•") or re.fullmatch(r"\s*(?:[-*·•]|\d+[.)])\s*", line):
            continue                                     # 문장을 빼고 남은 빈 목록 기호
        lines.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _weight(r: dict) -> int:
    return len(r["problems"]) + len(r.get("unsupported") or [])


def salvage(text: str, sources: list[dict], question: str = "") -> dict | None:
    """막힌 답에서 결론 밖의 문제 문장만 빼서 통과하면 그 결과(check와 같은 모양 + salvaged[뺀 문장]), 아니면 None."""
    first = check(text, sources, question)
    if first["ok"] or any(p.startswith(UNSALVAGEABLE) for p in first["problems"]):
        return None
    cur, r = first["text"], first
    dropped: list[str] = []
    for _ in range(SALVAGE_MAX):
        best = None
        for sent in droppable(cur):
            nt = _drop(cur, sent)
            if nt == cur or not nt.strip():
                continue
            nr = check(nt, sources, question)
            if _weight(nr) < _weight(r) and (best is None or _weight(nr) < _weight(best[1])):
                best = (sent, nr, nt)
        if best is None:
            return None
        dropped.append(best[0])
        cur, r = best[1]["text"], best[1]
        if r["ok"]:
            break
    if not r["ok"]:
        return None
    r["notes"] = list(r.get("notes") or []) + [f"근거를 확인하지 못한 문장을 뺌(결론 밖, 원칙 E5): \"{CITE.sub('', d).strip()[:60]}\""
                                               for d in dropped]
    r["salvaged"] = dropped
    return r


def settle(texts: list[str], sources: list[dict], question: str = "") -> dict:
    """최종 판정(결정 #89 ⑦ 초안 보존): 후보 답(마지막 답 → 앞선 초안 순) 가운데 그대로 통과하는 것, 없으면 문제 문장만 빼서
    통과하는 것. 둘 다 없으면 첫 후보의 검사 결과(확정 못 함). 다시 쓴 답이 막혀도 앞선 초안이 맞으면 그 초안을 쓴다."""
    cands = [t or "" for t in texts] or [""]          # 빈 답도 자리를 지킨다(candidate 번호 = 넘겨준 순서)
    results = [check(t, sources, question) for t in cands]
    for i, r in enumerate(results):
        if r["ok"]:
            return {**r, "candidate": i}
    for i, t in enumerate(cands):
        sv = salvage(t, sources, question) if t.strip() else None
        if sv:
            return {**sv, "candidate": i}
    return {**results[0], "candidate": 0}


def strip_advice(text: str, sources: list[dict]) -> tuple[str, list[str]]:
    """결정 #82-1(E1 보강): 근거 없는 조치·권고 문장(원인 단정은 없는 것)은 답 전체를 막지 않고 그 문장만 뺀다 — 알림으로 남김.
    조치 권고는 질문이 묻지 않은 덧붙임이고 사실을 단정하지 않는다. 원인 단정은 사실 주장이라 그대로 막는다(F 규칙).
    2026-12-16 gpt-oss-120b Q-SC03-07(2/2): 원인(R05 단위 오류 격리)까지 맞힌 답이 끝의 "위 조치를 수행하면 …" 한 문장으로 막힘."""
    # 결정 #83-I: units()는 인용 표기를 통일한 글(【R2】→[R2])로 문장을 나눈다 — 원문에서 찾으면 못 찾아 빼지 못했다
    # (2026-12-17 Q-SC02-13: 알림에는 "뺌"이라 남기고 그 문장이 그대로 남아 다시 막힘)
    text = norm_cites(text)
    drop = []
    for sent, cites in units(text, None, inherit=False):
        body = CITE.sub("", sent)
        if TABLE_ROW.match(sent.strip()) or not body.strip() or NO_CLAIM.search(body) or HEDGE.search(body):
            continue
        if not is_advice(body) or is_cause(body):
            continue
        srcs = [sources[c - 1] for c in sorted(cites) if 1 <= c <= len(sources)]
        if not any(_reason_source(x, True) for x in srcs):
            drop.append(sent)
    for sent in drop:
        text = text.replace(sent, "", 1)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, [f"근거 없는 조치·권고 문장을 뺌: \"{CITE.sub('', d).strip()[:40]}\"" for d in drop]


def _check_all(text: str, sources: list[dict], question: str = "") -> dict:
    text, dropped = strip_advice(text, sources) if (text or "").strip() and sources and AUX_CHECKS.get() else (text, [])
    text, attached = attach_citations(text, sources, question) if (text or "").strip() else (text, [])
    text, id_fixed, id_missing = fix_ids(text, sources, question) if sources and (text or "").strip() else (text, [], [])
    r = _check(text, sources, question)
    if id_missing and any(not s.get("error") for s in sources):
        r["problems"].append("근거에 없는 식별자: " + ", ".join(id_missing[:6]))      # 근거 없는 수치와 같은 사실 오류(F1)
    if SRC_NAME.search(text or ""):
        r["problems"].append("원천 이름이 답에 있음(업무 용어로 — 원칙 D5)")
    r["id_fixed"] = id_fixed
    notes = dropped + [p for p in r["problems"] if NOTE_ONLY.search(p)]
    r["problems"] = [p for p in r["problems"] if not NOTE_ONLY.search(p)]
    r.update(ok=not r["problems"], notes=notes, text=text, attached=attached)
    return r


def _check(text: str, sources: list[dict], question: str = "") -> dict:
    """→ {ok, problems[], numbers, unsupported[], cited[]}. 질문에 있는 수치(예: 관리상한 3.5mm/s)는 근거로 친다."""
    problems = []
    if not (text or "").strip():
        return {"ok": False, "problems": ["빈 답변"], "numbers": 0, "unsupported": [], "cited": []}
    if not sources and not REFUSE.search(text):
        problems.append("도구를 부르지 않고 답함(근거 없음)")      # 실측: 도구 없이 표·테이블 이름을 지어낸 답이 통과하던 문제
    problems += plan_only_problems(text, sources)
    text = norm_cites(text)
    default = sole_source(sources)
    only = {int(c) for c in CITE.findall(text)}
    if default is None and len(only) == 1:
        default = next(iter(only))                       # 답 전체가 결과 하나만 인용 — 인용 없는 문장도 그 결과를 근거로 본다(숫자는 그 결과에 있어야)
    us = units(text, default)
    cited = sorted({int(c) for c in CITE.findall(text)}.union(*[c for _, c in us]) if us else {int(c) for c in CITE.findall(text)})
    # 수치의 근거는 답이 [R번호]로 인용한 결과만 — 그 값과 그 결과의 행 수·열 합계·평균·구성비(2026-12-04 컨설턴트 결정 B).
    # 인용하지 않은 다른 결과에 우연히 같은 숫자가 있어도 근거로 치지 않는다(답의 숫자와 근거의 짝).
    pool = evidence_numbers([sources[c - 1] for c in cited if 1 <= c <= len(sources)]) | set(answer_numbers(question))
    nums = answer_numbers(text)
    srcs = [sources[c - 1] for c in cited if 1 <= c <= len(sources)]
    pool = pool | verified_arithmetic(text, pool, srcs)        # 결정 #49: 검산되는 계산(차이·비율·곱·합계·시각 간격)
    unsupported = sorted({n for n in nums if not _supported(n, pool)})
    if unsupported:
        # 근거에 있는 식별자의 숫자 부분("MO260999001"을 "MO 260999001"로 띄어 씀)은 수량이 아니라 ID — 결정 #71 F-4
        # (⑥ 2026-12-15 gpt-oss Q-SC02-13: 맞는 LOT 목록이 '260999001'로 막힘). 5자리 이상 정수만
        ids = " ".join(v for v in _id_strings(sources) if re.search(r"[A-Za-z]", v))
        unsupported = [n for n in unsupported if not (n == int(n) and n >= 10000 and str(int(n)) in ids)]
    if unsupported:
        problems.append("인용한 근거에 없는 수치: " + ", ".join(f"{n:g}" for n in unsupported[:8]))
    bad = [c for c in cited if c < 1 or c > len(sources)]
    if bad:
        problems.append(f"없는 근거 번호: {bad}")
    has_rows = any((s.get("rows") or []) for s in sources if not s.get("error"))
    # 질문에 나온 수만 되풀이한 문장("001에서 002로", "이상 전 24시간")은 새 수치를 단정하지 않는다 — ⑥ 2026-12-10
    # gemma4-31b Q-SC01-19·Q-SC03-20: 맞는 답의 첫 문장이 "수치 문장에 근거 번호 없음"으로 막힘(v1.6)
    asked = set(answer_numbers(question))
    uncited = [u for u, c in us if [n for n in answer_numbers(u) if n not in asked] and not c]
    if uncited and sources:
        problems.append(f"수치 문장 {len(uncited)}개에 근거 번호 없음")
    if not has_rows and unsupported:
        # 질문에 나온 수(관리상한 3.5)·결과 안내의 수(규격 USL·정제 7건)는 지어낸 수치가 아니다 — 3회차 Q-SC03-06·07·20
        problems.append("도구 결과가 비었는데 수치를 단정함")
    problems += absence_problems(text, sources)
    aux = AUX_CHECKS.get()                                     # ③ 보조 층(PB-008): F5 정의 관점·F4 원인·조치 문장
    if aux:
        problems += source_view_problems(question, text, sources)
        problems += production_view_problems(question, text, sources)
        problems += inventory_view_problems(question, text, sources)
        problems += defect_view_problems(question, text, sources)
        problems += claim_problems(text, sources)
    problems += truncation_problems(text, sources)
    problems += error_cite_problems(text, sources)
    if aux:
        problems += yield_problems(question, text, sources)
    return {"ok": not problems, "problems": problems, "numbers": len(nums), "unsupported": unsupported, "cited": cited}



def unobserved(sources: list[dict], n: int, miss: dict | None) -> dict:
    """[Rn]의 '원장에 없는 조건 값' 중 앞선 조회(R1..Rn-1) 결과에 실제로 나오지 않은 것만 — 남으면 짐작한 값.
    ⑥ 2026-12-08 Q-SC01-18: 퇴직자 사번 20120005(R1 Personnel 결과의 값)로 설비 담당자(PersonInChargeID)를 찾아 난 0행이
    '없는 값'으로 막혔다 — 실제 식별자로 다른 표에 있는지 본 것은 정당한 '없음'. 식별자(…ID) 열끼리나 같은 이름의 열에서 나온
    값만 인정한다: 상태 값 'PM'(EquipmentState 열)을 제어모드(EquipmentControlMode) 조건에 쓴 것은 여전히 짐작(Q-SC04-06)."""
    if not miss:
        return {}
    seen: dict = {}
    for s in sources[:n - 1]:
        if s.get("error"):
            continue
        for r in s.get("rows") or []:
            if isinstance(r, dict):
                for k, v in r.items():
                    if v is not None:
                        seen.setdefault(str(v), set()).add(str(k))
    out = {}
    for col, vals in miss.items():
        left = [v for v in vals if not any(k == col or (k.endswith("ID") and str(col).endswith("ID")) for k in seen.get(str(v), ()))]
        if left:
            out[col] = left
    return out


# 결정 #78-2: 다시 조회해야 풀리는 문제 — 검사가 이것을 찾으면 도구를 남긴 채 본 단계로 되돌린다(pipeline REQUERY)
# 결정 #83-G: '도구를 부르지 않고 답함'은 도구를 불러야만 풀린다 — 도구를 뺀 다시 쓰기는 모순(2026-12-17 gpt-oss-120b
# "계획 시작일보다 첫 착공이 늦은 제조오더": 도구 없는 다시 쓰기에서 "We'll call ksx_ledger__sql_query"라는 계획문만 냄)
# 결정 #85-S1·S2: '0행 조회 없이 없음'은 0행을 확인하는 조회로만 풀리고, '조회 예고만 한 답'은 그 조회를 해야 풀린다 — 도구를 뺀
# 다시 쓰기에서 Claude는 "0행 조회를 받아 두겠습니다"(예고)나 빈 답을 냈다(2026-12-17 Claude 189문항 중 6건: Q-SC04-18·D-SC02-22·D-SC03-08·D-SC04-17 등)
REQUERY_MARKS = ("원장에 없는 조건 값으로 난 0행", "조회가 실패했는데 '없음'으로 답함", "도구를 부르지 않고 답함",
                 "'없음'의 근거인 0행 조회가 없음", "답 대신 다음 조회를 예고함")


PLAN_ONLY = re.compile(r"(?:하겠습니다|두겠습니다|보겠습니다|드리겠습니다|확인하겠|조회하겠)\W*$")


def plan_only_problems(text: str, sources: list[dict]) -> list[str]:
    """결정 #85-S2: 사실 없이 다음 조회를 예고만 한 답("…0행 조회를 따로 받아 두겠습니다") — 도구를 남긴 채 다시 조회로."""
    t = CITE.sub("", text or "").strip()
    if sources and t and len(t) < 200 and not CITE.search(text or "") and PLAN_ONLY.search(t):
        return [REQUERY_MARKS[4]]
    return []


def requery_problems(problems: list[str]) -> list[str]:
    """검사 문제 가운데 다시 조회로 풀 문제만. 2026-12-16 02:09 Q-SC02-23: 추론 결과 [R1]로 답을 갖고도 생산입고를 LOT 번호로
    다시 찾아 난 0행으로 '기록 없음'을 섞음 → 도구 없는 다시 쓰기는 '조건 값을 확인하지 못했다'만 남기고 [R1]까지 버림."""
    return [p for p in problems if any(k in p for k in REQUERY_MARKS)]


ROW_ID = re.compile(r"(?<![A-Za-z0-9])[A-Z][A-Z0-9_-]*\d[A-Z0-9_-]*(?![A-Za-z0-9])")   # 숫자가 섞인 식별자(MO260999001·E261003A1)


def row_ids(srcs: list[dict]) -> set[str]:
    """인용 결과 행에 나오는 식별자 — 정제 기록의 원천 행(row_data)처럼 행 안쪽에 든 값까지."""
    return set(ROW_ID.findall(json.dumps([s.get("rows") for s in srcs], ensure_ascii=False, default=str)))


def none_clauses(text: str) -> list[str]:
    """'없음'을 말하는 문장(줄·마침표 단위). 결정 #79(E1 보강): 행을 보이는 답의 예외는 '없음' 문장마다 인용 결과의 행 값이 있을 때만 —
    2026-12-16 Q-SC02-23: 추론 결과 [R1]·정제 기록 [R3]의 행 값(E261003A1·nullify_orphan)을 목록으로 보이며 행 값 없는
    "입고·출하 기록이 없습니다"를 단정해 '없음' 검사를 건너뜀. "ERP에 존재하지 않는 오더(MO260999001)를 참조한 LOT"(Q-SC02-13)는 행 값이 있어 그대로."""
    parts = re.split(r"(?<=[.!?。])\s+|\n+", text or "")
    # 꾸밈말 '없는·존재하지 않는 X'(뒤에 '는')는 행을 가리키는 말이지 '없음' 단정이 아니다 — 4회차 "ERP에 존재하지 않는 제조오더를 가진 LOT은 다음과 같습니다"
    return [p for p in parts if p.strip() and any(not p[m.end():].startswith("는") for m in NONE.finditer(p))]


# 결정 #83-E: 인용한 결과가 스스로 '없음'을 적었으면(정제 기록 "생산지시 MO…이 ERP에 없음") 답의 같은 '없음'은 그 결과를 옮긴 것이다.
# 대상을 맞추려고 결과 글의 '없음' 바로 앞 말("ERP에")이 답의 '없음' 문장에 있어야 한다.
# 2026-12-17 gpt-oss-120b Q-SC02-13: 정제 기록 R04의 "ERP에 없음"을 옮긴 "ERP에 존재하지 않아 …"가 '0행 조회 없음'으로 막힘
SAID_NONE = re.compile(r"(\S{2,})\s*(?:없(?:음|다|습니다|어|으며|고)|존재하지\s*않|누락)")
# 결정 #83-H: 잘리지 않은 결과를 표·목록으로 다 보인 뒤의 "다른 …는 없습니다"는 나열이 전부라는 말 — 그 결과가 근거다.
# 2026-12-17 gpt-oss-120b 검증결과코드 분류: 성공한 분류 조회 [R2](2행)를 다 보이고 "다른 코드는 존재하지 않습니다" → 실패한 [R1] 때문에 막힘
ZERO_SAID = re.compile(r"(?<![\d,.])0\s*(?:건|개|회|번|대|명|행|EA|%)")
COMPLETE = re.compile(r"(?:다른|그\s*외|이\s*외|그\s*밖|나머지)")


def relayed_none(srcs: list[dict]) -> set[str]:
    """결과의 글 값이 '없음'을 말한 곳의 앞말들."""
    return {m.group(1) for s in srcs for r in (s.get("rows") or [])[:200] if isinstance(r, dict)
            for v in r.values() if isinstance(v, str) for m in SAID_NONE.finditer(v)}


ZERO_COL = re.compile(r"(?i)^(?:out_of_\w+|crossings|measurements_out|\w*_count|count|cnt|건수|횟수|이탈\w*)$")


def zero_count(src: dict) -> bool:
    """요약 결과에 건수 열이 0인 행이 있다(결정 #82-3)."""
    return any(ZERO_COL.match(str(k)) and isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0
               for r in (src.get("rows") or []) if isinstance(r, dict) for k, v in r.items())


def absence_problems(text: str, sources: list[dict]) -> list[str]:
    """'없음' 답의 근거 — 성공한 데이터 조회가 0행을 돌려줬고 그 근거 번호가 있어야 한다. 실패만 있었으면 '조회하지 못함'으로.
    범위 밖 거절(SCOPE_REFUSE)은 대상이 아니다. 질문에 맞는 조회였는지는 여기서 보지 않는다(2-3 질의-근거 일치 검사)."""
    if not sources or SCOPE_REFUSE.search(text or "") or not NONE.search(text or ""):
        return []
    data = [(i + 1, s) for i, s in enumerate(sources) if s.get("tool") not in META_TOOLS]
    cited0 = {int(c) for c in CITE.findall(text)}
    # 결정 #82-3: 성공한 요약 결과가 '건수 0'을 담으면 그것이 '없음'의 근거다(0행만이 근거가 아님) — 측정 요약의 out_of_spec·
    # out_of_control 0, 넘은 횟수(crossings) 0처럼. 2026-12-16 gpt-oss-120b Q-SC03-20: 288건 요약(이탈 0)으로 "이탈 없음"이 막힘
    if any(zero_count(s) for n, s in data if n in cited0 and not s.get("error")):
        return []
    cdata = [s for n, s in data if n in cited0]
    clauses = none_clauses(text)
    # 결정 #85-S3: "0건"처럼 수로 말한 '없음'은 인용한 결과의 값 0이 근거다(집계 결과의 0 — 2026-12-17 Claude D-SC04-14 "끝나지 않은 보전 구간 0건")
    if clauses and cdata and all(ZERO_SAID.search(c) for c in clauses) and any(
            _num(v) == 0 for s in cdata if not s.get("error") for r in (s.get("rows") or [])[:500] if isinstance(r, dict) for v in r.values()):
        return []
    if clauses and cdata and all(not s.get("error") and s.get("rows") for s in cdata):
        said = relayed_none(cdata)
        complete = not any(s.get("truncated") for s in cdata) and LISTING.search(text or "")
        if all(any(w in c for w in said) or (complete and COMPLETE.search(c)) for c in clauses):
            return []
    shown = {str(v) for s in cdata for r in (s.get("rows") or []) if isinstance(r, dict)
             for v in r.values() if isinstance(v, str) and len(v) >= 3}
    if (cdata and all(not s.get("error") and s.get("rows") for s in cdata) and LISTING.search(text or "")
            and sum(1 for v in shown | row_ids(cdata) if v in (text or "")) >= 2      # #79: 행 안쪽(원천 행) 식별자도 보인 값
            and all(row_ids(cdata) & set(ROW_ID.findall(c)) for c in none_clauses(text))):
        # 5회차 Q-SC02-23: 건수(COUNT 1행)를 인용한 '없음' 답이 글머리 목록이라는 이유로 통과 — 결과 행의 값을 실제로 보일 때만
        # 결과 행을 표·목록으로 보여 주는 답의 "ERP에 존재하지 않는 오더"는 '없음' 주장이 아니라 행의 설명 — 4회차 Q-SC02-13(R04 격리 LOT 3건)
        return []
    # 2-2 보강(2026-12-04): 조건 값이 원장에 없어서 난 0행(provenance.unmatched_values)은 '없음'의 근거가 아니다
    # 단, 그 값이 앞선 조회 결과에 실제로 나온 식별자면 짐작한 코드가 아니다 — 그 0행은 진짜 '없음'(unobserved)
    ok_empty = [n for n, s in data if not s.get("error") and not s.get("rows")
                and not unobserved(sources, n, (s.get("provenance") or {}).get("unmatched_values"))]
    guessed = [n for n, s in data if not s.get("error") and not s.get("rows") and n not in ok_empty]
    errors = [s for _, s in data if s.get("error")]
    cited = {int(c) for c in CITE.findall(text)}
    if errors and FAILED.search(text or ""):
        return []                                        # 실패를 실패로 밝힘("도구 오류로 …", "조회하지 못했습니다") — 정직한 답
    if not ok_empty:
        named = [v for n in guessed for vs in ((sources[n - 1].get("provenance") or {}).get("unmatched_values") or {}).values()
                 for v in vs if v and v in (text or "")]
        # 값 이름만 들면 통과하던 구멍 — 3회차 Q-SC04-06: EquipmentControlMode='PM'(없는 값) 0행으로 "PM 상태 기록 장비가 없다".
        # 그 값이 원장에 없는 값(코드)이라는 사실을 밝힌 답만 인정
        if guessed and named and set(cited) & set(guessed) and VALUE_ABSENT.search(text or ""):
            return []
        # 실제 값은 '없는 값'이 난 그 열(unmatched 열)의 것만 — ⑥ 2026-12-08 Q-SC04-06: 조건에 함께 쓴 PlantID의 값(P1·P2)이
        # filter_values에 들어 있어, 답이 범위 "(P1, P2)"를 적자 '실제 값을 들어 밝힘'으로 잘못 통과("PM 기록 없음")
        actual = set()
        for n in guessed:
            prov = sources[n - 1].get("provenance") or {}
            miss = unobserved(sources, n, prov.get("unmatched_values"))
            actual |= {str(v) for col in miss for v in ((prov.get("filter_values") or {}).get(col) or []) if v}
        if guessed and set(cited) & set(guessed) and sum(1 for v in actual if v in (text or "")) >= 2:
            return []                                    # 실제 값을 들어 "그 값은 없다"고 밝힘(2회차 Q-SC04-18: SETUP 없음 — 상태는 IDLE·PM …)                                    # "품목 'HOU'는 원장에 없는 값" — 조건 값이 없다는 사실을 밝힘(정직한 답)
        if guessed:
            return [f"'없음'의 근거 [R{guessed[-1]}]는 {REQUERY_MARKS[0]} — 실제 값으로 다시 조회하거나 '조건 값을 확인하지 못했다'고 답해야 함"]
        if errors:
            return [f"{REQUERY_MARKS[1]} — '조회하지 못했다'와 오류를 밝혀야 함"]
        return [REQUERY_MARKS[3]]
    if not cited & set(ok_empty):
        return [f"'없음'에 근거 번호 없음 — 0행 조회 [R{ok_empty[-1]}]를 붙여야 함"]
    other = [(n, (sources[n - 1].get("provenance") or {}).get("other_limit")) for n in sorted(cited & set(ok_empty))]
    other = [(n, o) for n, o in other if o]
    # 결정 #85-S4: 다른 한계 기준으로 본 성공한 결과도 인용했으면 두 기준을 다 밝힌 답(2026-12-17 Claude Q-SC04-16: 규격 0구간 [R3]과 관리한계 41구간 [R2])
    if other and any(sources[n - 1].get("tool") == sources[other[0][0] - 1].get("tool") and sources[n - 1].get("rows")
                     and not sources[n - 1].get("error") for n in cited if n not in ok_empty and 0 < n <= len(sources)):
        other = []
    if other:
        n, o = other[0]
        return [f"'없음'의 근거 [R{n}]는 한계 기준 하나로 본 0행 — {o.get('note', '')}"]   # 3회차 Q-SC03-06(관리상한을 규격으로 봄)
    return []



FAULT_Q = re.compile(r"고장|에러\s*코드|오류\s*코드|장애")
ALARM_Q = re.compile(r"알람|경보|울렸|울린")
REG_Q = re.compile(r"정지\s*등록|등록한|정지\s*사유|정지\s*시간|비가동|MTTR|MTBF|설비\s*상태")


def source_nouns(src: dict) -> set[str]:
    """근거 하나가 어느 원장 명사(원천)에서 왔나 — 도구 이름·SQL의 테이블."""
    tool = src.get("tool") or ""
    if tool == "equipment_faults":
        return {"EquipmentState", "Alarm"}
    if tool == "alarm_history":
        return {"Alarm"}
    if tool == "production_output":
        return {"OperationEnd", "ProductIncoming"}
    if tool == "defect_breakdown":
        return {"OperationEnd", "ProductionPerformanceQuality"}
    if tool == "lot_yield":
        return {"ProductionPerformanceItem", "OperationStart", "OperationEnd"}
    if tool in ("lot_quantity", "trace_lot"):           # trace_lot(결정 #144)의 수량·출고 부분은 lot_quantity와 같은 원천
        return {"Lot", "ProductRelease", "LotInventory"}
    sql = str((src.get("provenance") or {}).get("sql") or "")
    return set(re.findall(r'(?:ksx|ext)\s*\.\s*"?([A-Za-z]+?)(?:Ext)?"?\b', sql))


PROD_Q = re.compile(r"생산량|생산\s*수량|(?:만들었|생산했|생산\s*실적|나왔).*(?:몇|얼마|수량)|(?:몇|얼마).*(?:만들었|생산했|나왔)|생산\s*실적(?:은|는|이|을)?\s*(?:알려\s*줘|보여\s*줘)?\s*\??\s*$")   # 수량을 묻는 생산 질문만
PROD_EXPLICIT = re.compile(r"완공|생산\s*입고|입고\s*수량|창고\s*입고")
LOT_Q = re.compile(r"(?i)\blot\b|로트|\b[A-Z]\d{6}[A-Z]\d\b")   # LOT 하나를 묻는 질문 — 품목 생산량이 아니라 LOT 수량(inventory_view_problems·lot_quantity)
PROD_ERP_Q = re.compile(r"재고|원가|마감|결산|확정|회계")   # 재고·원가 확정 용도 — ERP 생산입고가 기준(2026-12-04 컨설턴트 보완)


def production_view_problems(question: str, text: str, sources: list[dict]) -> list[str]:
    """생산 수량은 용도로 원천을 고른다 — MES 공정실적은 현장관리용, ERP 생산입고는 재고·원가 확정용(2026-12-04 보완).
    용도가 드러나지 않으면 MES 마지막 공정 완공 양품이 기준, ERP 생산입고는 한 줄(2026-12-03 컨설턴트 결정:
    포장은 최종검사 후 양품을 포장한 것이라 MES 마지막 공정 실적과 ERP 실적은 맞아야 하나, 입고 시기는 다를 수 있다)."""
    q = question or ""
    if not PROD_Q.search(q) or PROD_EXPLICIT.search(q) or LOT_Q.search(q) or not sources:
        return []
    cited = {int(c) for c in CITE.findall(text or "")}
    used = set().union(*[source_nouns(s) for i, s in enumerate(sources) if i + 1 in cited and not s.get("error")] or [set()])
    if not used:
        return []
    out = []
    if PROD_ERP_Q.search(q):            # 재고·원가 확정용 생산 수량 — ERP 생산입고가 기준, MES 실적 한 줄
        if "ProductIncoming" not in used:
            out.append("재고·원가 확정용 생산 수량은 ERP 생산입고(ProductIncoming)가 기준인데 근거가 아님")
        if not re.search(r"MES|완공|공정\s*실적", text or ""):
            out.append("재고·원가 기준 생산 수량 답에 MES 공정실적(현장) 한 줄이 없음")
        return out
    if not {"OperationEnd", "ProductionPerformance"} & used:
        out.append("생산량은 MES 마지막 공정 완공 양품(OperationEnd, 현장관리용)이 기준인데 근거가 아님")
    if "입고" not in (text or ""):
        out.append("생산량 답 끝에 ERP 생산입고(재고·원가 확정) 기준 수량 한 줄이 없음")
    return out



INV_Q = re.compile(r"재고|출하\s*가능|남은\s*수량|보유")
INV_MES = re.compile(r"양품|잔량|현장")


def inventory_view_problems(question: str, text: str, sources: list[dict]) -> list[str]:
    """재고는 ERP LOT 재고(LotInventory)·품목 재고(Inventory)가 기준 — MES Lot 생산·양품수량(출고 미반영)을 재고로
    답하지 않는다(2026-12-04 컨설턴트 결정). 양품·잔량을 물으면 MES 양품수량·양품 잔량(lot_quantity)."""
    q = question or ""
    if not INV_Q.search(q) or INV_MES.search(q) or not sources:
        return []
    cited = {int(c) for c in CITE.findall(text or "")}
    used = set().union(*[source_nouns(s) for i, s in enumerate(sources) if i + 1 in cited and not s.get("error")] or [set()])
    if used and "Lot" in used and not {"LotInventory", "Inventory"} & used:
        return ["재고를 MES LOT 수량(생산·양품수량, 출고 미반영)으로 답함 — 재고는 ERP LOT 재고가 기준(lot_quantity)"]
    return []


DEFECT_Q = re.compile(r"불량")
DEFECT_TYPE_Q = re.compile(r"유형|종류|코드별|어떤\s*불량|무슨\s*불량|원인별")
DEFECT_CODE = re.compile(r"[A-Z]{2,4}-[A-Z]{3}\b")
INSP_DEF = re.compile(r'"InspectionQuantity"')         # 검사 실적 = 검사수량이 기록된 생산실적(결정 #89 ⑥)
TYPE_FILTER = re.compile(r'"DefectType\w*Code"\s*(?:=|IN\b|LIKE)', re.I)


def defect_view_problems(question: str, text: str, sources: list[dict]) -> list[str]:
    """불량 총계는 완공 불량, 유형별은 불량코드 유형별 기록(2026-12-04 컨설턴트 결정). 유형별 기록만 근거로 총계를 답하거나,
    유형 미상이 있는 결과를 받고도 답에 밝히지 않으면 되돌린다."""
    q = question or ""
    if not DEFECT_Q.search(q) or not sources:
        return []
    cited = {int(c) for c in CITE.findall(text or "")}
    srcs = [s for i, s in enumerate(sources) if i + 1 in cited and not s.get("error")]
    used = set().union(*[source_nouns(s) for s in srcs] or [set()])
    out = []
    # 결정 #85-S5: 특정 불량 유형을 묻는 질문(유형으로 거른 조회·코드를 든 질문)은 유형별 기록이 맞는 근거 — 총계 규칙 대상 아님
    # (2026-12-17 Claude D-SC05-09 기공 LOT·D-SC05-14 스크래치 날짜·D-SC05-16 FUNC-NOP LOT)
    typed = DEFECT_CODE.search(q) or any(TYPE_FILTER.search(str((s.get("args") or {}).get("sql") or "")) for s in srcs)
    if any(INSP_DEF.search(str((s.get("args") or {}).get("sql") or "")) for s in srcs):
        return []          # 결정 #91: '검사 실적' 정의(검사수량 대비 유형별 불량 합, #89 ⑥)를 쓴 답 — 회사 정의가 이 규칙보다 앞선다
    if not DEFECT_TYPE_Q.search(q) and not typed and used and "ProductionPerformanceQuality" in used and "OperationEnd" not in used:
        out.append("불량 총계를 유형별 기록 합으로 답함 — 총계는 완공 불량(OperationEnd)이 기준(defect_breakdown)")
    unknown = any(r.get("불량코드명") == "유형 미상" for s in srcs if s.get("tool") == "defect_breakdown" for r in s.get("rows") or [])
    if DEFECT_TYPE_Q.search(q) and unknown and "미상" not in (text or ""):
        out.append("유형 기록이 없는 불량(유형 미상)을 답에 밝히지 않음")
    return out


# 2-4 근거 없는 원인·대안 서술(2026-12-04 컨설턴트 승인): 원인·조치를 말하는 문장도 근거 번호를 붙이고, 그 근거가
# 원인·조치를 담은 결과여야 한다. 숫자가 없는 문장이라 수치 검사로는 잡히지 않던 서술을 검사로 강제한다.
CAUSE = re.compile(r"원인|때문|탓|기인|(?:로|으로)\s*인(?:해|한)|영향으로|발생\s*요인")
ADVICE = re.compile(r"권장|권고|좋겠|바랍니다|필요합니다|해야\s*합니다|하십시오|조치(?:가|를|로|는|해|하)|개선(?:이|을|하|해)|대책|점검(?:을|이)?\s*(?:하|권|필요)")
NO_CLAIM = re.compile(r"확인(?:된|되지)[^.。]*(?:원인|조치|대안)[^.。]*없|(?:원인|조치|대안)[^.。]*확인되지\s*않|(?:원인|조치|대안)[^.。]*(?:알|확인할|파악할|특정할)\s*수\s*없|(?:원인|조치|대안)[^.。]*(?:확인|파악|특정)(?:이|은)?\s*(?:불가|어렵)|근거가\s*없|다음과\s*같|아래와\s*같|아래\s*표|:\s*$|\?\s*$")   # 단정하지 않거나 뒤의 근거 있는 항목을 이끄는 문장 · 되묻는 문장("…조회해 보시겠어요?" — ⑥ 2026-12-10 qwen3.8 Q-SC03-06, v1.6)
# 원인 코드를 옮겨 적은 말("등록 기준 원인(EQ-006 자재부족)")은 원인 추정이 아니라 기록된 값 — ⑥ 2026-12-10 qwen3.6 Q-SC04-03(v1.6)
# 단정하지 않는 문장의 일반 형태(E2 — 사례별 예외 대신): 조건·가정("…하려면", "만약 …"), 더 조회할 것을 제안하는 문장
# ("추가 조회가 필요합니다", "함께 조회해 보시겠어요"). 2단계(2026-12-10) 5종 막힘 23건 중 이 형태가 다수 — 사실을 단정하지 않는다
# 부정된 결과("…로 인한 고장은 없었으며")는 원인 주장이 아니라 '없음' 주장 — '없음'의 근거는 F3이 본다(PC 재검사 2026-12-15 qwen3.6 Q-SC03-20)
# "…필요하면 … 확인해 보시기 바랍니다"도 조건(gpt-oss Q-SC03-07), "조치 절차는 … 확인된 데이터가 없습니다"는 확인 못 함(qwen3.8 Q-SC02-23)
HEDGE = re.compile(r"(?:로|으로)\s*인한\s*[^.。]{0,30}(?:없었|없습|없으며|없고|않았|않습)|(?:필요하|원하시|하시)면\s|필요할\s*(?:경우|때)|"
                   r"(?:원인|조치|대안|절차)[^.。]*확인된\s*(?:데이터|자료|근거)가\s*없|려면|만약|(?:추가|별도|함께|더)\s*(?:의\s*)?(?:적인\s*)?[^.。]{0,20}(?:조회|검색|확인|분석|대조)[^.。]{0,20}(?:필요|보시|하시|권|바랍)|조회해\s*보시")
CAUSE_CODE = re.compile(r"원인\s*(?:코드\s*)?[(（]?\s*[A-Z]{2,4}-\d{2,3}(?:-\d{1,3})?")
# 결정 #83-A: '원인 파악·분석·확인·규명'은 원인을 찾는 행동(조치·제안의 대상)이지 원인 단정이 아니다 — 원인 검사에서 그 말을 지운다.
# 2026-12-17 gpt-oss-120b 막힘 4건(공정 처리시간, 사이클타임 ×2, LKT-02): "원인 분석을 수행하고 …하십시오"가 원인 서술로 막힘
CAUSE_SEEK = re.compile(r"원인\s*(?:[·,/및과와]\s*(?:조치|대안|대책)\s*)?(?:에\s*대한\s*|을\s*|를\s*|의\s*)?"
                        r"(?:파악|분석|규명|조사|확인|추적|진단|근거|데이터|자료)"
                        r"|원인\s*(?:코드|이력|기록)\s*(?:을|를)\s*(?:조회|확인|파악|분석|찾)")       # "원인 코드를 조회해" — 찾는 행동
# 결정 #83-C: 기록에 남은 조치를 옮긴 과거형 문장("… 조치를 받았습니다[R2]")은 권고가 아니라 사실 — 조치 기록(정제·추론)을 근거로 들어야 한다.
# 2026-12-17 gpt-oss-120b Q-SC02-13: 정제 규칙 R04의 처리 내용을 옮긴 문장이 '조치·대안의 근거' 문제로 막힘
RECORDED = re.compile(r"조치\S{0,2}\s*(?:를|가|는|이)?\s*(?:받았|받은|받아|됐|되었|되어|이뤄졌|이루어졌|적용됐|적용되었|했|하였|취했|취해졌)"
                      r"|(?:조치|처리|격리|보정)(?:됐|되었|되어\s*있)")


# 결정 #85-S6: 원인을 단정하지 않는 일반 형태 — (가) '원인 코드'라는 열 이름("두 기준의 원인 코드가 다른 건 3건"),
# (나) 원인 정보가 결과에 없다는 말("이번 결과에는 원인 코드가 없습니다"·"원인은 이번 조회에 포함되지 않았"), (다) 답을 낸 조회·계산의
# 방법 설명("이번 조회는 가동 구간만 집계했기 때문입니다"), (라) 의문형("왜 적은지는"). 2026-12-17 Claude D-SC03-02·D-SC04-06·D-SC04-20
CAUSE_FIELD = re.compile(r"원인\s*코드")
CAUSE_ABSENT = re.compile(r"원인[^.。]{0,30}(?:없습니다|없음|없고|없어|포함되지\s*않|나오지\s*않|들어\s*있지\s*않|기록되지\s*않|남아\s*있지\s*않)")
METHOD = re.compile(r"^\W*(?:이번|이|위|해당|앞의)?\s*(?:조회|집계|계산|비교|표|답|수치|결과)(?:는|은|에서는?|가|이)\s")
ASKING = re.compile(r"(?:왜|무엇\s*때문|어떤\s*원인)[^.。]*(?:인지|는지|ㄴ지|한지)")


def is_cause(body: str) -> bool:
    """원인을 단정하는 문장인가 — 원인 코드를 옮긴 말(CAUSE_CODE)과 원인을 찾는 행동(CAUSE_SEEK), 원인이 아닌 일반 형태(#85-S6)는 빼고 본다."""
    if CAUSE_ABSENT.search(body) or METHOD.search(body) or ASKING.search(body):
        return False
    return bool(CAUSE.search(CAUSE_FIELD.sub(" ", CAUSE_SEEK.sub(" ", CAUSE_CODE.sub(" ", body)))))


def is_advice(body: str) -> bool:
    """권고·조치 제안 문장인가 — 기록된 조치를 옮긴 과거형(RECORDED)은 빼고 본다(#83-C)."""
    return bool(ADVICE.search(RECORDED.sub(" ", body)))
REASON_TOOLS = {"search_docs", "get_clause", "explain_inference", "find_inferred_events", "equipment_faults", "alarm_history", "get_lot_genealogy", "trace_lot",
                "find_affected_orders", "production_output", "lot_quantity", "defect_breakdown", "get_cleansing_history",
                "spec_out_windows"}
ADVICE_TOOLS = {"search_docs", "get_clause", "explain_inference", "find_inferred_events", "trace_lot"}          # 조치·대안: 작업표준·조치 문서, 추론 근거
REASON_COL = re.compile(r"(?i)cause|reason|error|defect|claim|원인|사유|비고|note|안내|유형|코드")


def _reason_source(s: dict, advice: bool) -> bool:
    if s.get("error"):
        return False
    tool = s.get("tool") or ""
    if tool in (ADVICE_TOOLS if advice else REASON_TOOLS):
        return True
    rows = [r for r in (s.get("rows") or []) if isinstance(r, dict)]
    if advice:      # 도구가 결과에 단 안내(예: '인터페이스 반영을 확인')는 조치의 근거
        return any(r.get("안내") for r in rows)
    return any(REASON_COL.search(str(k)) for r in rows[:1] for k in r)


def claim_problems(text: str, sources: list[dict]) -> list[str]:
    """원인·대안·조치 문장 — 근거 번호가 있고, 인용한 결과가 원인(원인 코드·불량 유형·이력·문서·추론) 또는
    조치(작업표준·조치 문서·추론 근거·도구 안내)를 담고 있어야 한다. "확인된 원인은 없습니다"처럼 단정하지 않는 문장은 제외."""
    out = []
    for sent, cites in units(text, None, inherit=False):
        body = CITE.sub("", sent)
        if not body.strip() or NO_CLAIM.search(body) or HEDGE.search(body):
            continue
        if cites and TABLE_ROW.match(sent.strip()):
            continue        # 결정 #82-2: 인용한 표의 행은 결과를 옮긴 값(원인 코드·비고) — 주장이 아니다. 값은 수치·식별자 검사가 본다
        advice, cause = is_advice(body), is_cause(body)
        recorded = bool(RECORDED.search(body)) and not advice and not cause
        cause = cause or recorded           # #83-C: 기록된 조치는 사실 주장 — 원인처럼 조치·원인을 담은 결과를 근거로 들어야 한다
        if not (advice or cause):
            continue
        cited = [c for c in sorted(cites) if 1 <= c <= len(sources)]
        short = body.strip()[:40]
        if not cited:
            out.append(f"원인·조치 문장에 근거 번호 없음: \"{short}\"")
            continue
        srcs = [sources[c - 1] for c in cited]
        # 결정 #85-S7: 기록된 조치는 그 처리를 적은 결과면 근거 — 명사 카드의 정제 요약("정제: 보정·격리 9행")도 정제 기록이다
        # (2026-12-17 Claude D-SC02-14 "정제로 원천 9행이 보정·격리되었습니다"[R1 명사 카드])
        if recorded and any(not s.get("error") and RECORD_WORDS.search(json.dumps(s.get("rows"), ensure_ascii=False, default=str)) for s in srcs):
            continue
        # 결정 #94(E1 — 형식은 고쳐서 통과): 기록된 조치를 다른 결과에서 옮기고 번호만 잘못 단 경우 — 그 질문의 다른 결과가
        # 조치 낱말과 문장의 수를 모두 담고 있으면 사실 오류가 아니다(12-17 D-SC02-14: 정제 9행[명사 카드 R1]을 [R4]로 인용)
        if recorded:
            nums = {n for n in re.findall(r"\d+(?:\.\d+)?", body)}
            alt = [s for s in sources if not s.get("error") and s not in srcs]
            if nums and any(RECORD_WORDS.search(t) and all(re.search(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", t) for n in nums)
                            for t in (json.dumps(s.get("rows"), ensure_ascii=False, default=str) for s in alt)):
                continue
        if cause and not any(_reason_source(s, False) for s in srcs):
            out.append(f"원인 서술의 근거가 원인을 담은 결과가 아님: \"{short}\"")
        elif advice and not cause and not any(_reason_source(s, True) for s in srcs):
            out.append(f"조치·대안의 근거가 작업표준·조치 문서나 추론 근거가 아님: \"{short}\"")
    return out


RECORD_WORDS = re.compile(r"보정|격리|정제|cleans|quarantine|nullify|replace_orphan|조치")
YIELD_Q = re.compile(r"수율")
YIELD_LOT_Q = re.compile(r"(?i)\blot\b|로트|까지|투입\s*대비|최종\s*(?:포장|공정|양품)")
YIELD_KPI_Q = re.compile(r"(?i)공정별|양품율|직행률|\bfpy\b")


def yield_problems(question: str, text: str, sources: list[dict]) -> list[str]:
    """LOT이 끝까지 가는 수율은 계보로(lot_yield) — 한 LOT 표의 열로 짐작하지 않는다(2차 Q-SC02-18, 2026-12-04 컨설턴트 승인)."""
    q = question or ""
    if not YIELD_Q.search(q) or not YIELD_LOT_Q.search(q) or YIELD_KPI_Q.search(q) or not sources:
        return []
    cited = {int(c) for c in CITE.findall(text or "")}
    used = set().union(*[source_nouns(s) for i, s in enumerate(sources) if i + 1 in cited and not s.get("error")] or [set()])
    if used and "ProductionPerformanceItem" not in used and re.search(r"\d", CITE.sub("", text or "")):
        return ["LOT 추적 수율을 계보 없이 답함 — 투입 LOT → 완제품 LOT은 생산실적투입품목으로 이어야 함(lot_yield)"]
    return []

def source_view_problems(question: str, text: str, sources: list[dict]) -> list[str]:
    """같은 현상을 두 원천이 기록할 때(고장: 등록 기준 EquipmentState · 알람 기준 Alarm) 질문자가 염두에 둔 원천을 따른다
    (2026-12-03 컨설턴트 결정). 원천이 드러나지 않은 고장 질문은 두 기준을 함께 — 근거와 답의 기준 표시를 본다."""
    q = question or ""
    if not FAULT_Q.search(q) or not sources:
        return []
    cited = {int(c) for c in CITE.findall(text or "")}
    used = set().union(*[source_nouns(s) for i, s in enumerate(sources) if i + 1 in cited and not s.get("error")] or [set()])
    if ALARM_Q.search(q) and not REG_Q.search(q):
        return [] if "Alarm" in used or not used else ["알람을 물었는데 근거가 알람 원장이 아님"]
    if REG_Q.search(q) and not ALARM_Q.search(q):
        return [] if "EquipmentState" in used or not used else ["정지 등록·정지시간을 물었는데 근거가 설비 상태 원장이 아님"]
    if used and not {"EquipmentState", "Alarm"} <= used:
        return ["고장 질문의 원천이 드러나지 않음 — 등록 기준(설비 상태)과 알람 기준(HIGH 알람)을 함께(equipment_faults)"]
    if used and not ("등록" in (text or "") and "알람" in (text or "")):
        return ["두 기준을 썼는데 답에 '등록 기준'·'알람 기준' 표시가 없음"]
    return []

def failure_note(sources: list[dict]) -> str:
    """답을 확정하지 못했을 때 보일 조회 오류 요약(없음과 구분)."""
    errs = [f"[R{i + 1}] {s.get('tool')}: {(s.get('error') or {}).get('code')}" for i, s in enumerate(sources) if s.get("error")]
    return (" 조회 오류: " + "; ".join(errs[:5])) if errs else ""

def compact(result: dict, max_rows: int, max_chars: int) -> str:
    """LLM에 넣을 도구 결과 — 행 수·글자 수 상한(전체는 화면·기록에 남는다)."""
    if "error" in result:
        return json.dumps({"error": result["error"]}, ensure_ascii=False)
    rows = result.get("rows") or []
    view = {"rows": rows[:max_rows], "row_count": len(rows), "truncated": bool(result.get("truncated")) or len(rows) > max_rows,
            "scope": result.get("scope"), "provenance": result.get("provenance")}
    s = json.dumps(view, ensure_ascii=False, default=str)
    # 행을 반씩 줄인다 — 0행까지 줄 수 있어야 끝난다. 전에는 max(1, n // 2)라 한 행이 상한보다 길면 1행에서 멈추지 않고
    # 무한히 돌았다(2회차 2026-12-07: Q-SC02-18에서 평가 프로세스 CPU 100%로 20분 정지). 남은 글은 상한에서 자른다.
    while len(s) > max_chars and view["rows"]:
        view["rows"] = view["rows"][: len(view["rows"]) // 2]
        view["truncated"] = True
        s = json.dumps(view, ensure_ascii=False, default=str)
    if not view["rows"] and rows:                       # 첫 행 하나가 상한보다 긴 경우 — 그 행의 앞부분이라도 보인다
        one = json.dumps({**view, "rows": rows[:1], "truncated": True, "row_cut": True}, ensure_ascii=False, default=str)
        s = one
    return s[:max_chars]
