---
std_id: STD-SC-02
version: 1
title: 공급계획·자재소요계획(MRP)
level: 절차서
area: SCM
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- SCOR Plan·Source
- IATF 16949 8.4.1
nouns:
- ProductionPlanning
- BOM
- AvailableInventory
- PurchaseOrder
- ItemMaster
kpis:
- SC04
- SC06
rules: []
params:
- name: mrp_cycle
  default: 일 1회
  unit: ''
  desc: MRP 실행 주기
- name: safety_days
  default: 3
  unit: 일
  desc: 자재 안전재고 일수
- name: fill_target
  default: 98
  unit: '%'
  desc: 자재충족율 목표
required: 필수
---
# 공급계획·자재소요계획(MRP)

## 1. 목적·적용 범위

확정 판매계획과 생산계획으로 자재 소요량을 계산하고, 발주·생산 착수 전 자재 가용성을 점검하는 절차를 정한다.

## 2. 용어·책임

MRP: BOM 전개로 자재 소요량과 시점을 계산하는 것. 가용재고: 현재고 + 입고 예정 − 할당 − 격리. 안전재고: 수요·공급 변동에 대비한 최소 재고.

SCM 부서가 MRP를 실행하고, 구매는 발주를, 생산관리는 착수 전 자재 점검 결과를 확인한다.

## 3. 절차

① 생산계획을 BOM(STD-PP-02)으로 전개해 자재 소요량을 계산한다({mrp_cycle}). ② 가용재고와 비교해 부족 자재를 구매 요청한다. ③ 생산지시 착수 전 자재 가용성을 점검해 부족 수량을 기록한다. ④ 부족이 해소되지 않으면 착수 순서를 바꾸거나 대체 자재를 검토한다.

## 4. 기준·판정

자재 안전재고는 {safety_days}일분, 자재충족율 목표는 {fill_target}% 이상이다. 가용재고 계산에서 보류·불량 창고 재고는 뺀다.

## 5. 이상 시 조치

착수 시점에 부족이 생기면 구매에 긴급 조달을 요청하고, 납기 영향이 있으면 납기 리스크 대응(STD-SC-03)으로 넘긴다. 반복 부족 자재는 안전재고와 발주 리드타임을 다시 정한다.

## 6. 기록과 데이터

표준 명사: 생산계획(ProductionPlanning), BOM(BOM), 가용재고 점검(AvailableInventory — 소요, 가용, 부족 수량), 발주(PurchaseOrder — 헤더·라인), 품목(ItemMaster — 리드타임). 원천: ERP 생산계획·자재 점검 배치.

## 7. 관련 KPI·규칙·문서

KPI: 자재충족율(SC04), 재고 보유일수(SC06). 관련 문서: STD-SC-01 수요예측·판매계획, STD-MM-01 구매·발주, STD-IM-01 재고·LOT 수량 관리, STD-SC-04 공급망 리스크·비상 계획.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
