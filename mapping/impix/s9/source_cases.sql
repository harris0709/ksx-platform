-- 같은 현상을 두 원천이 기록하는 경우 — 실제 원장으로 차이 보기(2-3 ①, 컨설턴트 판단용, 2026-12-03)
-- PC: git show origin/s9-code-source-label:mapping/impix/s9/source_cases.sql | docker compose exec -T postgres psql -U postgres -d ksx
\pset footer off
\echo '== ① 생산량 — 10월 EWP 품목별: MES 최종 공정 완공 양품(OperationEnd ← mes.tb_trk_out) vs ERP 생산입고(ProductIncoming ← erp.tb_pp_rcpt)'
with fin as (
  select l."ItemID", max(o."OperationID") as op
  from ksx."OperationEnd" o join ksx."Lot" l on l."LotID" = o."LotID"
  where l."ItemID" like 'EWP%' group by 1),
mes as (
  select l."ItemID", sum(o."ProducedQuantity" - coalesce(o."DefectQuantity", 0)) as q   -- 양품 = 생산 − 불량(결정 #48)
  from ksx."OperationEnd" o join ksx."Lot" l on l."LotID" = o."LotID" join fin f on f."ItemID" = l."ItemID" and f.op = o."OperationID"
  where o."OperationEndTime" >= '2026-10-01' and o."OperationEndTime" < '2026-11-01' group by 1),
erp as (
  select "ItemID", sum("ItemUnitQuantity") as q from ksx."ProductIncoming"
  where "InventoryTransactionDate" >= '2026-10-01' and "InventoryTransactionDate" < '2026-11-01' and "ItemID" like 'EWP%' group by 1)
select coalesce(m."ItemID", e."ItemID") as "품목", f.op as "MES 최종공정", m.q as "MES 완공 양품", e.q as "ERP 생산입고",
       coalesce(m.q, 0) - coalesce(e.q, 0) as "차이"
from mes m full join erp e on e."ItemID" = m."ItemID" left join fin f on f."ItemID" = coalesce(m."ItemID", e."ItemID") order by 1;

\echo '== ② 재고 — LOT별: MES 양품수량(Lot.ProducedQuantity − DefectQuantity = mes.tb_lot.cur_qty) vs ERP LOT 재고(LotInventory ← erp.tb_mm_stock_lot)'
with e as (select "LotID", sum("InventoryQuantity") as q from ext."LotInventory" group by 1)
select count(*) as "양쪽에 있는 LOT", count(*) filter (where (l."ProducedQuantity" - coalesce(l."DefectQuantity", 0)) = e.q) as "같음",
       count(*) filter (where (l."ProducedQuantity" - coalesce(l."DefectQuantity", 0)) <> e.q) as "다름"
from ksx."Lot" l join e on e."LotID" = l."LotID" where l."ProducedQuantity" is not null;
with e as (select "LotID", sum("InventoryQuantity") as q from ext."LotInventory" group by 1)
select l."LotID", l."ItemID", (l."ProducedQuantity" - coalesce(l."DefectQuantity", 0)) as "MES 양품", e.q as "ERP LOT 재고", (l."ProducedQuantity" - coalesce(l."DefectQuantity", 0)) - e.q as "차이"
from ksx."Lot" l join e on e."LotID" = l."LotID" where (l."ProducedQuantity" - coalesce(l."DefectQuantity", 0)) <> e.q order by abs((l."ProducedQuantity" - coalesce(l."DefectQuantity", 0)) - e.q) desc limit 8;

\echo '== ③ 불량 — 공정별: MES 완공 불량 수량(OperationEnd.DefectQuantity ← tb_trk_out.ng_qty) vs MES 불량 유형별 수량 합(ProductionPerformanceQuality ← tb_qc_defect)'
with a as (select "OperationID", sum("DefectQuantity") as q from ksx."OperationEnd" group by 1),
b as (select "OperationID", sum("DefectTypeQuantity") as q from ksx."ProductionPerformanceQuality" group by 1)
select coalesce(a."OperationID", b."OperationID") as "공정", a.q as "완공 불량", b.q as "유형별 불량 합", coalesce(a.q, 0) - coalesce(b.q, 0) as "차이"
from a full join b on b."OperationID" = a."OperationID" order by 1;
