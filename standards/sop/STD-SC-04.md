---
std_id: STD-SC-04
version: 1
title: 공급망 리스크·비상 계획
level: 절차서
area: SCM
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 6.1.2.3
- SCOR Source
nouns:
- VendorPartyMaster
- PurchaseOrder
- AvailableInventory
- ItemMaster
kpis:
- SC04
- QM08
rules: []
params:
- name: single_source_review_months
  default: 6
  unit: 개월
  desc: 단일 공급원 품목 재검토 주기
- name: late_po_days
  default: 3
  unit: 일
  desc: 공급 지연 경보 기준
required: 필수
---
# 공급망 리스크·비상 계획

## 1. 목적·적용 범위

공급사 납기 지연·품질 문제·단일 공급원·설비 고장 같은 공급망 위험을 평가하고, 생산과 납품을 이어 가기 위한 비상 계획을 정한다.

## 2. 용어·책임

단일 공급원: 공급사가 하나뿐인 자재. 비상 계획: 공급·생산 중단 시 대체 조달·대체 생산·고객 통보 방법.

SCM 부서가 위험 평가와 비상 계획을 주관하고, 구매는 공급사 대안을, 설비는 핵심 설비 대체 방법을 맡는다.

## 3. 절차

① 자재·공급사별 위험(단일 공급원, 리드타임, 품질 실적)을 평가해 등급을 매긴다. ② 높은 위험 자재는 대체 공급사나 안전재고를 정한다. ③ 발주 납기가 {late_po_days}일 넘게 늦으면 경보를 내고 대체 조달을 검토한다. ④ 비상 계획을 연 1회 훈련·점검한다.

## 4. 기준·판정

단일 공급원 품목은 {single_source_review_months}개월마다 대체 공급원 가능성을 다시 검토한다. 핵심 설비(대체 불가 공정)는 예비 부품과 외주 대체 방법을 문서로 둔다.

## 5. 이상 시 조치

공급 중단이 실제로 나면 가용재고로 버틸 수 있는 일수를 계산해 고객 영향을 판단하고, 납기 영향이 있으면 STD-SC-03으로 넘긴다.

## 6. 기록과 데이터

표준 명사: 공급사(VendorPartyMaster), 발주(PurchaseOrder — 헤더·라인, 납기), 가용재고 점검(AvailableInventory), 품목(ItemMaster — 조달 리드타임).

## 7. 관련 KPI·규칙·문서

KPI: 자재충족율(SC04), 협력업체 불량건수(QM08). 관련 문서: STD-MM-01 구매·발주, STD-MM-02 수입검사·공급사 품질, STD-SC-03 납기 리스크 대응.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
