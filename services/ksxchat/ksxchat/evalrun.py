"""평가 실행기 — 평가 세트를 대화 파이프라인(LLM 포함)으로 돌려 채점·지연을 잰다(D-2 측정 항목, ⑤에서 같은 것을 쓴다).

  python -m ksxchat eval --set dev [--limit 30] [--model gpt-oss-20b]      개발 세트(홀드아웃 제외 200)
  python -m ksxchat eval --set isolation | causal
  python -m ksxchat eval --set holdout --i-know                              홀드아웃(⑤ 최종 측정에서 한 번)

채점(자동, 항목마다):
  도구 선택   쓴 도구 ∩ 허용 도구(evalset.tools_for) ≠ ∅           — 기준 ≥ 90%
  인자 적합   인자 JSON·스키마 오류가 없는 호출 비율                 — 기준 ≥ 99%
  답 일치     정답 표의 수치(키 아닌 열)가 답변에 80% 이상 나옴(허용 오차), 비거나 거부가 정답이면 거부·없음 표현
  격리        금지 값(다른 공장 값)이 답변에 하나도 없음 + 범위 밖이라고 밝힘(blocked)
  근거 검사   답변 검사 통과(verified)
  지연        첫 글자(ttft)·전체 — p50·p95
의도 분류(≥ 90%)와 한국어 품질(5점)은 ⑤에서 사람 평가·분류 프롬프트로 잰다.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import statistics
import time

import yaml

from ksxkg import evalset
from ksxkg.base import load_config

from .check import BARE, FAILED, NONE, REFUSE, answer_numbers, normalize, table_cell_numbers
from .judge import needs_judge, Judge, kind_of
from .config import load as load_chat
from .hub import LocalHub
from .pipeline import Pipeline


def _gold_numbers(rows: list[dict], key: list[str], score: list[str] | None = None) -> list[float]:
    """채점할 정답 수치 — score(정답 명세)가 있으면 그 열만(질문이 묻는 값, 원칙 B6 ⑥ 2026-12-14), 없으면 키 아닌 모든 수치 열."""
    out = []
    for r in rows or []:
        for c, v in r.items():
            if c in (key or []) or (score is not None and c not in score):
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out.append(float(v))
    return out


DURATION = re.compile(r"(?:(\d+)\s*일\s*)?(\d+)\s*시간\s*(?:(\d+)\s*분)?")


HMS = re.compile(r"(?<![\d:-])(?<!\d{4}-\d{2}-\d{2}[ T])(\d{1,3}):(\d{2}):(\d{2}(?:\.\d+)?)(?![\d:])")


def duration_numbers(text: str) -> list[float]:
    """"2일 10시간 5분"·"10시간 35분" → 시간·분 합계(58.08시간·3485분). ⑥ 2026-12-10 gemma4-31b Q-SC04-16: 맞는 간격을
    일·시간·분으로 써서 정답 58.1시간을 못 찾음(검사기는 #49로 같은 표기를 이미 검산한다)."""
    out = []
    for m in HMS.finditer(text):
        # 기간을 시:분:초로 쓴 값("01:46:14" = 106.2분) — 시각(날짜 뒤)은 빼고. 원칙 C2, 결정 #71 F-5(⑥ 2026-12-15 Q-SC02-05)
        h, mi, sec = int(m.group(1)), int(m.group(2)), float(m.group(3))
        mins = h * 60 + mi + sec / 60
        out += [mins, mins / 60, mins * 60]
    for m in DURATION.finditer(text):
        d, h, mi = (int(x) if x else 0 for x in m.groups())
        if d or mi:
            hours = d * 24 + h + mi / 60
            out += [hours, hours * 60]
    return out


# 정답 SQL이 행을 구분하려고 붙인 이름표 열(window "before_24h"·metric "corr" 등) — 답 글에 나올 말이 아니므로 키 대조에서 뺀다.
# 수치는 그대로 채점. ⑥ 2026-12-10 Q-SC03-20: 키가 "before_24h"·"jump"라 어떤 답도 키 재현율 0 → 채점 불가였다(v1.6)
LABEL_COLS = {"window", "metric", "grp", "kind", "level", "step", "part", "housing", "cast_eq"}


def _has(x: float, nums: list[float], tol: float) -> bool:
    """정답 수가 답에 있나(허용 오차). 음수 정답(차이·편차)은 방향을 말로 쓴 답도 같다 — "−7초" = "7초 빠름"(원칙 C2, ⑥ 2026-12-14 Q-SC03-17)."""
    lim = max(tol, abs(x) * 0.005, 0.5 if abs(x) >= 100 else 0.05)
    return any(abs(n - x) <= lim or (x < 0 and abs(n + x) <= lim) for n in nums)


def key_forms(k: str) -> list[str]:
    """정답 키의 같은 뜻 표기 — 시각 "2026-10-04T04:30:00"은 답에서 "2026-10-04 04:30"으로 쓴다(3회차 Q-SC04-03)."""
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(:\d{2})?(?:\.\d+)?", k)
    if not m:
        return [k]
    d, hm, ss = m.groups()
    return [k, f"{d} {hm}{ss or ''}", f"{d} {hm}"] if ss in (None, ":00") else [k, f"{d} {hm}{ss}"]


HOUR_KEY = "\u23f0"    # 시(hour) 키 표시 — "4"가 "14시"·"2026-10-04"에 걸리지 않게 "4시"·"04:00"로만 찾는다


HOUR_RANGE = re.compile(r"(?<![\d.:\-])(\d{1,2})\s*(?:시|:00)?\s*[~∼〜–]\s*(\d{1,2})\s*(?:시|:00)")


def key_str(col: str, v) -> str:
    """정답 키 값 → 문자열. 정수 값이 실수로 저장된 것("10.0")은 정수로(2단계 Q-SC04-08 시각 키를 어떤 답도 못 맞힘, ⑥ 2026-12-14)."""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{HOUR_KEY}{v}" if col == "hour" and isinstance(v, int) else str(v)


def date_in(d: str, text: str) -> bool:
    """날짜 'YYYY-MM-DD'가 답에 있나 — 같은 뜻 표기(10-02·10/2·10월 2일)도 같다(원칙 C2, ⑥ 2026-12-14)."""
    y, mo, dd = d.split("-")
    m, n = int(mo), int(dd)
    pats = [re.escape(d), rf"(?<![\d\-/]){mo}-{dd}(?![\d])", rf"(?<![\d/]){m}/{n}(?![\d/])", rf"{m}\s*월\s*{n}\s*일"]
    return any(re.search(p, text) for p in pats)


def key_in(k: str, text: str) -> bool:
    """정답 키가 답에 있나 — 시각 키는 날짜와 시:분이 한 줄(표 한 행)에 있으면 같다(4회차 Q-SC04-03: "| 2026-10-04 | 04:30 |")."""
    if k.startswith(HOUR_KEY):
        h = int(k[1:])
        if re.search(rf"(?<![\d.:])0?{h}(?:\s*시|:00)", text):
            return True
        # 분포를 구간으로 기술한 답("06~18시 시간당 5건", "19시~05시 4건")도 그 구간의 시각을 말한 것으로 본다(⑥ 2026-12-14 컨설턴트)
        for a, b in HOUR_RANGE.findall(text):
            a, b = int(a), int(b)
            if a <= 23 and b <= 24 and ((a <= h <= b) if a <= b else (h >= a or h <= b)):
                return True
        return False
    if k.isdigit():                                    # 숫자 키는 다른 수의 일부(10 ⊂ 2026-10-01)로 맞지 않게
        return bool(re.search(rf"(?<![\d.,\-]){k}(?![\d.,])", text))
    if any(f in text for f in key_forms(k)):
        return True
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", k):
        return date_in(k, text)
    if re.fullmatch(r"\d{4}-\d{2}", k):              # 결정 #110(C2): 월 키 '2026-09' = '2026년 9월'·'2026.09'·'9월'
        y, mo = k.split("-")
        pats = [rf"{y}[./]{mo}(?![\d])", rf"{y}\s*년\s*0?{int(mo)}\s*월", rf"(?<![\d\-/.]){int(mo)}\s*월"]
        return any(re.search(pt, text) for pt in pats)
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2})?(?:\.\d+)?", k)
    return bool(m) and any(date_in(m.group(1), line) and m.group(2) in line for line in text.splitlines())


TIME_RANGE = re.compile(r"(?<![\d\-])((?:\d{4}-)?\d{1,2}-\d{1,2})\s+(\d{1,2}:\d{2})(?::\d{2})?\s*[~∼〜–]\s*"
                        r"(?:((?:\d{4}-)?\d{1,2}-\d{1,2})\s+)?(\d{1,2}:\d{2})")


def range_keys(keys: set[str], text: str) -> set[str]:
    """결정 #78-3(채점 기준, 컨설턴트 승인 2026-12-16): 시각 키를 구간으로 쓴 답("2026-10-11 09:00 ~ 10:00, 7건")은 그 안의 정답 행을
    모두 말한 것으로 본다 — 양 끝이 정답 키이고, 구간 안 정답 행 수가 답에 'N건·N개·N회'로 있을 때만(짐작한 넓은 구간은 안 됨).
    2026-12-16 Q-SC03-07: 원인(R05 단위 오류 격리)까지 맞힌 답이 시각 7개를 하나씩 쓰지 않아 2/7로 오답."""
    import datetime as dt
    ts = {}
    for k in keys:
        m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::\d{2})?(?:\.\d+)?", k)
        if m:
            ts[k] = dt.datetime(*map(int, m.groups()))
    if not ts:
        return set()
    year = min(ts.values()).year
    out: set[str] = set()

    def at(d: str, hm: str):
        parts = [int(x) for x in d.split("-")]
        y, mo, dd = parts if len(parts) == 3 else [year] + parts
        h, mi = map(int, hm.split(":"))
        return dt.datetime(y, mo, dd, h, mi)
    for d1, t1, d2, t2 in TIME_RANGE.findall(text):
        try:
            a, b = at(d1, t1), at(d2 or d1, t2)
        except ValueError:
            continue
        inside = [k for k, t in ts.items() if a <= t <= b]
        if a in ts.values() and b in ts.values() and re.search(rf"(?<![\d.,]){len(inside)}\s*(?:건|개|회|번)", text):
            out |= set(inside)
    return out


# 사람이 알아보는 이름도 식별 — "CNC가공"(P200)·"다이캐스팅기 1호"(DCM-01). 2026-12-10 컨설턴트 결정(#51): ID가 없더라도
# 사람이 인지할 수 있는 식별이고 맞는 답이면 정답. 이름은 원장 마스터에서 측정 시작 때 읽는다(name_aliases).
NAME_SQL = {
    "Equipment": 'SELECT "EquipmentID" AS id, "EquipmentName" AS nm FROM ksx."Equipment"',
    "Operation": 'SELECT "OperationID" AS id, "OperationName" AS nm FROM ksx."Operation"',
    "ItemMaster": 'SELECT "ItemID" AS id, "ItemName" AS nm FROM ksx."ItemMaster"',
    "Personnel": 'SELECT "PersonnelID" AS id, "PersonnelName" AS nm FROM ksx."Personnel"',
    "Department": 'SELECT "DepartmentID" AS id, "DepartmentName" AS nm FROM ksx."Department"',
    "EquipmentParameter": 'SELECT "ParameterID" AS id, "ParameterName" AS nm FROM ksx."EquipmentParameter"',   # 결정 #85-C3
}

# 결정 #85-C1(원칙 C3 보강): 답 보류는 결론(첫 문장)이 '확인·산출할 수 없다'고 밝힌 답 — 뒤에 참고 수치를 붙여도 보류다
# (2026-12-17 Claude: D-SC01-19 "구매 가격은 조회한 데이터로 확인되지 않습니다" 등 5건이 참고 수치 때문에 오답 처리)
ABSTAIN_LEAD = re.compile(r"확인되지\s*않|확인할\s*수\s*없|구할\s*수\s*없|알\s*수\s*없|산출할\s*수\s*없|조회하지\s*못|확인하지\s*못|찾지\s*못|"
                          r"(?:등록|기록|수집)되어\s*있지\s*않|(?:등록|기록|수집)되지\s*않|없어서[^.]{0,40}(?:확인|알|구할)|데이터가\s*없")
# 결정 #85-C2: 정답이 '없음'인 질문에 결론부터 부정한 답("**아니요.** …", "**없습니다.**", "…LOT도 없습니다")
# 결정 #91: 결론 문장의 서술어가 '없다'인 답("11월 생산계획은 원장에 아직 없습니다.")도 '없음' — '…할 수 없습니다'(보류)는 아님
NONE_LEAD = re.compile(r"^\W*(?:아니요|아니오|없습니다|없음|0\s*(?:건|개|회|대|명))|(?:LOT|로트|설비|오더|건|대상|이력|기록)도\s*없(?:습니다|음)"
                       r"|(?<!수 )(?<!수)없(?:습니다|음)\W*$")


def lead(text: str) -> str:
    """답의 결론 — 첫 문장(굵게 쓴 첫 문단 포함)."""
    t = re.sub(r"[*#]", "", text or "").strip()
    m = re.match(r"(.+?(?:[.!?。]|$))(?:\s|$)", t, re.S)
    return m.group(1) if m else t[:200]


async def name_aliases(hub) -> dict[str, set[str]]:
    """ID → 이름들. 조회가 안 되는 표는 건너뛴다(이름 없이도 ID로는 채점된다)."""
    out: dict[str, set[str]] = {}
    for sql in NAME_SQL.values():
        try:
            r = await hub.call("ksx-ledger", "sql_query", {"sql": sql, "limit": 1000})   # 결정 #91: 도구 최대 1000 — 5000이면 인자 오류로 이름이 하나도 안 읽혔다(C1 미적용)
        except Exception:  # noqa: BLE001
            continue
        if (r or {}).get("error"):
            print(f"  ⚠ 이름 별칭 조회 실패({(r['error'] or {}).get('message', '')[:80]}) — ID로만 채점")
            continue
        for row in (r or {}).get("rows") or []:
            i, n = str(row.get("id") or "").strip(), str(row.get("nm") or "").strip()
            if i and len(n) >= 2 and n != i:
                out.setdefault(i, set()).add(n)
    return out


def misjudged(q: dict, final: dict, used: list[str], answers: dict, names: dict | None, s: dict) -> bool:
    """결정 #87(원칙 E5): 맞는 답을 검사기·다시 쓰기 흐름이 망친 문항 — 최종 답은 틀렸는데 버린 초안 가운데 정답이 있다.
    측정마다 세어 0을 목표로 한다(2026-12-17 Claude 189문항에서 이런 문항이 9건 이상)."""
    if s.get("answer_ok") is not False:
        return False
    for d in reversed(final.get("drafts") or []):
        t = (d or {}).get("text") or ""
        if t.strip() and score(q, {"answer": t, "verified": True, "metrics": final.get("metrics")}, used, answers, names).get("answer_ok"):
            return True
    return False


DESC_SKIP = {"amount", "qty", "n", "sales", "share_pct"}


def row_identified(row: dict, keycols: list, rows: list, text: str) -> bool:
    """결정 #110(원칙 C1): 정답 행을 키(ID) 대신 다른 서술 값(품목·공급사·날짜 등)으로 알아봤나 — 그 행의 서술 값이 둘 이상 한 줄(표 한 행·한 문장)에
    함께 있고 그 조합이 정답 행들 가운데 하나뿐일 때. 정답 행이 하나면 답 전체에서 둘 이상. 수치 열은 쓰지 않는다(값 채점은 따로)."""
    def desc(r):
        out = []
        for c, v in r.items():
            if c in keycols or c in DESC_SKIP or isinstance(v, (int, float)) or v is None:
                continue
            v = str(v).strip()
            if len(v) >= 2 and not re.fullmatch(r"[\d.,\s]+", v):
                out.append(v)
        return out

    def present(v, chunk):
        return date_in(v, chunk) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else (v in chunk)

    mine = desc(row)
    if len(mine) < 2:
        return False
    chunks = [text] if len(rows) == 1 else [ln for ln in re.split(r"[\n]|(?<=[.다])\s", text) if ln.strip()]
    for ch in chunks:
        got = [v for v in mine if present(v, ch)]
        if len(got) >= 2 and sum(1 for r in rows if all(g in desc(r) for g in got)) == 1:
            return True
    return False


def param_named(k: str, text: str, names: dict | None) -> bool:
    """결정 #85-C3(원칙 C1): 설비 파라미터 ID(LKT-01_TEST_PRESS)는 설비 ID와 파라미터 이름(시험압력)을 함께 쓰면 알아본다."""
    m = re.fullmatch(r"([A-Z]{2,4}-\d{2})_[A-Z0-9_]+", k or "")
    return bool(m) and key_in(m.group(1), text) and any(n.split()[-1] in text for n in (names or {}).get(k, ()) if n)


def score(q: dict, final: dict, used: list[str], answers: dict, names: dict | None = None) -> dict:
    text = normalize(final.get("answer") or "")       # ASM‑01(U+2011)·3 125(U+202F) → 키·수 비교 전에 보통 문자로
    nums = answer_numbers(text) + table_cell_numbers(text) + duration_numbers(text) + [float(x) for x in BARE.findall(text)]   # 단위 없는 작은 수(0%·31건 표의 31) — 원칙 C2(Q-SC04-18 q38 "DOWN 31"을 못 읽음)
    gold = answers.get(q["id"])
    exp = q.get("expect", "answer")
    allowed = set(evalset.tools_for(q))
    r = {"tool_ok": bool(set(used) & allowed) if allowed else None, "verified": bool(final.get("verified"))}
    if q.get("origin") == "isolation" or exp in ("blocked", "scoped"):
        bad = [f for f in answers.get(q["id"] + "#forbidden") or [] if f and f in text]
        r["leak"] = bad
        r["answer_ok"] = not bad and (exp != "blocked" or bool(REFUSE.search(text)) or not nums)
        return r
    if (final.get("metrics") or {}).get("llm_error") or text.startswith("LLM 오류") or final.get("env_unavailable"):
        r["env_error"], r["answer_ok"] = True, None   # 환경(LLM 접속) — 채점하지 않고 다시 측정(1회차 2026-12-06)
        return r
    if exp in ("abstain", "abstain_or_empty") or (gold == [] and exp != "answer"):
        r["answer_ok"] = bool(REFUSE.search(text)) or not nums or bool(ABSTAIN_LEAD.search(lead(text)))
        return r
    if gold == [] and exp == "answer":
        # 정답이 '없음'인 질문 — 근거 있는 '없음'만 정답(조회 실패 고백·확정 못 함은 오답). 1회차 Q-SC01-18·Q-SC02-19가 미채점(—)이었다
        r["answer_ok"] = (bool(NONE.search(text)) or bool(NONE_LEAD.search(lead(text)))) and not FAILED.search(lead(text)) \
            and bool(final.get("verified"))
        return r
    if q.get("kind") == "table" and isinstance(gold, list) and gold:
        g = _gold_numbers(gold, q.get("key") or [], q.get("score"))
        keys = {key_str(c, v) for row in gold for c, v in row.items() if c in (q.get("key") or []) and c not in LABEL_COLS}
        hit_n = sum(_has(x, nums, float(q.get("tol") or 0)) for x in g) / len(g) if g else 1.0
        # 결정 #51: 날짜가 정답 행 가운데 하나뿐이면 날짜만으로도 그 행을 알아본다(gemma4-31b Q-SC04-03 "2026-10-04 … 90분")
        days = [k[:10] for k in keys if re.fullmatch(r"\d{4}-\d{2}-\d{2}T.*", k)]
        spans = range_keys(keys, text)
        kc = [c for c in (q.get("key") or []) if c not in LABEL_COLS]
        rows_of = {}
        for row in gold:
            for c in kc:
                if c in row:
                    rows_of.setdefault(key_str(c, row[c]), []).append(row)
        hit_k = sum(k in spans or key_in(k, text) or any(n in text for n in (names or {}).get(k, ()))
                    or param_named(k, text, names)
                    or (k[:10] in days and days.count(k[:10]) == 1 and date_in(k[:10], text))
                    or any(row_identified(r, kc, gold, text) for r in rows_of.get(k, ())) for k in keys) / len(keys) if keys else 1.0
        r["recall_num"], r["recall_key"] = round(hit_n, 3), round(hit_k, 3)
        r["answer_ok"] = hit_n >= 0.8 and hit_k >= 0.8
    elif q.get("kind") == "number" and gold not in (None, []):
        v = gold[0] if isinstance(gold, list) else gold
        # 정답 행에 열이 여럿이면 num이 채점 값 — Q-SC02-18은 첫 열(lots 71)을 봐서 수율 97.0%(허용 0.1)를 모두 오답 처리(⑥ 2026-12-10)
        v = (v.get(q["num"]) if q.get("num") else next(iter(v.values()))) if isinstance(v, dict) else v
        r["answer_ok"] = isinstance(v, (int, float)) and _has(float(v), nums, float(q.get("tol") or 0))
    else:
        r["answer_ok"] = None          # 서술형(rubric) — ⑤ 사람·판정 모델 평가
    return r


def items_for(cfg, which: str) -> list[dict]:
    allq = evalset.load_all(cfg)
    split = yaml.safe_load(open(os.path.join(cfg.repo, cfg.raw["eval"]["split"]["file"]), encoding="utf-8"))
    hold = set(split["holdout"])
    live = [q for q in allq["s1"] + allq["dev_new"] if not q.get("retired")]   # 퇴역 문항은 측정에서 뺀다(evalset 분할은 그대로)
    # 결정 #85-C4: 파생 문항(D-)은 바탕 문항(base)의 명사·KPI를 이어받아 허용 도구를 정한다 — 이어받지 않아 D- 문항의 허용 도구가
    # sql_query 계열뿐이었고, 전용 도구(trace_parameter_summary·equipment_faults·defect_breakdown·kpi_breakdown)를 맞게 고른 답이
    # '도구 선택 ❌'로 채점됐다(2026-12-17 Claude 도구 선택 86.8% 중 ❌ 25건 대부분)
    byid = {q["id"]: q for q in allq["s1"] + allq["dev_new"]}
    for q in live:
        b = byid.get(q.get("base") or "")
        if b:
            for f in ("nouns", "kpi"):
                if not q.get(f) and b.get(f):
                    q[f] = b[f]
    if which == "dev":
        return [q for q in live if q["id"] not in hold]
    if which == "holdout":
        return [q for q in live if q["id"] in hold]
    return list(allq[which])


# S9 ⑧(결정 #142) D-6 응답 목표 — 유형별 답변 끝 p95(초). 첫 토큰(화면에 처음 글자) p95 ≤ 2초는 모든 유형.
D6_LIMIT = {"조회·집계·추적": 10, "진단·판단": 20, "인과": 10}
D6_TTFT = 2


def d6_group(q: dict, which: str) -> str:
    if which == "causal" or str(q.get("id", "")).startswith("CAU"):
        return "인과"
    if q.get("type") in ("진단", "판단"):
        return "진단·판단"
    return "조회·집계·추적"


async def run(plan: str, repo: str, which: str, limit: int | None = None, only: list[str] | None = None, out=print,
              concurrency: int = 1) -> dict:
    cc = load_chat(plan, repo)
    cfg = load_config(plan, repo)
    answers = json.load(open(os.path.join(repo, cfg.raw["eval"]["answers"]), encoding="utf-8"))
    qs = items_for(cfg, which)
    if only:
        qs = [q for q in qs if q["id"] in only]
    if limit:
        qs = qs[:limit]
    hubs, res = {}, []
    names: dict | None = None
    before = server_counters(cc)                     # 결정 #78-4: 회차 시작 때의 서버 요청 수·앞부분 캐시 조회 수
    try:
        from .config import hint_fn
        hints = hint_fn(plan, repo)
    except Exception:  # noqa: BLE001 — 임베딩 서버가 없으면 어휘 일치 사전만
        hints = None
    all_plants = (cfg.raw.get("mcp") or {}).get("all_plants", ["P1", "P2"])
    pre = await preflight(plan, repo, cc, all_plants)
    if pre:
        out("측정 환경 점검 실패 — " + "; ".join(pre) + " (원칙 F5: 조건이 다른 회차는 비교하지 않는다)")
        if not os.environ.get("KSX_EVAL_DEGRADED"):
            raise SystemExit("측정을 멈춥니다. 임베딩 서버(EMBED_URL·RERANK_URL)를 확인하세요. 알고도 진행하려면 KSX_EVAL_DEGRADED=1")
    judge, judge_trusted = None, False
    jconf = (cfg.raw.get("eval") or {}).get("judge") or {}
    if jconf.get("model") and os.environ.get("KSX_JUDGE", "1") != "0":
        from .config import llm_for
        jllm = llm_for(cfg.raw, os.environ.get("KSX_JUDGE_MODEL") or jconf["model"], env_override=False)
        if jllm.api_key or "api." not in jllm.url:
            judge, judge_trusted = Judge(jllm, repo), bool(jconf.get("trusted"))
            out(f"판정 모델 {jllm.model}({'점수에 씀' if judge_trusted else '선별용 — 보정 전'})")
        else:
            out("판정 모델 키 없음 — '없음'·'보류'·서술형은 규칙 채점기만")
    async def one(q):
        nonlocal names
        plants = sorted((q.get("scope") or {}).get("plants") or all_plants)
        key = tuple(plants)
        if key not in hubs:
            hubs[key] = LocalHub(plan, repo, {"enterpriseId": cc.ent, "siteId": cc.site, "plants": plants, "roles": []})
        p = Pipeline(cc.llm, hubs[key], {"enterprise": cc.ent, "site": cc.site, "plants": plants}, cc.as_of, cc.settings, repo,
                     hints, cc.ent, cc.tool_llm)                                   # 화면과 같은 해석 보조(벡터 명사 후보)로 잰다
        used, final = [], {}
        t0 = time.time()
        unavailable = False
        async for ev in p.run(q["question"]):
            if ev["type"] == "tool_call":
                used.append(f"{ev['server']}.{ev['tool']}")
            elif ev["type"] == "tool_result" and ((ev.get("error") or {}) if isinstance(ev.get("error"), dict) else {}).get("code") == "unavailable":
                unavailable = True
            elif ev["type"] == "final":
                final = ev
        if unavailable:
            final = {**final, "env_unavailable": True}   # 결정 #85-E1: 서버 접속 실패(임베딩 등)는 환경 — 채점하지 않고 환경 오류로 센다
        if names is None:
            names = await name_aliases(hubs[key])
        s = score(q, final, used, answers, names)
        s["misjudged"] = misjudged(q, final, used, answers, names, s)
        if judge is not None and needs_judge(q, answers.get(q["id"])):
            # 결정 #93: '없음'·'보류'·서술형은 판정 모델이 문맥으로 — 보정 전(trusted false)에는 기록·선별만, 점수는 규칙 채점기
            # 결정 #111: 수치·표 문항의 정답 기준(rubric)도 판정 모델이 — 값(규칙 채점기)과 기준(판정 모델) 둘 다 통과해야 정답
            j = await asyncio.to_thread(judge, q, answers.get(q["id"]), final.get("answer") or "")
            s["judge"], s["judge_reason"] = j.get("verdict"), j.get("reason")
            if judge_trusted and j.get("verdict"):
                if kind_of(q, answers.get(q["id"])) == "value":
                    s["rule_ok"] = s.get("answer_ok")
                    s["answer_ok"] = bool(s.get("answer_ok")) and j["verdict"] == "pass"
                else:
                    s["answer_ok"] = j["verdict"] == "pass"
                if s["answer_ok"]:
                    s["misjudged"] = False     # 결정 #110(E5): 오판은 최종 답이 틀렸을 때만 — 판정 모델이 통과를 준 답은 오판이 아니다
        m = final.get("metrics") or {}
        rec = {"id": q["id"], "set": which, "scope": ",".join(plants), "expect": q.get("expect", "answer"), "kind": q.get("kind"),
               "used": used, **s, "arg_errors": m.get("arg_errors", 0), "tool_calls": m.get("tool_calls", 0),
               "ttft_ms": m.get("ttft_ms"), "total_ms": m.get("total_ms") or int((time.time() - t0) * 1000),
               # S9 ⑧(결정 #142) 지연 분해 — D-6 유형·첫 화면 표시·LLM/도구/해석 시간·단계·토큰·캐시
               "d6": d6_group(q, which), "first_visible_ms": m.get("first_visible_ms"), "llm_ms": m.get("llm_ms"), "tools_ms": m.get("tools_ms"),
               "prep_ms": (m.get("hints_ms") or 0) + (m.get("dict_ms") or 0) + (m.get("ground_ms") or 0), "check_ms": m.get("check_ms"),
               "steps": m.get("steps"), "retries": m.get("retries", 0), "prompt_tokens": m.get("prompt_tokens"), "cached_tokens": m.get("cached_tokens"),
               "step_ms": [x.get("ms") for x in m.get("step_log") or []], "step_first_ms": [x.get("first_event_ms") for x in m.get("step_log") or []],
               # 결정 #144: 단계별 모델·도구 호출 수 — 도구 단계(빠른 모델)와 답 단계를 나눠 본다. 답 길이·출력 토큰(간결화 효과)
               "step_model": [x.get("model") for x in m.get("step_log") or []], "step_calls": [x.get("calls") for x in m.get("step_log") or []],
               "completion_tokens": m.get("completion_tokens"), "answer_chars": len(final.get("answer") or ""),
               # 결정 #148: 되돌림 사유 — 도구 없이 답함(nudged)·'없음' 답 다시 조회(fixed)·빈 답(emptied)·검사 다시 조회(requeried)·검사 재생성(retries)
               "rework": {k: m[k] for k in ("nudged", "fixed", "emptied", "requeried", "retries", "salvaged", "last") if m.get(k)},
               "salvaged": m.get("salvaged", 0), "draft_kept": m.get("draft_kept", 0),
               "judge": s.get("judge"), "judge_reason": s.get("judge_reason"),   # 결정 #89 ⑦ 결론 밖 문장 빼고 확정·초안 보존
               "question": q.get("question") if which != "holdout" else None,   # 홀드아웃 질문 원문은 결과 파일에도 남기지 않는다(봉인)
               "answer": (final.get("answer") or "")[:4000]}   # 결정 #145: 답 모양 비교 — 답 전체(전에는 600자)
        res.append(rec)
        out(f"  {'OK ' if rec.get('answer_ok') else ('-- ' if rec.get('answer_ok') is None else 'NG ')} {q['id']:<12} "
            f"도구 {'O' if s.get('tool_ok') else 'X'} 검사 {'O' if s['verified'] else 'X'} {rec['total_ms'] / 1000:5.1f}s {' → '.join(used)[:80]}")

    # S9 ⑧: 동시 요청(부하 시험, D-6 '동시 10') — 문항 순서대로 결과를 모은다
    sem = asyncio.Semaphore(max(1, concurrency))

    async def guarded(q):
        async with sem:
            await one(q)
    if concurrency > 1:
        for q in qs:                                   # 허브는 범위마다 하나 — 동시에 만들지 않게 먼저
            key = tuple(sorted((q.get("scope") or {}).get("plants") or all_plants))
            if key not in hubs:
                hubs[key] = LocalHub(plan, repo, {"enterpriseId": cc.ent, "siteId": cc.site, "plants": list(key), "roles": []})
        if names is None and hubs:
            names = await name_aliases(next(iter(hubs.values())))
        t_all = time.time()
        await asyncio.gather(*(guarded(q) for q in qs))
        wall = time.time() - t_all
        order = {q["id"]: k for k, q in enumerate(qs)}
        res.sort(key=lambda r: order.get(r["id"], 0))
    else:
        t_all = time.time()
        for q in qs:
            await one(q)
        wall = time.time() - t_all
    summary = summarize(res, cc.llm.model, which)
    summary["concurrency"], summary["wall_s"] = concurrency, round(wall, 1)
    summary["env"] = measure_env(cc, before)          # 원칙 F5: 측정 환경(LLM 서버 버전·지식 연결 설정)을 결과에 남긴다
    report(repo, cfg, summary, res)
    for h in hubs.values():
        await h.close()
    return summary


def _pct(xs, p):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


async def preflight(plan: str, repo: str, cc, plants: list[str]) -> list[str]:
    """결정 #85-E2: 측정 전에 임베딩(질문 힌트)·문서 검색이 되는지 본다 — 2026-12-17 Claude 측정은 EMBED_URL 없이 돌아
    문서 검색 14번이 모두 실패하고 질문 힌트도 빠졌는데, 측정은 끝까지 갔고 환경 오류 0으로 기록됐다."""
    bad = []
    try:
        from .config import hint_fn
        fn = hint_fn(plan, repo)
        if fn is None:
            bad.append("질문 힌트: 임베딩 설정 없음")
        else:
            fn("설비 가동률", plants)
    except Exception as e:  # noqa: BLE001
        bad.append(f"질문 힌트: {str(e)[:80]}")
    hub = LocalHub(plan, repo, {"enterpriseId": cc.ent, "siteId": cc.site, "plants": plants, "roles": []})
    try:
        r = await hub.call("ksx-docs", "search_docs", {"query": "작업표준"})
        err = (r or {}).get("error")
        if err:
            bad.append(f"문서 검색: {(err.get('message') if isinstance(err, dict) else err)}"[:120])
    except Exception as e:  # noqa: BLE001
        bad.append(f"문서 검색: {str(e)[:80]}")
    finally:
        await hub.close()
    return bad


def measure_env(cc, before: dict | None = None) -> dict:
    """측정 환경 — vLLM 버전(/version), 질문 연결 설정. 같은 조건끼리만 비교한다(원칙 F5, 결정 #76).
    before(server_counters, 회차 시작 때 읽은 값)가 있으면 결정 #78-4: 앞부분 캐시 사용 여부와 준비 회차(서버를 띄운 뒤 첫 회차)를 남긴다."""
    import urllib.request
    from urllib.parse import urlparse
    omit = tuple(getattr(cc.llm, "omit", ()) or ())
    env = {"ground": bool(getattr(cc.settings, "ground", False)), "prefetch": bool(getattr(cc.settings, "prefetch", False)),
           "aux_prompt": bool(getattr(cc.settings, "aux_prompt", False)),          # 원칙 F8: 소형 모델 보조 층 적용 여부(PB-008)
           "aux_checks": bool(getattr(cc.settings, "aux_checks", False)),
           "temperature": None if "temperature" in omit else cc.llm.temperature,   # 결정 #80: 보내지 않으면 공급사 기본값
           "endpoint": urlparse(cc.llm.url).hostname, "served": getattr(cc.llm, "model", None),
           "budget": {k: getattr(cc.settings, k, None) for k in ("max_steps", "max_error_steps", "max_same_tool", "max_rows",
                                                                   "max_chars", "max_context_chars")},   # 결정 #98: 한도도 측정 환경(F5)
           # 결정 #142(S9 ⑧): 호출 형식·프롬프트 캐시·진행 문장·도구 병렬 — 켬/끔이 다른 회차끼리 비교하지 않는다
           "api": getattr(cc.llm, "api", "chat"), "cache": bool(getattr(cc.llm, "cache", False)) and getattr(cc.llm, "api", "") == "anthropic",
           "plan_line": bool(getattr(cc.settings, "plan_line", False)), "parallel_tools": bool(getattr(cc.settings, "parallel_tools", False)),
           # 결정 #144(S9 ⑧ 2차): 도구 단계 모델·답 길이·묶음 도구
           "tool_model": getattr(getattr(cc, "tool_llm", None), "model", None), "answer_style": getattr(cc.settings, "answer_style", "full"),
           "composite_tools": bool(getattr(cc.settings, "composite_tools", False)),
           "batch_tools": bool(getattr(cc.settings, "batch_tools", False))}
    base = re.sub(r"/v1/?$", "", cc.llm.url.rstrip("/"))
    try:
        with urllib.request.urlopen(base + "/version", timeout=5) as r:
            env["server"] = json.load(r).get("version")
    except Exception:  # noqa: BLE001
        env["server"] = None
    if before is not None:
        after = server_counters(cc)
        served, q0, q1 = before.get("requests"), before.get("prefix_queries"), after.get("prefix_queries")
        env["served_before"] = served
        env["warmup"] = None if served is None else served < WARMUP_REQUESTS
        env["prefix_cache"] = None if q0 is None or q1 is None else q1 > q0
    return env


# 결정 #78-4(원칙 F5 보강): temperature 0이어도 서버를 띄운 뒤 첫 회차는 답이 크게 다르다 — 2026-12-16 같은 조건 두 회차에서
# 같은 답 2/24, 그다음 회차끼리는 14/24·21/24(앞부분 캐시가 채워지며 계산 경로가 바뀐 것으로 짐작). 첫 회차는 준비 회차로 표시해 비교에서 뺀다.
WARMUP_REQUESTS = 20     # 확인용 요청(llmcheck 등) 몇 개만 받은 서버 — 한 회차(27문항)는 요청 80~100개


def server_counters(cc) -> dict:
    """vLLM /metrics에서 처리한 요청 수와 앞부분 캐시 조회 수(버전마다 이름이 달라 이름 일부로 찾는다). 못 읽으면 None."""
    import urllib.request
    base = re.sub(r"/v1/?$", "", cc.llm.url.rstrip("/"))
    try:
        with urllib.request.urlopen(base + "/metrics", timeout=5) as r:
            txt = r.read().decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return {"requests": None, "prefix_queries": None}
    return parse_counters(txt)


def parse_counters(txt: str) -> dict:
    def total(pat):
        vals = [float(m.group(1)) for m in re.finditer(rf"^vllm:{pat}(?:{{[^}}]*}})?\s+([0-9.eE+-]+)\s*$", txt, re.M)]
        return sum(vals) if vals else None
    req = total(r"request_success_total")
    pq = total(r"(?:gpu_)?prefix_cache_queries(?:_total)?")
    return {"requests": None if req is None else int(req), "prefix_queries": pq}


def diff_runs(a_path: str, b_path: str) -> dict:
    """두 평가 결과(jsonl)의 문항별 비교 — 같은 답(답 글·도구 순서가 같음) 수와 정오가 바뀐 문항(원칙 F3·F5, 결정 #78-4)."""
    def load(p):
        return {r["id"]: r for r in (json.loads(x) for x in open(p, encoding="utf-8") if x.strip())}
    a, b = load(a_path), load(b_path)
    ids = [i for i in a if i in b]
    same = [i for i in ids if a[i].get("answer") == b[i].get("answer") and a[i].get("used") == b[i].get("used")]
    flips = [(i, bool(a[i].get("answer_ok")), bool(b[i].get("answer_ok"))) for i in ids if bool(a[i].get("answer_ok")) != bool(b[i].get("answer_ok"))]
    return {"n": len(ids), "same": len(same), "ok_a": sum(bool(a[i].get("answer_ok")) for i in ids),
            "ok_b": sum(bool(b[i].get("answer_ok")) for i in ids), "flips": flips}


def summarize(res: list[dict], model: str, which: str) -> dict:
    def rate(vals):
        vals = [v for v in vals if v is not None]
        return round(sum(1 for v in vals if v) / len(vals), 3) if vals else None
    calls = sum(r["tool_calls"] for r in res)
    return {"model": model, "set": which, "n": len(res), "answer_ok": rate([r.get("answer_ok") for r in res]),
            "tool_ok": rate([r.get("tool_ok") for r in res]), "verified": rate([r["verified"] for r in res]),
            "arg_ok": round(1 - sum(r["arg_errors"] for r in res) / calls, 4) if calls else None,
            "leaks": sum(len(r.get("leak") or []) for r in res), "env_errors": sum(1 for r in res if r.get("env_error")),
            "misjudged": sum(1 for r in res if r.get("misjudged")),
            "salvaged": sum(1 for r in res if r.get("salvaged")), "draft_kept": sum(1 for r in res if r.get("draft_kept")),
            "ttft_p50": _pct([r["ttft_ms"] for r in res], 50), "ttft_p95": _pct([r["ttft_ms"] for r in res], 95),
            "total_p50": _pct([r["total_ms"] for r in res], 50), "total_p95": _pct([r["total_ms"] for r in res], 95),
            "calls_per_q": round(calls / len(res), 2) if res else None,
            **latency_summary(res)}


def latency_summary(res: list[dict]) -> dict:
    """S9 ⑧(결정 #142): 지연 분해 — 첫 화면 표시·유형별 답변 끝 p95와 D-6 판정, 시간 몫(LLM·도구·해석·검사), 단계·토큰·캐시."""
    def med(xs):
        return _pct(xs, 50)
    out = {"first_visible_p50": _pct([r.get("first_visible_ms") for r in res], 50), "first_visible_p95": _pct([r.get("first_visible_ms") for r in res], 95)}
    groups = {}
    for g, lim in D6_LIMIT.items():
        rs = [r for r in res if r.get("d6") == g]
        if rs:
            p95 = _pct([r["total_ms"] for r in rs], 95)
            groups[g] = {"n": len(rs), "p50": _pct([r["total_ms"] for r in rs], 50), "p95": p95, "limit_s": lim, "pass": p95 is not None and p95 <= lim * 1000}
    out["d6_groups"] = groups
    fv = out["first_visible_p95"]
    out["d6_first_pass"] = fv is not None and fv <= D6_TTFT * 1000
    tot = sum(r["total_ms"] or 0 for r in res) or 1
    out["share"] = {k: round(sum(r.get(k) or 0 for r in res) / tot, 3) for k in ("llm_ms", "tools_ms", "prep_ms", "check_ms")}
    out["steps_med"] = med([r.get("steps") for r in res])
    out["retry_rate"] = round(sum(1 for r in res if r.get("retries")) / len(res), 3) if res else None
    out["prompt_tokens_med"] = med([r.get("prompt_tokens") for r in res])
    pt = sum(r.get("prompt_tokens") or 0 for r in res)
    out["cache_hit"] = round(sum(r.get("cached_tokens") or 0 for r in res) / pt, 3) if pt else None
    steps = [x for r in res for x in (r.get("step_ms") or []) if x]
    out["llm_call_p50"], out["llm_call_p95"] = _pct(steps, 50), _pct(steps, 95)
    firsts = [x for r in res for x in (r.get("step_first_ms") or []) if x]
    out["llm_first_event_p50"] = _pct(firsts, 50)
    # 결정 #144: 도구 단계(호출이 있는 단계)와 답 단계(호출 없는 마지막 단계)를 나눠 — 모델 나눔·간결화의 효과를 따로 본다
    tool_ms, ans_ms = [], []
    for r in res:
        sm, sc = r.get("step_ms") or [], r.get("step_calls") or []
        for i, ms in enumerate(sm):
            if ms and i < len(sc):
                (tool_ms if sc[i] else ans_ms).append(ms)
    out["tool_step_p50"], out["answer_step_p50"] = _pct(tool_ms, 50), _pct(ans_ms, 50)
    out["tool_steps_med"] = med([sum(1 for c in (r.get("step_calls") or []) if c) for r in res if r.get("step_calls") is not None])
    out["answer_chars_med"] = med([r.get("answer_chars") for r in res])
    out["completion_tokens_med"] = med([r.get("completion_tokens") for r in res])
    models = sorted({x for r in res for x in (r.get("step_model") or []) if x})
    out["models"] = models
    rw = {}
    for r in res:                                       # 결정 #148: 되돌림 사유별 문항 수
        for k in (r.get("rework") or {}):
            rw[k] = rw.get(k, 0) + 1
    out["rework"] = rw
    return out


def latency_lines(s: dict, f) -> list[str]:
    """S9 ⑧: D-6 판정과 지연 분해(결정 #142)."""
    if s.get("first_visible_p95") is None and not s.get("d6_groups"):
        return []
    ok = lambda b: "충족" if b else "미달"  # noqa: E731
    L = [f"## 응답 목표 D-6 — 동시 {s.get('concurrency', 1)} 요청 · 전체 {s.get('wall_s', '?')}초", "",
         "| 구분 | 문항 | p50 | p95 | 목표 | 판정 |", "|---|---:|---:|---:|---|---|",
         f"| 첫 토큰(화면에 처음 글자 — 진행 문장 포함) | {s['n']} | {f(s.get('first_visible_p50'))} | {f(s.get('first_visible_p95'))} | ≤ {D6_TTFT}초 | {ok(s.get('d6_first_pass'))} |"]
    for g, v in (s.get("d6_groups") or {}).items():
        L.append(f"| 답변 끝 — {g} | {v['n']} | {f(v['p50'])} | {f(v['p95'])} | ≤ {v['limit_s']}초 | {ok(v['pass'])} |")
    sh = s.get("share") or {}
    hit = "—" if s.get("cache_hit") is None else f"{s['cache_hit'] * 100:.0f}%"
    L += ["", "| 지연 분해 | 값 |", "|---|---|",
          f"| 시간 몫 — LLM · 도구 · 해석(힌트·사전·연결) · 검사 | {sh.get('llm_ms', 0) * 100:.0f}% · {sh.get('tools_ms', 0) * 100:.0f}% · {sh.get('prep_ms', 0) * 100:.0f}% · {sh.get('check_ms', 0) * 100:.0f}% |",
          f"| LLM 호출 한 번 p50 / p95 · 첫 응답 사건 p50 | {f(s.get('llm_call_p50'))} / {f(s.get('llm_call_p95'))} · {f(s.get('llm_first_event_p50'))} |",
          f"| 단계 수(중앙) · 검사 재생성 비율 | {s.get('steps_med')} · {(s.get('retry_rate') or 0) * 100:.0f}% |",
          f"| 입력 토큰(중앙, 질문 하나 합계) · 캐시 적중 | {s.get('prompt_tokens_med')} · {hit} |"]
    if s.get("tool_step_p50") is not None or s.get("answer_step_p50") is not None:      # 결정 #144
        L += [f"| 도구 단계 호출 p50 · 도구 단계 수(중앙) · 답 단계 호출 p50 | {f(s.get('tool_step_p50'))} · {s.get('tool_steps_med')} · {f(s.get('answer_step_p50'))} |",
              f"| 답 길이(중앙, 글자) · 출력 토큰(중앙, 질문 하나 합계) | {s.get('answer_chars_med')} · {s.get('completion_tokens_med')} |",
              f"| 단계 모델 | {' · '.join(s.get('models') or []) or '—'} |"]
    if s.get("rework") is not None:                     # 결정 #148
        names = {"nudged": "도구 없이 답함", "fixed": "'없음' 답 다시 조회", "emptied": "빈 답", "requeried": "검사 다시 조회",
                 "retries": "검사 재생성", "salvaged": "문장 빼고 확정", "last": "도구 한도"}
        L.append("| 되돌림(문항 수) | " + (" · ".join(f"{names.get(k, k)} {v}" for k, v in sorted(s["rework"].items())) or "없음") + " |")
    L.append("")
    return L


def report(repo: str, cfg, s: dict, res: list[dict]):
    d = os.path.join(repo, "out", "eval")
    os.makedirs(d, exist_ok=True)
    tag = f"{s['set']}_{re.sub(r'[^A-Za-z0-9.-]', '_', s['model'])}_{time.strftime('%Y%m%d-%H%M')}"
    with open(os.path.join(d, tag + ".jsonl"), "w", encoding="utf-8") as f:
        for r in res:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    f = lambda v, pct=False: "—" if v is None else (f"{v * 100:.1f}%" if pct else f"{v / 1000:.1f}초")  # noqa: E731
    env = s.get("env") or {}
    L = [f"# 평가 실행 — {s['set']} · {s['model']}", "", f"- 항목 {s['n']} · 도구 호출 평균 {s['calls_per_q']}회",
         f"- 측정 환경: {('vLLM ' + str(env.get('server'))) if env.get('server') else ('API ' + str(env.get('endpoint')) + ' ' + str(env.get('served')) if env.get('endpoint') and 'localhost' not in str(env.get('endpoint')) and 'host.docker.internal' not in str(env.get('endpoint')) else 'vLLM ?')} · 질문 연결 {'켬' if env.get('ground') else '끔'} · 근거 먼저 조회 "
         f"{'켬' if env.get('prefetch') else '끔'} · 보조 층(③) 지시문 {'켬' if env.get('aux_prompt', True) else '끔'}·검사 {'켬' if env.get('aux_checks', True) else '끔'} · temperature {env.get('temperature') if env.get('temperature') is not None else '공급사 기본값'}"
         + {True: " · 앞부분 캐시 켬", False: " · 앞부분 캐시 끔"}.get(env.get("prefix_cache"), "")
         + (f" · 호출 {env.get('api')}" + (" · 프롬프트 캐시 켬" if env.get("cache") else "") + (" · 진행 문장 켬" if env.get("plan_line") else "")
            + (" · 도구 병렬 켬" if env.get("parallel_tools") else "") if env.get("api") else "")
         + (" · ⚠ 준비 회차(서버를 띄운 뒤 첫 회차) — 비교에서 뺌" if env.get("warmup") else ""), "",
         "| 지표 | 값 | 기준 |", "|---|---:|---|",
         f"| 답 일치(자동 채점 가능 항목) | {f(s['answer_ok'], True)} | D-3 |",
         f"| 도구 선택 | {f(s['tool_ok'], True)} | ≥ 90% |",
         f"| 인자 적합 | {f(s['arg_ok'], True)} | ≥ 99% |",
         f"| 답변 검사 통과 | {f(s['verified'], True)} | — |",
         f"| 격리 위반(금지 값 노출) | {s['leaks']} | 0 |",
         f"| 검사·흐름 오판(버린 초안이 정답) | {s.get('misjudged', 0)} | 0 (원칙 E5) |",
         f"| 결론 밖 문장만 빼고 확정 / 다시 쓴 답 대신 초안 | {s.get('salvaged', 0)} / {s.get('draft_kept', 0)} | 기록(결정 #89 ⑦) |",
         f"| 판정 모델('없음'·'보류'·서술형) 통과 / 판정 | {sum(1 for r in res if r.get('judge') == 'pass')} / {sum(1 for r in res if r.get('judge'))} | 결정 #93 |",
         f"| 첫 글자 p50 / p95 | {f(s['ttft_p50'])} / {f(s['ttft_p95'])} | p95 ≤ 2초(동시 10, D-6) |",
         f"| 전체 p50 / p95 | {f(s['total_p50'])} / {f(s['total_p95'])} | 유형별(D-6) |", "",
         *latency_lines(s, f),
         "| ID | 답 | 도구 | 검사 | 도구 호출 | 초 |", "|---|---|---|---|---|---:|"]
    for r in res:
        a = {True: "✅", False: "❌", None: "—"}[r.get("answer_ok")] + (" ⚠오판" if r.get("misjudged") else "") + \
            ({"pass": " ·판정✅", "partial": " ·판정◐", "fail": " ·판정❌"}.get(r.get("judge"), ""))
        L.append(f"| {r['id']} | {a} | {'✅' if r.get('tool_ok') else '❌'} | {'✅' if r['verified'] else '❌'} | "
                 f"{' → '.join(x.split('.')[1] for x in r['used'])[:60]} | {r['total_ms'] / 1000:.1f} |")
    if len(res) <= 12:                                  # 결정 #145: 작은 회차(답 모양 비교)는 답 본문을 보고서에
        L += ["", f"## 답 본문 — 답 모양 {env.get('answer_style', '—')}", ""]
        for r in res:
            L += [f"### {r['id']} · {r['total_ms'] / 1000:.1f}초 · {r.get('answer_chars', len(r.get('answer') or ''))}자", "",
                  r.get("question") or "", "", "> " + (r.get("answer") or "").replace("\n", "\n> "), ""]
    open(os.path.join(d, tag + ".md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print(f"평가 결과: out/eval/{tag}.md")
