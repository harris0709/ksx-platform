-- ksxload gen 생성물 — 직접 수정 금지. 원본: mapping/impix/erp/StandardCost_stage.yaml
-- StandardCost ← erp.tb_pp_rout_d (1:N(라우팅 공정 × 원가 월) — 공정 단계 누적 원가(S9 D-7))
select
    cast('IMPIX' as text) as "EnterpriseID",
    cast('HQ' as text) as "SiteID",
    cast(xfm.xref('plant', (h.plant_cd)::text) as text) as "PlantID",
    cast(concat(xfm.upper_trim(h.item_cd), '_', c.cost_ym, '_', p.proc_cd) as text) as "StandardCostID",
    cast(xfm.upper_trim(h.item_cd) as text) as "ItemID",
    cast(p.proc_cd as text) as "OperationID",
    cast(xfm.ym_first(c.cost_ym) as date) as "CostPeriodStartDate",
    cast(xfm.ym_last(c.cost_ym) as date) as "CostPeriodEndDate",
    cast(c.mat_cost as numeric) as "MaterialCostAmount",
    cast(round(c.lab_cost * sum(s.run_sec) over(partition by s.rout_cd, c.cost_ym order by s.oper_seq) / sum(s.run_sec) over(partition by s.rout_cd, c.cost_ym), 2) as numeric) as "LaborCostAmount",
    cast(round(c.ovh_cost * sum(s.run_sec) over(partition by s.rout_cd, c.cost_ym order by s.oper_seq) / sum(s.run_sec) over(partition by s.rout_cd, c.cost_ym), 2) as numeric) as "OverheadCostAmount",
    cast(round(c.mat_cost + (c.lab_cost + c.ovh_cost) * sum(s.run_sec) over(partition by s.rout_cd, c.cost_ym order by s.oper_seq) / sum(s.run_sec) over(partition by s.rout_cd, c.cost_ym), 2) as numeric) as "StandardCostAmount",
    cast(xfm.code('CURR', (c.curr_cd)::text) as text) as "CurrencyCode",
    cast(c.curr_cd as text) as "_src__CurrencyCode"
from {{ source('stg', 'erp__tb_pp_rout_d') }} s
left join {{ source('stg', 'erp__tb_pp_rout_h') }} h on s.rout_cd = h.rout_cd
left join {{ source('stg', 'erp__tb_co_std_cost') }} c on h.item_cd = c.item_cd
left join {{ source('stg', 'mes__tm_proc') }} p on s.wc_cd = p.erp_wc_cd
where (c.cost_ym is not null)
