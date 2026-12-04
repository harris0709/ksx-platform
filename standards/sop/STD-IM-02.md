---
std_id: STD-IM-02
version: 1
title: 입출고·창고 관리
level: 절차서
area: 재고
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.5.4.1
- SCOR Deliver
nouns:
- GoodsReceipt
- GoodsIssue
- ProductIncoming
- ProductRelease
- StockTransfer
- WarehouseLocation
kpis:
- SC08
- CS01
rules:
- R-031
params:
- name: fifo_rule
  default: 선입선출
  unit: ''
  desc: 출고 순서 원칙
- name: hold_warehouse
  default: 불량·보류창고
  unit: ''
  desc: 보류·불량 재고 격리 창고
required: 필수
---
# 입출고·창고 관리

## 1. 목적·적용 범위

자재 입고·불출, 제품 생산입고·출하, 창고 간 이동의 절차를 정한다. 재고 기록이 실물과 맞고 보류 재고가 출하되지 않게 하는 것이 목적이다.

## 2. 용어·책임

자재 입고: 공급사 자재를 받는 것. 불출: 생산에 자재를 내주는 것. 생산입고: 완성품을 제품 창고에 넣는 것. 출하(출고): 고객에게 내보내는 것. 재고 이동: 창고 사이 이동.

자재·물류 부서가 입출고와 창고를 주관하고, 품질은 보류 재고 판정을, 생산은 생산입고 요청을 맡는다.

## 3. 절차

① 자재 입고는 발주·수입검사 합격과 대조해 등록한다. ② 생산 불출은 생산지시·LOT 기준으로 한다. ③ 생산입고는 현장 시스템의 완공 실적이 인터페이스로 넘어와 만들어진다(STD-PR-01). ④ 출하는 {fifo_rule}으로 하되 고객 지정 LOT이 있으면 따른다. ⑤ 보류·불량 재고는 {hold_warehouse}로 옮겨 격리한다.

## 4. 기준·판정

보류 LOT은 출하·다음 공정 투입을 막는다. 시스템을 거치지 않은 수기 입고·출하는 예외로 보고 사유·승인자를 기록한다.

## 5. 이상 시 조치

보류 LOT이 출하되었거나 수기 예외 거래가 확인되면 즉시 고객 영향을 확인하고(STD-QA-02), 거래를 되돌릴 수 없으면 특채·고객 승인 절차를 밟는다.

## 6. 기록과 데이터

표준 명사: 자재 입고(GoodsReceipt), 자재 불출(GoodsIssue), 생산입고(ProductIncoming — 출처 구분), 출고(ProductRelease), 재고 이동(StockTransfer), 창고(WarehouseLocation — 창고 유형). 원천: ERP 재고 모듈.

## 7. 관련 KPI·규칙·문서

KPI: 재고정확도(SC08), 납기이행율(CS01). 추론 규칙: R-031 보류 LOT의 출하·수기 입고. 관련 문서: STD-IM-01 재고·LOT 수량 관리, STD-QA-02 부적합·보류 LOT 처리, STD-PR-01 생산실적과 MES·ERP 연계.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
