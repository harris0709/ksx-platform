---
std_id: STD-CO-02
version: 1
title: 실제원가 집계·원가차이 분석
level: 절차서
area: 원가
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- K-IFRS 1002
- 원가차이 분석 관행
nouns:
- ProductIncoming
- GoodsIssue
- ProductionPerformance
- ext:StandardCost
kpis:
- PR05
- QM04
rules: []
params:
- name: close_day
  default: 5
  unit: 일
  desc: 월 원가 마감 완료일(익월)
- name: variance_alert_pct
  default: 3
  unit: '%'
  desc: 원가차이 경보 기준
required: 필수
---
# 실제원가 집계·원가차이 분석

## 1. 목적·적용 범위

월별 실제원가를 집계하고 표준원가와의 차이(가격·수량·능률)를 분석해 원인을 관리하는 절차를 정한다.

## 2. 용어·책임

실제원가: 실제로 투입된 재료·노무·경비. 원가차이 = 실제원가 − 표준원가 × 실제 생산량. 가격 차이(단가), 수량 차이(소요량), 능률 차이(작업시간)로 나눈다.

원가 부서가 마감과 분석을, 생산·구매 부서가 원인 설명을 맡는다.

## 3. 절차

① 월말에 생산입고(ERP, 재고·원가 확정 기준)와 자재 불출·작업시간을 마감한다. ② 품목별 실제원가를 계산한다. ③ 표준원가 대비 차이를 유형별로 나눈다. ④ 익월 {close_day}일까지 마감하고 차이 보고서를 낸다.

## 4. 기준·판정

원가 마감의 생산 수량은 ERP 생산입고가 기준이다(현장 공정실적과 대사가 끝난 값, STD-PR-01). 품목별 원가차이가 {variance_alert_pct}%를 넘으면 원인 설명을 받는다.

## 5. 이상 시 조치

원인 불명 차이가 반복되면 BOM·라우팅 표준시간·단가를 다시 검토하고 표준원가를 개정한다(STD-CO-01).

## 6. 기록과 데이터

표준 명사: 생산입고(ProductIncoming), 자재 불출(GoodsIssue), 생산실적(ProductionPerformance — 작업시간), 표준원가(기업 확장 명사). 원천: ERP 원가·재고.

## 7. 관련 KPI·규칙·문서

KPI: 품질 비용(불량 실패비용, PR05), 품질비용(QM04). 관련 문서: STD-CO-01 표준원가, STD-PR-01 생산실적과 MES·ERP 연계, STD-IM-04 재고 평가.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
