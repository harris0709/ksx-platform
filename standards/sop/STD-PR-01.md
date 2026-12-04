---
std_id: STD-PR-01
version: 1
title: 생산실적과 MES·ERP 연계
level: 절차서
area: 생산
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.5.1
- IATF 16949 7.5.3
nouns:
- OperationStart
- OperationEnd
- ProductionPerformance
- ProductIncoming
- Routing
kpis:
- PR01
- SC03
rules: []
params:
- name: sync_cycle
  default: 실시간(완공 시)
  unit: ''
  desc: MES → ERP 생산입고 연계 주기
- name: recon_cycle
  default: 일 1회
  unit: ''
  desc: MES·ERP 실적 대사 주기
required: 필수
---
# 생산실적과 MES·ERP 연계

## 1. 목적·적용 범위

현장 시스템(MES)의 공정 실적과 재고·원가 시스템(ERP)의 생산입고를 어떻게 나눠 쓰고 서로 맞추는지 정한다.

## 2. 용어·책임

공정실적(MES): 공정별 착공·완공, 양품·불량 수량 — 현장관리용. 생산입고(ERP): 완성품을 창고에 넣은 기록 — 재고·원가 확정용. 출처 구분: 생산입고가 어디서 왔는지(MES 연계 / 수기 입력 / 시스템 도입 전 이력).

생산 부서가 공정실적을, 자재·원가 부서가 생산입고를, 정보시스템 부서가 연계를 맡는다.

## 3. 절차

① 마지막 공정(라우팅의 마지막 공정 표시) 완공 양품이 {sync_cycle} 인터페이스로 ERP 생산입고가 된다. ② 시스템 장애 등으로 수기 입고가 필요하면 사유·승인자를 남기고 출처를 '수기'로 표시한다. ③ {recon_cycle} 품목별로 MES 마지막 공정 완공 양품과 ERP 생산입고(MES 연계분)를 대사한다.

## 4. 기준·판정

생산 수량은 묻는 용도로 기준을 고른다: 현장 생산량("몇 개 만들었나")은 MES 마지막 공정 완공 양품, 재고·원가·마감 수량은 ERP 생산입고가 기준이고 다른 쪽은 함께 보인다. 두 실적은 맞아야 한다 — 대사는 MES 연계분과 하고, 수기 입력과 도입 전 이력은 차이의 원인으로 따로 밝힌다. 창고 입고 시점은 완공과 다를 수 있다.

## 5. 이상 시 조치

대사 차이가 나면 인터페이스 반영(입고 시점·누락)과 수기 입력을 확인한다. 수기 입력은 예외처리다 — 보류 LOT의 수기 입고처럼 다른 절차를 우회한 거래가 없는지 확인한다(STD-QA-02).

## 6. 기록과 데이터

표준 명사: 공정착공·완공(OperationStart·OperationEnd — 투입, 양품, 불량), 생산실적(ProductionPerformance), 생산입고(ProductIncoming — 출처 구분은 확장 속성), 라우팅(Routing — 마지막 공정 표시). 원천: MES 착·완공, ERP 생산입고.

## 7. 관련 KPI·규칙·문서

KPI: 공정별 생산실적(PR01), 생산계획준수율(SC03). 관련 문서: STD-PP-01 생산계획·생산지시, STD-IM-02 입출고·창고 관리, STD-CO-02 실제원가 집계.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
