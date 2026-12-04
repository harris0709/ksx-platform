---
std_id: STD-IM-03
version: 1
title: 재고 실사·조정
level: 절차서
area: 재고
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.5.4
- K-IFRS 1002
nouns:
- InventoryCount
- Inventory
- WarehouseLocation
kpis:
- SC08
rules: []
params:
- name: count_cycle
  default: 월 1회
  unit: ''
  desc: 정기 실사 주기
- name: accuracy_target
  default: 98
  unit: '%'
  desc: 재고정확도 목표
- name: adjust_approval_pct
  default: 1
  unit: '%'
  desc: 책임자 승인이 필요한 조정 비율
required: 필수
---
# 재고 실사·조정

## 1. 목적·적용 범위

재고 기록과 실물을 맞추는 실사와 차이 조정의 절차를 정한다.

## 2. 용어·책임

장부 수량: 재고 시스템의 수량. 실사 수량: 현장에서 센 수량. 재고 조정: 차이를 장부에 반영하는 거래(증가·감소).

자재·물류 부서가 실사를 주관하고, 원가 부서는 조정 금액 검토를, 품질은 불량 재고 판정을 맡는다.

## 3. 절차

① {count_cycle} 정기 실사와, 차이가 잦은 품목의 순환 실사를 계획한다. ② 실사 중 입출고를 멈추거나 시점을 고정한다. ③ 장부 수량과 실사 수량을 비교한다. ④ 차이 원인을 조사하고 승인을 받아 조정한다.

## 4. 기준·판정

재고정확도 목표는 {accuracy_target}% 이상이다. 품목별 조정 금액이 재고 금액의 {adjust_approval_pct}%를 넘으면 원가·자재 책임자 승인을 받는다. 조정은 재고거래 유형(실사 조정 증가·감소)으로 구분해 기록한다.

## 5. 이상 시 조치

원인을 모르는 큰 차이는 출고·이동 기록 누락과 LOT 혼입을 조사하고, 반복되면 시정조치를 시작한다.

## 6. 기록과 데이터

표준 명사: 재고 실사(InventoryCount — 장부·실사 수량, 차이), 재고(Inventory), 창고(WarehouseLocation). 재고거래 유형은 표준 공통코드를 따른다.

## 7. 관련 KPI·규칙·문서

KPI: 재고정확도(SC08). 관련 문서: STD-IM-01 재고·LOT 수량 관리, STD-IM-04 재고 평가·장기 체화 재고, STD-CO-02 실제원가 집계.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
