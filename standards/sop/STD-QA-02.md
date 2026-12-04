---
std_id: STD-QA-02
version: 1
title: 부적합·보류 LOT 처리
level: 절차서
area: 품질
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.7
- IATF 16949 8.7.1
nouns:
- Lot
- ProductionPerformanceQuality
- StockTransfer
- ProductionOrder
- SalesOrder
- ProductRelease
kpis:
- QM05
- PR04
rules:
- R-030
- R-031
- R-010
- R-020
- R-022
params:
- name: hold_warehouse
  default: 불량·보류창고
  unit: ''
  desc: 보류 재고 격리 창고
- name: mrb_days
  default: 3
  unit: 일
  desc: 판정 회의 기한
- name: risk_due_days
  default: 7
  unit: 일
  desc: 납기 리스크 통보 대상 납기 범위
required: 필수
---
# 부적합·보류 LOT 처리

## 1. 목적·적용 범위

부적합이 의심되거나 확인된 LOT을 격리하고, 판정(특채·재작업·폐기)과 영향 범위 확인을 하는 절차를 정한다.

## 2. 용어·책임

보류: 판정 전까지 사용·출하를 막은 LOT 상태. 특채: 조건부 사용·출하(고객 승인 필요). MRB: 부적합 판정 회의.

품질 부서가 보류 등록과 판정을 주관하고, 자재·물류는 격리를, 생산관리는 영향 수주 확인을 맡는다.

## 3. 절차

① 부적합 LOT의 상태를 보류로 바꾸고 사유(불량 유형, 발견 공정)를 기록한다. ② 보류 LOT을 {hold_warehouse}로 옮긴다. ③ 보류 LOT이 걸린 생산지시와 수주·고객을 확인하고, 납기가 {risk_due_days}일 안인 수주는 납기 리스크로 통보한다. ④ {mrb_days}일 안에 MRB에서 특채·재작업·폐기를 정한다.

## 4. 기준·판정

보류 LOT은 판정이 끝날 때까지 생산입고·출하·다음 공정 투입을 하지 않는다 — 수기 거래로도 우회하지 않는다. 특채 출하는 고객 승인 문서가 있어야 하며, 특채 LOT은 출하 후 클레임 추적 대상으로 표시한다. 원재료·부품 LOT이 원인이면 같은 LOT을 투입한 다른 LOT도 보류한다.

## 5. 이상 시 조치

보류 LOT이 출하·입고된 것이 확인되면 고객에 통보해 선별을 요청하고, 거래 경위(수기 입력 등)를 조사해 시정조치를 시작한다.

## 6. 기록과 데이터

표준 명사: LOT(Lot — 상태: 보류), 생산실적 품질(ProductionPerformanceQuality), 재고 이동(StockTransfer), 생산지시(ProductionOrder), 수주(SalesOrder), 출고(ProductRelease). 추론 그래프에 보류 LOT 생산지시가 남는다.

## 7. 관련 KPI·규칙·문서

KPI: 공정 불량률(QM05), 공정별 불량금액(PR04). 추론 규칙: R-030 보류 LOT 생산지시, R-031 보류 LOT의 출하·수기 입고(위반 후보), R-010 영향 수주, R-020 스펙아웃 LOT, R-022 누설 불량 LOT 보류 대상. 관련 문서: STD-SC-03 납기 리스크 대응, STD-IM-02 입출고·창고, STD-QA-05 품질비용.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
