---
std_id: STD-SC-01
version: 1
title: 수요예측·판매계획(S&OP)
level: 절차서
area: SCM
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- SCOR Plan
- IATF 16949 8.2.1
nouns:
- SalesPlan
- SalesOrder
- CustomerPartyMaster
- ItemMaster
kpis:
- SC01
- SC02
rules: []
params:
- name: horizon_months
  default: 3
  unit: 개월
  desc: 판매계획 기간
- name: forecast_target
  default: 90
  unit: '%'
  desc: 수요예측 정확도 목표
- name: plan_band
  default: 95~105
  unit: '%'
  desc: 판매계획준수율 허용 범위
required: 필수
---
# 수요예측·판매계획(S&OP)

## 1. 목적·적용 범위

고객 내시(소요 예시)와 수주 실적으로 수요를 예측하고, 영업·생산·구매가 합의한 판매계획(S&OP)을 세우는 절차를 정한다.

## 2. 용어·책임

수요예측: 품목·고객별 앞으로의 수요 수량. 판매계획: 합의된 월별 판매 수량(판). S&OP: 판매·운영 계획 합의 회의.

SCM 부서가 S&OP를 주관하고, 영업은 고객 내시·수주 전망을, 생산·구매는 능력과 자재 제약을 제시한다.

## 3. 절차

① 고객 내시와 수주 실적을 모은다. ② 품목·고객별 {horizon_months}개월 수요를 예측한다. ③ S&OP 회의에서 생산능력·재고 목표를 반영해 판매계획을 확정하고 판을 올린다. ④ 확정 판매계획을 생산계획(STD-PP-01)과 자재소요계획(STD-SC-02)의 입력으로 넘긴다. ⑤ 월말에 예측·계획 대비 실적을 평가한다.

## 4. 기준·판정

수요예측 정확도 목표는 {forecast_target}% 이상, 판매계획준수율은 {plan_band}% 범위다. 계획은 판(버전)으로 관리하고 확정 판만 실행 계획의 기준으로 쓴다.

## 5. 이상 시 조치

정확도가 목표를 2개월 연속 밑돌면 예측 방법과 고객 내시 반영을 다시 검토한다. 큰 수요 변동(±20% 이상)은 S&OP 임시 회의로 계획을 고친다.

## 6. 기록과 데이터

표준 명사: 판매계획(SalesPlan — 계획 연월, 판, 품목, 수량), 수주 라인(SalesOrderLine), 고객(CustomerPartyMaster), 품목(ItemMaster). 원천: ERP 판매계획. 판매계획은 사업장 공통으로 관리한다.

## 7. 관련 KPI·규칙·문서

KPI: 수요예측 정확도(SC01), 판매계획준수율(SC02). 관련 문서: STD-SC-02 공급계획·MRP, STD-PP-01 생산계획·생산지시, STD-SD-01 수주·납기 관리.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
