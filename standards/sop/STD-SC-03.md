---
std_id: STD-SC-03
version: 1
title: 납기 리스크 대응
level: 절차서
area: SCM
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.5.1
- SCOR Deliver
nouns:
- SalesOrder
- ProductionOrder
- ProductionPerformance
- Lot
kpis:
- CS01
- SC03
rules:
- R-100
- R-030
params:
- name: due_within_days
  default: 7
  unit: 일
  desc: 리스크 판단 대상 납기 범위
- name: min_defect_rate
  default: 2
  unit: '%'
  desc: 리스크로 보는 연결 생산실적 불량률
required: 필수
---
# 납기 리스크 대응

## 1. 목적·적용 범위

수주 납기를 지키지 못할 위험을 미리 찾아 대응하는 절차를 정한다. 판단 기준은 추론 규칙으로 자동 판정하고 현업이 조정한다.

## 2. 용어·책임

납기 리스크: 납기 안에 요청 수량을 납품하지 못할 가능성이 큰 수주 라인. 지연: 납기가 이미 지남. 임박: 납기가 남았으나 위험함.

SCM(생산관리) 부서가 판단·대응을 주관하고, 영업은 고객 통보를, 품질은 보류 LOT 판정을 맡는다.

## 3. 절차

① 매일 기준일에 납기가 {due_within_days}일 안인 수주 라인을 뽑는다. ② 연결된 생산실적의 불량률과 보류 LOT을 확인한다. ③ 리스크 수주는 대체 생산(다른 라인·잔업)과 재고 전용을 검토한다. ④ 대응이 불가능하면 영업이 고객과 납기 조정을 협의한다.

## 4. 기준·판정

납기가 {due_within_days}일 안이고 연결 생산실적의 불량률이 {min_defect_rate}%를 넘거나, 연결 생산지시에 보류 LOT이 있으면 납기 리스크로 본다. 기준 값은 현업이 조정하며 바꾸면 이 문서를 개정한다.

## 5. 이상 시 조치

긴급 납기(납기 단축 요청)는 생산지시 우선순위를 올려 다시 배정한다. 리스크가 지연으로 바뀌면 고객에 통보하고 원인을 시정조치로 관리한다.

## 6. 기록과 데이터

표준 명사: 수주 라인(SalesOrderLine — 요청 납기), 생산지시(ProductionOrder), 생산실적(ProductionPerformance — 양품·불량), LOT(Lot — 보류 상태). 판단 결과는 추론 그래프의 납기 리스크 이벤트로 남는다.

## 7. 관련 KPI·규칙·문서

KPI: 납기이행율(CS01), 생산계획준수율(SC03). 추론 규칙: R-100 납기 리스크(파라미터 due_within_days·min_defect_rate), R-030 보류 LOT 생산지시. 관련 문서: STD-SD-01 수주·납기 관리, STD-QA-02 부적합·보류 LOT 처리.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
