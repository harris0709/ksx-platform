---
doc_id: SOP-CO-031
version: 1
status: 현행
title: 실제원가 집계·원가차이 분석
effective: '2026-12-04'
owner: D300
standard: STD-CO-02
standard_version: 1
generated: sopkit
nouns:
- ProductIncoming
- GoodsIssue
- ProductionPerformance
- StandardCost
links:
- Department:D300
---
<!-- sopkit render: STD-CO-02 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 실제원가 집계·원가차이 분석

## 1. 목적·적용 범위

월별 실제원가를 집계하고 표준원가와의 차이(가격·수량·능률)를 분석해 원인을 관리하는 절차를 정한다.

## 2. 용어·책임

실제원가: 실제로 투입된 재료·노무·경비. 원가차이 = 실제원가 − 표준원가 × 실제 생산량. 가격 차이(단가), 수량 차이(소요량), 능률 차이(작업시간)로 나눈다.

생산관리팀(D300, 원가 겸임)이 마감과 분석을, 생산팀(D110·D120)과 생산관리팀(D300)이 원인 설명을 맡는다.

## 3. 절차

① 월말에 생산입고(ERP, 재고·원가 확정 기준)와 자재 불출·작업시간을 마감한다. ② 품목별 실제원가를 계산한다. ③ 표준원가 대비 차이를 유형별로 나눈다. ④ 익월 5일까지 마감하고 차이 보고서를 낸다.

## 4. 기준·판정

원가 마감의 생산 수량은 ERP 생산입고가 기준이다(현장 공정실적과 대사가 끝난 값, SOP-PR-023). 품목별 원가차이가 3%를 넘으면 원인 설명을 받는다.

## 5. 이상 시 조치

원인 불명 차이가 반복되면 BOM·라우팅 표준시간·단가를 다시 검토하고 표준원가를 개정한다(SOP-CO-030).

## 6. 기록과 데이터

표준 명사: 생산입고(ProductIncoming), 자재 불출(GoodsIssue), 생산실적(ProductionPerformance — 작업시간), 표준원가(기업 확장 명사). 원천: ERP 원가·재고.

## 7. 관련 KPI·규칙·문서

KPI: 품질 비용(불량 실패비용, PR05), 품질비용(QM04). 관련 문서: SOP-CO-030 표준원가, SOP-PR-023 생산실적과 MES·ERP 연계, SOP-IM-022 재고 평가.
