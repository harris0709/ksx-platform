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


def _prov(ctx: Context, p: dict, extra: dict) -> dict:
    return {"store": "원장 TraceParameter·EquipmentParameter(시계열 저장소 대체, S9 D-4)", "parameter": p.get("ParameterID"),
            "equipment": p.get("EquipmentID"), "name": p.get("ParameterName"), "unit": p.get("UOMCode"),
            "spec": {"USL": p.get("USL"), "LSL": p.get("LSL")}, "control": {"UCL": p.get("UCL"), "LCL": p.get("LCL")}, **extra}


def trace_parameter_summary(ctx: Context, parameterID: str, **kw) -> dict:
    f, t = _ts(kw.get("from"), "from"), _ts(kw.get("to"), "to")
    p = _param(ctx, parameterID)        # 범위 밖 설비면 빈 사전(RLS) — 행 0으로 답한다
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


def spec_out_windows(ctx: Context, parameterID: str, limit: str = "spec", merge_gap_minutes: int = 60, **kw) -> dict:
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
    p = _param(ctx, parameterID)
    rows = _rows(ctx, sql)
    return result(rows, _prov(ctx, p, {"limit": limit, "merge_gap_minutes": gap,
                                       "inferred": "S7 R-020(스펙아웃 LOT)은 ksx-ontology에서 — 같은 구간의 LOT"}),
                  ctx.scope.describe(), False)


def alarm_history(ctx: Context, equipmentID: str, open_only: bool = False, as_of: str | None = None, **kw) -> dict:
    now = _ts(as_of, "as_of") or ctx.sql_now()
    f, t = _ts(kw.get("from"), "from"), _ts(kw.get("to"), "to")
    cond = [f'a."EquipmentID" = {_lit(equipmentID)}', f'a."EventDateTime" <= {now}'] + \
           ([f'a."EventDateTime" >= {f}'] if f else []) + ([f'a."EventDateTime" < {t}'] if t else [])
    sql = f"""
select a."AlarmID" as "alarmID", a."ErrorCode", a."EventDateTime",
       (select min(b."EventDateTime") from ksx."Alarm" b where b."AlarmID" = replace(a."AlarmID", '-ON', '-OFF')
         and b."EventDateTime" <= {now}) as cleared
from ksx."Alarm" a where {' and '.join(cond)} and a."AlarmID" like '%-ON'"""
    if open_only:
        sql = f"select * from ({sql}) z where cleared is null"
    rows = _rows(ctx, sql + " order by 3")
    return result(rows, {"store": "원장 Alarm(발생 -ON · 해제 -OFF)", "equipment": equipmentID, "as_of": as_of or ctx.as_of or "now",
                         "open_only": bool(open_only)}, ctx.scope.describe(), False)


TOOLS = {"trace_parameter_summary": trace_parameter_summary, "spec_out_windows": spec_out_windows,
         "alarm_history": alarm_history}
