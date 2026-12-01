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

from .core import Context, ToolError, db_error, ledger_rows, result

TS = re.compile(r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2})?)?$")


def _lit(v: str) -> str:
    return "'" + str(v).replace("'", "''") + "'"


def _ts(v: str | None, name: str) -> str | None:
    if v in (None, ""):
        return None
    if not TS.match(str(v)):
        raise ToolError("invalid_args", f"{name}: 날짜·시각 형식(YYYY-MM-DD 또는 YYYY-MM-DDTHH:MM)")
    return f"timestamp {_lit(str(v).replace('T', ' '))}"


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


def _need_param(ctx: Context, parameterID: str) -> dict:
    """파라미터가 (범위 안에서) 없으면 행 0 대신 오류 + 고를 수 있는 파라미터 ID.
    목록은 조회 계정·RLS로 보이는 것만이라 범위 밖 설비의 존재를 드러내지 않는다."""
    p = _param(ctx, parameterID)
    if p:
        return p
    vis = _rows(ctx, 'select "ParameterID", "ParameterName", "EquipmentID" from ksx."EquipmentParameter" order by 1')
    key = parameterID.upper().replace(" ", "")
    near = [r for r in vis if key in r["ParameterID"].upper() or r["EquipmentID"].upper() in key or key in (r["ParameterName"] or "").upper()]
    raise ToolError("not_found", f"파라미터 {parameterID}은(는) 없거나 {_limit(ctx)} — parameterID는 '설비ID_항목' 형식",
                    suggest=[f'{r["ParameterID"]} {r["ParameterName"] or ""}'.strip() for r in (near or vis)][:60])


def _prov(ctx: Context, p: dict, extra: dict) -> dict:
    return {"store": "원장 TraceParameter·EquipmentParameter(시계열 저장소 대체, S9 D-4)", "parameter": p.get("ParameterID"),
            "equipment": p.get("EquipmentID"), "name": p.get("ParameterName"), "unit": p.get("UOMCode"),
            "spec": {"USL": p.get("USL"), "LSL": p.get("LSL")}, "control": {"UCL": p.get("UCL"), "LCL": p.get("LCL")}, **extra}


def trace_parameter_summary(ctx: Context, parameterID: str, **kw) -> dict:
    f, t = _ts(kw.get("from"), "from"), _ts(kw.get("to"), "to")
    p = _need_param(ctx, parameterID)   # 범위 밖·없는 파라미터는 not_found(+ 범위 안 후보)
    cond = [f't."ParameterID" = {_lit(parameterID)}'] + ([f't."EventDateTime" >= {f}'] if f else []) + \
           ([f't."EventDateTime" < {t}'] if t else [])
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
    return result(rows, _prov(ctx, p, {"from": kw.get("from"), "to": kw.get("to")}), ctx.scope.describe(), False)


def spec_out_windows(ctx: Context, parameterID: str, limit: str = "spec", merge_gap_minutes: int = 60, with_lots: bool = False,
                     **kw) -> dict:
    if limit not in ("spec", "control"):
        raise ToolError("invalid_args", "limit은 spec(규격 USL·LSL) 또는 control(관리한계 UCL·LCL)")
    gap = max(1, min(int(merge_gap_minutes), 10080))
    f, t = _ts(kw.get("from"), "from"), _ts(kw.get("to"), "to")
    hi, lo = ('p."USL"', 'p."LSL"') if limit == "spec" else ('x."UCL"', 'x."LCL"')
    cond = [f't."ParameterID" = {_lit(parameterID)}', f'(t."ParameterValue" > {hi} or t."ParameterValue" < {lo})'] + \
           ([f't."EventDateTime" >= {f}'] if f else []) + ([f't."EventDateTime" < {t}'] if t else [])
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
    p = _need_param(ctx, parameterID)
    rows = _rows(ctx, sql)
    if with_lots:
        # 이탈 측정이 그 설비에서 LOT 가공(착공~완공) 중에 있었던 LOT — S7 R-020(스펙아웃 LOT)과 같은 판단
        lots = _rows(ctx, f"""
select s."LotID", s."OperationID", min(t."EventDateTime") as first_out, count(*) as n_out, round(max(t."ParameterValue"), 3) as max
from ksx."OperationStart" s join ksx."OperationEnd" e using ("LotID", "OperationID")
join ksx."TraceParameter" t on t."EquipmentID" = s."EquipmentID" and t."EventDateTime" between s."OperationStartTime" and e."OperationEndTime"
join ksx."EquipmentParameter" p on p."ParameterID" = t."ParameterID" left join ext."EquipmentParameterExt" x on x."ParameterID" = t."ParameterID"
where {' and '.join(cond)} group by 1, 2 order by 1""")
        return result(lots, _prov(ctx, p, {"limit": limit, "windows": rows[:20], "window_count": len(rows),
                                           "lots": "이탈 측정이 그 설비의 LOT 착공~완공 사이에 있던 LOT(S7 R-020과 같은 판단)"}),
                      ctx.scope.describe(), False)
    return result(rows, _prov(ctx, p, {"limit": limit, "merge_gap_minutes": gap,
                                       "inferred": "S7 R-020(스펙아웃 LOT)은 ksx-ontology에서 — 같은 구간의 LOT"}),
                  ctx.scope.describe(), False)


def alarm_history(ctx: Context, equipmentID: str | None = None, open_only: bool = False, as_of: str | None = None,
                  errorCode: str | None = None, **kw) -> dict:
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
    cond = ([f'a."EquipmentID" = {_lit(equipmentID)}'] if equipmentID else []) + \
           ([f'a."ErrorCode" = {_lit(errorCode)}'] if errorCode else []) + [f'a."EventDateTime" <= {now}'] + \
           ([f'a."EventDateTime" >= {f}'] if f else []) + ([f'a."EventDateTime" < {t}'] if t else [])
    sql = f"""
select a."AlarmID" as "alarmID", a."EquipmentID", a."ErrorCode", a."EventDateTime",
       (select min(b."EventDateTime") from ksx."Alarm" b where b."AlarmID" = replace(a."AlarmID", '-ON', '-OFF')
         and b."EventDateTime" <= {now}) as cleared
from ksx."Alarm" a where {' and '.join(cond)} and a."AlarmID" like '%-ON'"""
    if open_only:
        sql = f"select * from ({sql}) z where cleared is null"
    rows = _rows(ctx, sql + " order by 4")
    prov = {"store": "원장 Alarm(발생 -ON · 해제 -OFF)", "equipment": equipmentID, "errorCode": errorCode,
            "as_of": as_of or ctx.as_of or "now", "open_only": bool(open_only)}
    if ignored:
        prov["ignored_equipmentID"] = f"{ignored}은(는) 설비 ID가 아님 — 오류 코드로만 조회"
    if not rows and errorCode:
        # 원천 알람 코드(A101 등)는 원장에서 표준 코드(EQ-xxx)로 바뀌었다 — 범위 안 코드·메시지를 보여 고르게 한다
        prov["error_codes"] = [f'{r["ErrorCode"]} {r["msg"] or ""}'.strip() for r in _rows(ctx,
            'select distinct "ErrorCode", "ErrorMessage" as msg from ksx."Alarm" where "AlarmID" like \'%-ON\' order by 1, 2 limit 40')]
    return result(rows, prov, ctx.scope.describe(), False)


TOOLS = {"trace_parameter_summary": trace_parameter_summary, "spec_out_windows": spec_out_windows,
         "alarm_history": alarm_history}
