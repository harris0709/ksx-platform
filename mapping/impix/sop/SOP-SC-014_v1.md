---
doc_id: SOP-SC-014
version: 1
status: 현행
title: 공급계획·자재소요계획(MRP)
effective: '2026-12-04'
owner: D300
standard: STD-SC-02
standard_version: 1
generated: sopkit
nouns:
- ProductionPlanning
- BOM
- AvailableInventory
- PurchaseOrder
- ItemMaster
links:
- Department:D300
---
<!-- sopkit render: STD-SC-02 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 공급계획·자재소요계획(MRP)

## 1. 목적·적용 범위

확정 판매계획과 생산계획으로 자재 소요량을 계산하고, 발주·생산 착수 전 자재 가용성을 점검하는 절차를 정한다.

## 2. 용어·책임

MRP: BOM 전개로 자재 소요량과 시점을 계산하는 것. 가용재고: 현재고 + 입고 예정 − 할당 − 격리. 안전재고: 수요·공급 변동에 대비한 최소 재고.

생산관리팀(D300)이 MRP를 실행하고, 구매는 발주를, 생산관리는 착수 전 자재 점검 결과를 확인한다.

## 3. 절차

① 생산계획을 BOM(SOP-PP-017)으로 전개해 자재 소요량을 계산한다(일 1회(06:00 착수 전 자재 점검 배치)). ② 가용재고와 비교해 부족 자재를 구매 요청한다. ③ 생산지시 착수 전 자재 가용성을 점검해 부족 수량을 기록한다. ④ 부족이 해소되지 않으면 착수 순서를 바꾸거나 대체 자재를 검토한다.

## 4. 기준·판정

자재 안전재고는 3일분, 자재충족율 목표는 98% 이상이다. 가용재고 계산에서 보류·불량 창고 재고는 뺀다.

## 5. 이상 시 조치

착수 시점에 부족이 생기면 구매에 긴급 조달을 요청하고, 납기 영향이 있으면 납기 리스크 대응(SOP-SC-009)으로 넘긴다. 반복 부족 자재는 안전재고와 발주 리드타임을 다시 정한다.

## 6. 기록과 데이터

표준 명사: 생산계획(ProductionPlanning), BOM(BOM), 가용재고 점검(AvailableInventory — 소요, 가용, 부족 수량), 발주(PurchaseOrder — 헤더·라인), 품목(ItemMaster — 리드타임). 원천: ERP 생산계획·자재 점검 배치.

## 7. 관련 KPI·규칙·문서

KPI: 자재충족율(SC04), 재고 보유일수(SC06). 관련 문서: SOP-SC-013 수요예측·판매계획, SOP-MM-018 구매·발주, SOP-IM-019 재고·LOT 수량 관리, SOP-SC-015 공급망 리스크·비상 계획.

## 8. IMPIX 적용

IMPIX는 제조오더 착수 전 06:00 배치가 자재 가용성을 점검한다(tb_pp_mat_chk — 소요, 가용, 부족 수량). 가용 = 전일 마감 재고 + 당일 오전 입고 − 격리분이다.
