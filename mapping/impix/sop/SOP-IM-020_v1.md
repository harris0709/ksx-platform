---
doc_id: SOP-IM-020
version: 1
status: 현행
title: 입출고·창고 관리
effective: '2026-12-04'
owner: D300
standard: STD-IM-02
standard_version: 1
generated: sopkit
nouns:
- GoodsReceipt
- GoodsIssue
- ProductIncoming
- ProductRelease
- StockTransfer
- WarehouseLocation
links:
- Department:D300
---
<!-- sopkit render: STD-IM-02 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 입출고·창고 관리

## 1. 목적·적용 범위

자재 입고·불출, 제품 생산입고·출하, 창고 간 이동의 절차를 정한다. 재고 기록이 실물과 맞고 보류 재고가 출하되지 않게 하는 것이 목적이다.

## 2. 용어·책임

자재 입고: 공급사 자재를 받는 것. 불출: 생산에 자재를 내주는 것. 생산입고: 완성품을 제품 창고에 넣는 것. 출하(출고): 고객에게 내보내는 것. 재고 이동: 창고 사이 이동.

생산관리팀(D300, 자재·물류 겸임)이 입출고와 창고를 주관하고, 품질은 보류 재고 판정을, 생산은 생산입고 요청을 맡는다.

## 3. 절차

① 자재 입고는 발주·수입검사 합격과 대조해 등록한다. ② 생산 불출은 생산지시·LOT 기준으로 한다. ③ 생산입고는 현장 시스템의 완공 실적이 인터페이스로 넘어와 만들어진다(SOP-PR-023). ④ 출하는 선입선출으로 하되 고객 지정 LOT이 있으면 따른다. ⑤ 보류·불량 재고는 불량·보류창고(W900)로 옮겨 격리한다.

## 4. 기준·판정

보류 LOT은 출하·다음 공정 투입을 막는다. 시스템을 거치지 않은 수기 입고·출하는 예외로 보고 사유·승인자를 기록한다.

## 5. 이상 시 조치

보류 LOT이 출하되었거나 수기 예외 거래가 확인되면 즉시 고객 영향을 확인하고(SOP-QA-006), 거래를 되돌릴 수 없으면 특채·고객 승인 절차를 밟는다.

## 6. 기록과 데이터

표준 명사: 자재 입고(GoodsReceipt), 자재 불출(GoodsIssue), 생산입고(ProductIncoming — 출처 구분), 출고(ProductRelease), 재고 이동(StockTransfer), 창고(WarehouseLocation — 창고 유형). 원천: ERP 재고 모듈.

## 7. 관련 KPI·규칙·문서

KPI: 재고정확도(SC08), 납기이행율(CS01). 추론 규칙: R-031 보류 LOT의 출하·수기 입고. 관련 문서: SOP-IM-019 재고·LOT 수량 관리, SOP-QA-006 부적합·보류 LOT 처리, SOP-PR-023 생산실적과 MES·ERP 연계.

## 8. IMPIX 적용

IMPIX 창고: W100 1공장 자재·반제품창고(P1), W200 2공장 부품창고, W300 제품창고, W900 불량·보류창고(P2). ERP 생산입고(tb_pp_rcpt)의 출처는 MES 연계·MES 도입 전 이력·수기 입력(예외)으로 구분한다(SOP-PR-023).
