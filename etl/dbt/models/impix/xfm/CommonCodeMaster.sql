-- ksxload gen 생성물 — 직접 수정 금지. 원본: mapping/impix/s2/CommonCodeMaster.yaml
-- CommonCodeMaster ← s2.company_codes (1:1)
select
    cast('IMPIX' as text) as "EnterpriseID",
    cast('HQ' as text) as "SiteID",
    cast('HQ' as text) as "PlantID",
    cast(s.code_group as text) as "CommonCodeGroup",
    cast(s.company_code as text) as "CommonCodeID",
    cast(s.company_name as text) as "CommonCodeName",
    cast(s.parent_group as text) as "ParentCommonCodeGroup",
    cast(s.parent_code as text) as "ParentCommonCodeID",
    cast(xfm.int(s.seq) as integer) as "CommonCodeSequence",
    cast(xfm.yn(s.apply) as boolean) as "UseIndicator",
    cast(s.source as text) as "Note"
from {{ ref('company_codes') }} s
where (s.apply = 'Y')
