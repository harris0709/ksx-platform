"""ksx-timeseries — 설비 파라미터·알람 (구현안내서 표 30, S9 D-4: 시계열 저장소 대신 원장 + 추론 그래프).

  trace_parameter_summary  파라미터 수집값 요약(건수·평균·최소·최대·규격 이탈) — 기간
  spec_out_windows         규격(USL·LSL) 또는 관리한계(UCL·LCL) 이탈 구간 — 이탈 값 사이 간격이 merge_gap_minutes 이내면 한 구간
  alarm_history            설비 알람 이력(발생·해제), 미해제만

원천은 원장 TraceParameter·EquipmentParameter(+Ext 관리한계)·Alarm. 도구 계약(이름·입출력)은 안내서 그대로라
나중에 시계열 저장소로 바꿔도 도구·평가가 그대로다(S11에서 운영 데이터량으로 판단).
"""
from __future__ import annotations

import re

from ksxkg.base import DbError

from .core import Context, ToolError, cleansing_notice, db_error, ledger_rows, result

TS = re.compile(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?$")


def _lit(v: str) -> str:
    return "'" + str(v).replace("'", "''") + "'"


def _ts(v: str | None, name: str) -> str | None:
    if v in (None, ""):
        return None
    if not TS.match(str(v)):
        raise ToolError("invalid_args", f"{name}: 날짜·시각 형식(YYYY-MM-DD 또는 YYYY-MM-DDTHH:MM)")
    ts = f"timestamp {_lit(str(v).replace('T', ' '))}"
    # 날짜만 쓴 끝(to)은 그날을 포함한다 — "10-01~10-20"을 to=2026-10-20으로 넘기면 20일 하루가 빠졌다
    # (⑥ 2026-12-14 gpt-oss Q-SC03-06: CNC-03 진동 63회 → 59회, v1.7). 시각을 주면 그 시각 전까지(제외).
    return f"({ts} + interval '1 day')" if name == "to" and len(str(v)) == 10 else ts


def _rows(ctx: Context, sql: str) -> list[dict]:
    try:
        return ledger_rows(ctx, sql, timeout_ms=30000)
    except DbError as e:
        raise db_error(e)


def _param(ctx: Context, parameterID: str) -> dict:
    got = _rows(ctx, 'select p."ParameterID", p."EquipmentID", p."ParameterName", p."USL", p."LSL", p."ParameterUOMCode" as "UOMCode", x."UCL", x."LCL" '
                     'from ksx."EquipmentParameter" p left join ext."EquipmentParameterExt" x using ("ParameterID") '
                     f'where p."ParameterID" = {_lit(parameterID)}')
    return got[0] if got else {}


def _limit(ctx: Context) -> str:
    """'없음'과 '권한 밖'을 한 문장으로 — 둘을 가르면 다른 공장 설비·파라미터가 있다는 사실이 드러난다(D-12)."""
    pl = ",".join(ctx.scope.describe().get("plants") or [])
    return f"사용자 권한 제한(공장 {pl}) 범위 밖입니다" if pl else "사용자 권한 제한 범위 밖입니다"



def _error_codes(ctx: Context, code: str) -> tuple[list[str], str | None]:
    """질문의 알람 코드 → 원장 ErrorCode 목록.
    원천 코드(MES A101)는 S2 대응표로 표준 코드(EQ-003-01)로, 상위 코드(EQ-003 온도 이상)는 하위 코드(EQ-003-01 …)까지.
    원장 어디에도 없는 코드면 행 0("한 번도 없음"처럼 읽힘) 대신 not_found + 원장 코드 목록(2026-12-03 PC: A101 → 0행 → '발생 안 함' 오답)."""
    from .ontology import code_labels, code_sources
    have = {r["ErrorCode"]: r["msg"] for r in _rows(ctx, 'select "ErrorCode", min("ErrorMessage") as msg from ksx."Alarm" '
                                                         'where "AlarmID" like \'%-ON\' group by 1 order by 1')}
    key = str(code).strip()
    std, note = key, None
    if key not in have and not any(c.startswith(key + "-") for c in have):
        src = {}
        for v, srcs in (code_sources(ctx).get("EquipmentErrorCode") or {}).items():   # 설비오류코드 그룹 안에서만
            for sy, gr, c, _nm in srcs:
                src.setdefault(c.upper(), (v, f"{sy} {gr}"))
        if key.upper() in src:
            std, where = src[key.upper()]
            note = f"원천 코드 {key}({where}) → 원장 표준 코드 {std}(S2 공통코드 대응)"
    codes = [c for c in have if c == std or c.startswith(std + "-")]
    if not codes:
        labels = code_labels(ctx).get("EquipmentErrorCode") or {}
        raise ToolError("not_found", f"알람 오류 코드 {key}은(는) 원장에 없거나 {_limit(ctx)} — 원장 코드(표준) 중에서 고르세요",
                        suggest=[f"{c} {labels.get(c, '')}".strip() for c in have][:40])
    if len(codes) > 1 or codes[0] != std:
        note = (note + " · " if note else "") + f"{std} 하위 코드 포함: {', '.join(codes)}"
    return codes, note

def _norm(x: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣]", "", str(x or "")).upper()


def resolve_param(rows: list[dict], text: str) -> tuple[dict | None, str | None, list[dict]]:
    """파라미터 이름 해석(1-4 근본 조치, 2026-12-03) — 모델이 ID를 짐작하지 않아도 되게.
    rows = 범위 안 파라미터(ParameterID·ParameterName·EquipmentID). 받는 꼴:
      정확한 ID(DCM-02_MOLD_TEMP) · 표기 차이(dcm-02 mold temp, DCM02_MOLDTEMP) · 설비 + 한글 이름(DCM-02 금형온도).
    돌려주는 값: (하나로 정해진 행 | None, 해석 설명 | None, 후보 행들)."""
    key = str(text or "").strip()
    for r in rows:
        if r["ParameterID"] == key:
            return r, None, [r]
    nk = _norm(key)
    hit = [r for r in rows if _norm(r["ParameterID"]) == nk]
    if len(hit) == 1:
        return hit[0], f"{key} → {hit[0]['ParameterID']}(표기 차이)", hit
    eqs = sorted({r["EquipmentID"] for r in rows if _norm(r["EquipmentID"]) and _norm(r["EquipmentID"]) in nk},
                 key=lambda e: -len(_norm(e)))
    eq = eqs[0] if eqs else None
    if not eq and re.search(r"[A-Za-z]{2,5}[-_ ]?\d{1,3}", key):
        return None, None, rows      # 설비 ID처럼 보이는데 범위 안 설비가 아님 — 다른 설비의 같은 항목으로 바꾸지 않는다(not_found)
    pool = [r for r in rows if r["EquipmentID"] == eq] if eq else rows
    rest = nk.replace(_norm(eq), "", 1) if eq else nk
    if not rest:
        return None, None, pool
    def item(r):
        code = _norm(r["ParameterID"][len(r["EquipmentID"]):] if r["ParameterID"].startswith(r["EquipmentID"]) else r["ParameterID"])
        return code, _norm(r.get("ParameterName"))
    exact = [r for r in pool if rest in item(r)]
    near = exact or [r for r in pool if any(v and (rest in v or v in rest) for v in item(r))]
    if len(near) == 1:
        return near[0], f"{key} → {near[0]['ParameterID']}({near[0].get('ParameterName') or ''})", near
    return None, None, near or pool


def _need_param(ctx: Context, parameterID: str) -> tuple[dict, str | None]:
    """파라미터를 이름 해석으로 정한다. 정해지지 않으면 행 0 대신 오류 + 고를 후보(설비가 정해졌으면 그 설비의 것만).
    목록은 조회 계정·RLS로 보이는 것만이라 범위 밖 설비의 존재를 드러내지 않는다."""
    vis = _rows(ctx, 'select "ParameterID", "ParameterName", "EquipmentID" from ksx."EquipmentParameter" order by 1')
    hit, note, cands = resolve_param(vis, parameterID)
    if hit:
        p = _param(ctx, hit["ParameterID"])
        if p:
            return p, note
    sug = [f'{r["ParameterID"]} {r["ParameterName"] or ""}'.strip() for r in cands][:60]
    if hit is None and 1 < len(cands) < len(vis):
        raise ToolError("invalid_args", f"파라미터 '{parameterID}'이(가) 여럿에 해당 — 설비 ID와 항목 이름을 함께(예: LKT-01 시험압력) 또는 항목 이름만(설비 전부). 후보는 suggest",
                        suggest=sug)
    raise ToolError("not_found", f"파라미터 {parameterID}은(는) 없거나 {_limit(ctx)} — 설비 ID + 항목 이름(예: LKT-01 시험압력)으로, 설비를 모르면 항목 이름만(예: 시험압력 — 범위 안 설비 전부)",
                    suggest=sug)

MAX_MULTI = 20


def _params_for(ctx: Context, parameterID: str) -> tuple[list[dict], str | None]:
    """파라미터 하나 또는, 설비 없이 항목만 준 경우(예: "금형온도"·"사이클타임") 범위 안 설비들의 같은 항목 전부(결정 #71, F-2).
    전에는 '여럿에 해당' 오류만 내서 모델이 아무 설비(DCM-01)나 고르거나 라인 ID(ML01)를 넣었다 — ⑥ 2026-12-15 gpt-oss
    Q-SC03-02·03-17·03-20. 설비 ID처럼 보이는 글자가 범위 안 설비가 아니면 바꾸지 않는다(not_found 그대로)."""
    vis = _rows(ctx, 'select "ParameterID", "ParameterName", "EquipmentID" from ksx."EquipmentParameter" order by 1')
    hit, note, cands = resolve_param(vis, parameterID)
    if hit:
        p = _param(ctx, hit["ParameterID"])
        if p:
            return [p], note
    names = {_norm(c.get("ParameterName")) for c in cands}
    if hit is None and 1 < len(cands) < len(vis) and len(names) == 1 and len(cands) <= MAX_MULTI \
            and not any(_norm(c["EquipmentID"]) in _norm(parameterID) for c in cands):
        ps = [p for p in (_param(ctx, c["ParameterID"]) for c in cands) if p]
        if ps:
            return ps, (f"{parameterID} → 설비 {len(ps)}대의 같은 항목({cands[0].get('ParameterName') or ''}) 모두: "
                        + ", ".join(p["ParameterID"] for p in ps))
    p, note = _need_param(ctx, parameterID)
    return [p], note


def _multi(ctx: Context, ps: list[dict], note: str, one, **kw) -> dict:
    """같은 항목을 설비마다 조회해 합친다 — 행마다 parameterID·equipment, provenance에 설비별 규격·한계·횟수."""
    rows, per, cut = [], [], False
    for p in ps:
        r = one(ctx, p["ParameterID"], **kw)
        cut = cut or bool(r.get("truncated"))
        for x in r.get("rows") or []:
            rows.append({"parameterID": p["ParameterID"], "equipment": p.get("EquipmentID"), **x})
        pv = r.get("provenance") or {}
        per.append({k: pv.get(k) for k in ("parameter", "equipment", "spec", "control", "crossings", "measurements_out",
                                           "window_count", "other_limit", "cleansing") if pv.get(k) is not None}
                   | {"rows": len(r.get("rows") or [])})
    prov = {"store": "원장 TraceParameter·EquipmentParameter(시계열 저장소 대체, S9 D-4)", "parameter_resolved": note,
            "parameters": per, "until": ctx.as_of or "now",
            "multi_note": "설비를 정하지 않아 범위 안 설비의 같은 항목을 모두 조회 — 행은 설비(parameterID)별. 어느 설비인지 답에 밝힌다"}
    return result(rows, prov, ctx.scope.describe(), cut)


def _prov(ctx: Context, p: dict, extra: dict) -> dict:
    return {"store": "원장 TraceParameter·EquipmentParameter(시계열 저장소 대체, S9 D-4)", "parameter": p.get("ParameterID"),
            "equipment": p.get("EquipmentID"), "name": p.get("ParameterName"), "unit": p.get("UOMCode"),
            "spec": {"USL": p.get("USL"), "LSL": p.get("LSL")}, "control": {"UCL": p.get("UCL"), "LCL": p.get("LCL")}, **extra}


def trace_parameter_summary(ctx: Context, parameterID: str, **kw) -> dict:
    f, t = _ts(kw.get("from"), "from"), _ts(kw.get("to"), "to")
    ps, note = _params_for(ctx, parameterID)  # 이름 해석 — 범위 밖·없는 파라미터는 not_found(+ 범위 안 후보), 항목만이면 설비 전부
    if len(ps) > 1:
        return _multi(ctx, ps, note, trace_parameter_summary, **kw)
    p = ps[0]
    # 기준 시각 뒤의 측정은 '아직 없는' 기록 — 알람·고장 도구와 같이 기준 시각에서 자른다(결정 #71 F-3, ⑥ 2026-12-15 Q-SC03-06 63회 → 정답 61회)
    cond = [f't."ParameterID" = {_lit(p["ParameterID"])}'] + ([f't."EventDateTime" >= {f}'] if f else []) + \
           ([f't."EventDateTime" < {t}'] if t else []) + [f't."EventDateTime" <= {ctx.sql_now()}']
    sql = f"""
select t."ParameterID" as "parameterID", count(t."ParameterValue") as n, round(avg(t."ParameterValue"), 3) as avg,
       round(min(t."ParameterValue"), 3) as min, round(max(t."ParameterValue"), 3) as max,
       round(stddev_samp(t."ParameterValue"), 3) as stddev,
       count(*) filter (where t."ParameterValue" > p."USL" or t."ParameterValue" < p."LSL") as out_of_spec,
       count(*) filter (where t."ParameterValue" > x."UCL" or t."ParameterValue" < x."LCL") as out_of_control,
       min(t."EventDateTime") as first, max(t."EventDateTime") as last
from ksx."TraceParameter" t join ksx."EquipmentParameter" p using ("ParameterID")
left join ext."EquipmentParameterExt" x using ("ParameterID")
where {' and '.join(cond)} group by 1"""
    rows = _rows(ctx, sql)
    return result(rows, _prov(ctx, p, {"from": kw.get("from"), "to": kw.get("to"), "until": ctx.as_of or "now",
                                       **({"parameter_resolved": note} if note else {})}),
                  ctx.scope.describe(), False)


def spec_out_windows(ctx: Context, parameterID: str, limit: str = "spec", merge_gap_minutes: int = 60, with_lots: bool = False,
                     **kw) -> dict:
    if limit not in ("spec", "control"):
        raise ToolError("invalid_args", "limit은 spec(규격 USL·LSL) 또는 control(관리한계 UCL·LCL)")
    gap = max(1, min(int(merge_gap_minutes), 10080))
    f, t = _ts(kw.get("from"), "from"), _ts(kw.get("to"), "to")
    hi, lo = ('p."USL"', 'p."LSL"') if limit == "spec" else ('x."UCL"', 'x."LCL"')
    ps, note = _params_for(ctx, parameterID)  # 조회 SQL을 만들기 전에 정한다(전에는 받은 글자 그대로 SQL에 넣은 뒤 확인)
    if len(ps) > 1:
        return _multi(ctx, ps, note, spec_out_windows, limit=limit, merge_gap_minutes=merge_gap_minutes, with_lots=with_lots, **kw)
    p = ps[0]
    cond = [f't."ParameterID" = {_lit(p["ParameterID"])}', f'(t."ParameterValue" > {hi} or t."ParameterValue" < {lo})'] + \
           ([f't."EventDateTime" >= {f}'] if f else []) + ([f't."EventDateTime" < {t}'] if t else []) + \
           [f't."EventDateTime" <= {ctx.sql_now()}']                         # 기준 시각에서 자른다(결정 #71 F-3)
    sql = f"""
with o as (
  select t."EventDateTime" as t, t."ParameterValue" as v, case when t."ParameterValue" > {hi} then 'high' else 'low' end as side,
         case when t."EventDateTime" - lag(t."EventDateTime") over (order by t."EventDateTime") <= interval '{gap} minutes' then 0 else 1 end as brk
  from ksx."TraceParameter" t join ksx."EquipmentParameter" p using ("ParameterID")
  left join ext."EquipmentParameterExt" x using ("ParameterID")
  where {' and '.join(cond)}),
g as (select *, sum(brk) over (order by t) as grp from o)
select min(t) as start, max(t) as "end", count(*) as n, round(max(v), 3) as max, round(min(v), 3) as min,
       string_agg(distinct side, ',') as side
from g group by grp order by 1"""
    res = {"parameter_resolved": note} if note else {}
    rows = _rows(ctx, sql)
    if rows:
        # 횟수의 뜻(결정 #47, 2026-12-07): 정상(한계 안)에서 한계 밖으로 넘어간 횟수 — 연속 이탈은 1회, 측정 누락은 건너뜀.
        # 구간 수(merge_gap_minutes로 묶음)와 다르다 — 5회차 Q-SC03-06: 60분 병합 구간 41을 '횟수'로 답함(정답 63)
        out = f'coalesce(t."ParameterValue" > {hi} or t."ParameterValue" < {lo}, false)'
        tcond = [cond[0], 't."ParameterValue" is not null'] + cond[2:]
        cnt = _rows(ctx, f"""with s as (select {out} as o, lag({out}) over (order by t."EventDateTime") as prev
  from ksx."TraceParameter" t join ksx."EquipmentParameter" p using ("ParameterID")
  left join ext."EquipmentParameterExt" x using ("ParameterID") where {' and '.join(tcond)})
select count(*) filter (where o and not coalesce(prev, false)) as crossings, count(*) filter (where o) as measurements_out from s""")
        if cnt:
            res.update({"crossings": cnt[0]["crossings"], "measurements_out": cnt[0]["measurements_out"],
                        "count_note": "'몇 번·횟수'는 crossings(정상에서 한계 밖으로 넘어간 횟수, 연속 이탈은 1회). "
                                      "행(구간)은 merge_gap_minutes 안의 이탈을 묶은 것, measurements_out은 한계 밖 측정 건수"})
    if not rows:
        cl = cleansing_notice(ctx, ["TraceParameter"], "row_data->>'ParameterID' = " + _lit(p["ParameterID"]))
        if cl:
            res.update({"cleansing": cl["rows"], "cleansing_note": cl["note"]})
        # 다른 한계로는 벗어난 측정이 있는지 — 3회차 Q-SC03-06: '관리상한'을 묻는데 limit=spec으로 0행 → "넘은 적 없음"
        other = "control" if limit == "spec" else "spec"
        ohi, olo = ('p."USL"', 'p."LSL"') if other == "spec" else ('x."UCL"', 'x."LCL"')
        ocond = cond[:1] + [f'(t."ParameterValue" > {ohi} or t."ParameterValue" < {olo})'] + cond[2:]
        got = _rows(ctx, f"""select count(*) as n, min(t."EventDateTime") as first from ksx."TraceParameter" t
join ksx."EquipmentParameter" p using ("ParameterID") left join ext."EquipmentParameterExt" x using ("ParameterID") where {' and '.join(ocond)}""")
        if got and got[0].get("n"):
            names = {"spec": "규격(USL·LSL)", "control": "관리한계(UCL·LCL)"}
            res["other_limit"] = {"limit": other, "measurements_out": got[0]["n"], "first": got[0]["first"],
                                  "note": f"{names[limit]} 기준으로는 0구간이지만 {names[other]} 기준으로는 벗어난 측정 {got[0]['n']}건 — "
                                          f"질문이 {names[other]}을 묻는다면 limit='{other}'로 다시 부른다"}
    if with_lots:
        # 이탈 측정이 그 설비에서 LOT 가공(착공~완공) 중에 있었던 LOT — S7 R-020(스펙아웃 LOT)과 같은 판단
        lots = _rows(ctx, f"""
select s."LotID", s."OperationID", min(t."EventDateTime") as first_out, count(*) as n_out, round(max(t."ParameterValue"), 3) as max
from ksx."OperationStart" s join ksx."OperationEnd" e using ("LotID", "OperationID")
join ksx."TraceParameter" t on t."EquipmentID" = s."EquipmentID" and t."EventDateTime" between s."OperationStartTime" and e."OperationEndTime"
join ksx."EquipmentParameter" p on p."ParameterID" = t."ParameterID" left join ext."EquipmentParameterExt" x on x."ParameterID" = t."ParameterID"
where {' and '.join(cond)} group by 1, 2 order by 1""")
        return result(lots, _prov(ctx, p, {"limit": limit, "windows": rows[:20], "window_count": len(rows),
                                           "lots": "이탈 측정이 그 설비의 LOT 착공~완공 사이에 있던 LOT(S7 R-020과 같은 판단)", **res}),
                      ctx.scope.describe(), False)
    return result(rows, _prov(ctx, p, {"limit": limit, "merge_gap_minutes": gap, "until": ctx.as_of or "now",
                                       "inferred": "S7 R-020(스펙아웃 LOT)은 ksx-ontology에서 — 같은 구간의 LOT", **res}),
                  ctx.scope.describe(), False)


SEVERITY = {"HIGH", "MEDIUM", "LOW"}


def alarm_history(ctx: Context, equipmentID: str | None = None, open_only: bool = False, as_of: str | None = None,
                  errorCode: str | None = None, severity: str | None = None, **kw) -> dict:
    if not equipmentID and not errorCode:
        raise ToolError("invalid_args", "equipmentID(설비 ID) 또는 errorCode(알람 오류 코드) 중 하나는 필요")
    ignored = None
    if equipmentID and errorCode and not _rows(ctx, f'select 1 as x from ksx."Equipment" where "EquipmentID" = {_lit(equipmentID)}'):
        ignored, equipmentID = equipmentID, None          # 코드로 찾는 질문에 공장 코드(P1) 등을 설비로 넣은 경우 — 코드만으로
    if equipmentID and not _rows(ctx, f'select 1 as x from ksx."Equipment" where "EquipmentID" = {_lit(equipmentID)}'):
        codes = _rows(ctx, f'select distinct "ErrorCode" from ksx."Alarm" where "ErrorCode" = {_lit(equipmentID)}')
        vis = [r["EquipmentID"] for r in _rows(ctx, 'select "EquipmentID" from ksx."Equipment" order by 1')]
        raise ToolError("not_found", f"설비 {equipmentID}은(는) 없거나 {_limit(ctx)}" + (" — 알람 오류 코드라면 errorCode 인자로" if codes else ""),
                        suggest=vis[:40])
    now = _ts(as_of, "as_of") or ctx.sql_now()
    f, t = _ts(kw.get("from"), "from"), _ts(kw.get("to"), "to")
    if severity and str(severity).upper() not in SEVERITY:
        raise ToolError("invalid_args", "severity는 HIGH(고장 연동)·MEDIUM·LOW(경보)")
    codes, code_note = _error_codes(ctx, errorCode) if errorCode else ([], None)
    cond = ([f'a."EquipmentID" = {_lit(equipmentID)}'] if equipmentID else []) + \
           ([f'a."ErrorCode" in ({", ".join(_lit(c) for c in codes)})'] if codes else []) + [f'a."EventDateTime" <= {now}'] + \
           ([f'a."EventDateTime" >= {f}'] if f else []) + ([f'a."EventDateTime" < {t}'] if t else [])
    sql = f"""
select a."AlarmID" as "alarmID", a."EquipmentID", a."ErrorCode", a."EventDateTime",
       (select min(b."EventDateTime") from ksx."Alarm" b where b."AlarmID" = replace(a."AlarmID", '-ON', '-OFF')
         and b."EventDateTime" <= {now}) as cleared, y."AlarmSeverityCode" as severity
from ksx."Alarm" a left join ext."AlarmExt" y using ("AlarmID")
where {' and '.join(cond)} and a."AlarmID" like '%-ON'{f" and y.{chr(34)}AlarmSeverityCode{chr(34)} = {_lit(str(severity).upper())}" if severity else ""}"""
    if open_only:
        sql = f"select * from ({sql}) z where cleared is null"
    rows = _rows(ctx, sql + " order by 4")
    prov = {"store": "원장 Alarm(발생 -ON · 해제 -OFF) ← MES 알람 이력(mes.tb_alarm, 장비 자동) — 등급 HIGH=고장 연동, MEDIUM·LOW=경보",
            "equipment": equipmentID, "errorCode": errorCode, "severity": severity,
            "as_of": as_of or ctx.as_of or "now", "open_only": bool(open_only)}
    if code_note:
        prov["errorCode_resolved"] = code_note
    if severity:
        # 등급으로 거른 경우 등급 조건 없이 본 건수를 함께 — 질문에 없는 등급 조건을 붙인 답을 모델이 스스로 고치게(결정 #71 F-6,
        # ⑥ 2026-12-15 gpt-oss Q-SC04-08: HIGH만 2건 → 정답 전 등급 111건). 규격·관리한계 도구의 other_limit과 같은 방식
        allsql = sql.replace(f" and y.{chr(34)}AlarmSeverityCode{chr(34)} = {_lit(str(severity).upper())}", "")
        by = _rows(ctx, f"select severity, count(*) as n from ({allsql}) z group by 1 order by 1")
        tot = sum(int(r["n"]) for r in by)
        if tot > len(rows):
            prov["all_severities"] = {str(r["severity"]): int(r["n"]) for r in by}
            prov["severity_note"] = (f"severity={str(severity).upper()}로 {len(rows)}건 — 등급 조건 없이는 {tot}건. "
                                     "질문에 등급 조건이 없으면 severity 없이 다시 부르거나 전 등급 건수로 답한다")
    if ignored:
        prov["ignored_equipmentID"] = f"{ignored}은(는) 설비 ID가 아님 — 오류 코드로만 조회"
    return result(rows, prov, ctx.scope.describe(), False)



def equipment_faults(ctx: Context, equipmentID: str | None = None, as_of: str | None = None, match_minutes: int = 10, **kw) -> dict:
    """장비 고장 — 두 원천을 함께(2026-12-03 컨설턴트 결정). 질문자가 어느 원천을 염두에 두었는지 드러나지 않으면 둘 다 보인다.
      등록 기준: 원장 EquipmentState DOWN ← MES 설비 상태 이력(stat_cd=3) — 현장이 장비를 정지(온라인·수동)한 뒤 등록한 고장 구간·원인
      알람 기준: 원장 Alarm 등급 HIGH ← MES 알람 이력(alm_lvl=H) — 장비가 자동으로 낸 고장 연동 알람
    같은 장비에서 정지 시작 ±match_minutes 안의 HIGH 알람을 짝짓는다. 알람 코드가 등록 코드와 같거나 그 하위(EQ-003 → EQ-003-01)면
    원인이 같고, 다르면 그 상황을 안내한다(일반적으로 비정상 — 따로 처리하지 않음). 한쪽에만 있으면 그대로 보인다."""
    from .ontology import code_labels
    now = _ts(as_of, "as_of") or ctx.sql_now()
    f, t = _ts(kw.get("from"), "from"), _ts(kw.get("to"), "to")
    gap = max(0, min(int(match_minutes), 240))
    if equipmentID and not _rows(ctx, f'select 1 as x from ksx."Equipment" where "EquipmentID" = {_lit(equipmentID)}'):
        vis = [r["EquipmentID"] for r in _rows(ctx, 'select "EquipmentID" from ksx."Equipment" order by 1')]
        raise ToolError("not_found", f"설비 {equipmentID}은(는) 없거나 {_limit(ctx)}", suggest=vis[:40])
    eq = f' and {{a}}."EquipmentID" = {_lit(equipmentID)}' if equipmentID else ""
    rng = (f" and {{t}} >= {f}" if f else "") + (f" and {{t}} < {t}" if t else "")
    sql = f"""
with reg as (
  select s."EquipmentID" as eqp, x."StateStartDateTime" as st, x."StateEndDateTime" as ed, s."ErrorCode" as code, s."ErrorMessage" as note,
         s."EquipmentControlMode" as ctrl, s."EquipmentOperationMode" as oper
  from ksx."EquipmentState" s join ext."EquipmentStateExt" x using ("EquipmentStateID")
  where s."EquipmentState" = 'DOWN' and x."StateStartDateTime" <= {now}{eq.format(a='s')}{rng.format(t='x."StateStartDateTime"')}),
alm as (
  select a."EquipmentID" as eqp, a."EventDateTime" as at, a."ErrorCode" as code, a."ErrorMessage" as msg
  from ksx."Alarm" a join ext."AlarmExt" y using ("AlarmID")
  where a."AlarmID" like '%-ON' and y."AlarmSeverityCode" = 'HIGH' and a."EventDateTime" <= {now}{eq.format(a='a')}{rng.format(t='a."EventDateTime"')}),
m as (
  select r.eqp, r.st, r.ed, r.code as reg_code, r.note, r.ctrl, r.oper, a.at, a.code as alm_code, a.msg
  from reg r left join lateral (select * from alm a where a.eqp = r.eqp and a.at between r.st - interval '{gap} minutes'
                                 and r.st + interval '{gap} minutes' order by abs(extract(epoch from a.at - r.st)) limit 1) a on true)
select * from (
select eqp as "EquipmentID", st as "등록_정지시작", ed as "등록_정지끝",
       round(extract(epoch from ed - st) / 60) as "등록_정지분", reg_code as "등록_원인코드", note as "등록_비고",
       ctrl as "제어모드", oper as "운전모드", at as "알람_발생", alm_code as "알람_원인코드", msg as "알람_메시지" from m
union all
select a.eqp, null, null, null, null, null, null, null, a.at, a.code, a.msg from alm a
where not exists (select 1 from m where m.eqp = a.eqp and m.at = a.at)) u
order by 1, coalesce(u."등록_정지시작", u."알람_발생")"""
    rows = _rows(ctx, sql)
    lab = code_labels(ctx).get("EquipmentErrorCode") or {}
    diff = 0
    for r in rows:
        rc, ac = r.get("등록_원인코드"), r.get("알람_원인코드")
        r["등록_원인"] = f"{rc} {lab.get(rc, '')}".strip() if rc else None
        r["알람_원인"] = f"{ac} {lab.get(ac, '')}".strip() if ac else None
        if rc and ac:
            same = ac == rc or ac.startswith(rc + "-")
            r["두_기록"] = "원인 같음" if same else \
                f"원인 코드가 다름 — 등록 원인({r['등록_원인']})과 알람 원인({r['알람_원인']})을 함께 안내"
            diff += 0 if same else 1
        else:
            r["두_기록"] = "알람 없음(등록만)" if rc or r.get("등록_정지시작") else "등록 없음(알람만)"
    prov = {"store": "원장 EquipmentState(DOWN) + Alarm(HIGH) — 같은 장비·정지 시작 ±%d분 짝짓기" % gap,
            "views": {"등록 기준": "EquipmentState DOWN ← MES 설비 상태 이력(mes.tb_eqp_stat, stat_cd=3) — 현장이 장비를 정지(온라인·수동)한 뒤 등록",
                      "알람 기준": "Alarm 등급 HIGH ← MES 알람 이력(mes.tb_alarm, alm_lvl=H) — 장비 자동 고장 연동 알람"},
            "summary": {"등록": sum(1 for r in rows if r.get("등록_정지시작")), "알람": sum(1 for r in rows if r.get("알람_발생")),
                        "원인_코드가_다름": diff},
            "equipment": equipmentID, "as_of": as_of or ctx.as_of or "now"}
    return result(rows, prov, ctx.scope.describe(), False)

TOOLS = {"trace_parameter_summary": trace_parameter_summary, "spec_out_windows": spec_out_windows,
         "alarm_history": alarm_history, "equipment_faults": equipment_faults}
