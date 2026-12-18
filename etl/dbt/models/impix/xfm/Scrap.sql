-- ksxload gen 생성물 — 직접 수정 금지. 원본: mapping/impix/qms/Scrap.yaml
-- Scrap ← qms.qm_scrap (1:1)
select
    cast('IMPIX' as text) as "EnterpriseID",
    cast('HQ' as text) as "SiteID",
    cast(xfm.xref('plant', (s.plant_cd)::text) as text) as "PlantID",
    cast(s.scrap_no as text) as "ScrapID",
    cast(xfm.to_date8(s.scrap_dt) as date) as "ScrapDate",
    cast(s.proc_cd as text) as "OperationID",
    cast(xfm.upper_trim(s.item_cd) as text) as "ItemID",
    cast(s.lot_no as text) as "LotID",
    cast(xfm.code('DEFECT_CD:TYPE', (s.defect_cd)::text) as text) as "DefectTypeCode",
    cast(s.defect_cd as text) as "_src__DefectTypeCode",
    cast(xfm.code('DEFECT_CD', (s.defect_cd)::text) as text) as "DefectTypeDetailCode",
    cast(s.defect_cd as text) as "_src__DefectTypeDetailCode",
    cast(s.scrap_qty as numeric) as "ScrapQuantity",
    cast(s.unit_cost as numeric) as "ScrapUnitCostAmount",
    cast(s.scrap_amt as numeric) as "ScrapAmount",
    cast('KRW' as text) as "CurrencyCode"
from {{ source('stg', 'qms__qm_scrap') }} s
