---
doc_id: SOP-PR-023
version: 1
status: 현행
title: 생산실적과 MES·ERP 연계
effective: '2026-12-04'
owner: D300
standard: STD-PR-01
standard_version: 1
generated: sopkit
nouns:
- OperationStart
- OperationEnd
- ProductionPerformance
- ProductIncoming
- Routing
links:
- Department:D300
- Department:D120
- Operation:A400
- Operation:P300
---
<!-- sopkit render: STD-PR-01 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 생산실적과 MES·ERP 연계

## 1. 목적·적용 범위

현장 시스템(MES)의 공정 실적과 재고·원가 시스템(ERP)의 생산입고를 어떻게 나눠 쓰고 서로 맞추는지 정한다.

## 2. 용어·책임

공정실적(MES): 공정별 착공·완공, 양품·불량 수량 — 현장관리용. 생산입고(ERP): 완성품을 창고에 넣은 기록 — 재고·원가 확정용. 출처 구분: 생산입고가 어디서 왔는지(MES 연계 / 수기 입력 / 시스템 도입 전 이력).

주조가공팀(D110)·조립팀(D120)이 공정실적을, 생산관리팀(D300, 자재·원가 겸임)이 생산입고를, 생산관리팀(D300)이 연계를 맡는다.

## 3. 절차

① 마지막 공정(라우팅의 마지막 공정 표시) 완공 양품이 포장(A400) 완공 시 인터페이스로 ERP 생산입고가 된다. ② 시스템 장애 등으로 수기 입고가 필요하면 사유·승인자를 남기고 출처를 '수기'로 표시한다. ③ 일 1회 품목별로 MES 마지막 공정 완공 양품과 ERP 생산입고(MES 연계분)를 대사한다.

## 4. 기준·판정

생산 수량은 묻는 용도로 기준을 고른다: 현장 생산량("몇 개 만들었나")은 MES 마지막 공정 완공 양품, 재고·원가·마감 수량은 ERP 생산입고가 기준이고 다른 쪽은 함께 보인다. 두 실적은 맞아야 한다 — 대사는 MES 연계분과 하고, 수기 입력과 도입 전 이력은 차이의 원인으로 따로 밝힌다. 창고 입고 시점은 완공과 다를 수 있다.

## 5. 이상 시 조치

대사 차이가 나면 인터페이스 반영(입고 시점·누락)과 수기 입력을 확인한다. 수기 입력은 예외처리다 — 보류 LOT의 수기 입고처럼 다른 절차를 우회한 거래가 없는지 확인한다(SOP-QA-006).

## 6. 기록과 데이터

표준 명사: 공정착공·완공(OperationStart·OperationEnd — 투입, 양품, 불량), 생산실적(ProductionPerformance), 생산입고(ProductIncoming — 출처 구분은 확장 속성), 라우팅(Routing — 마지막 공정 표시). 원천: MES 착·완공, ERP 생산입고.

## 7. 관련 KPI·규칙·문서

KPI: 공정별 생산실적(PR01), 생산계획준수율(SC03). 관련 문서: SOP-PP-016 생산계획·생산지시, SOP-IM-020 입출고·창고 관리, SOP-CO-031 실제원가 집계.

## 8. IMPIX 적용

IMPIX 마지막 공정: 완제품 포장 A400(최종검사 A300 뒤 양품을 포장), 하우징 세척 P300. ERP 생산입고(tb_pp_rcpt)는 MES 실적 인터페이스이며 출처 src를 원장 출처 유형으로 옮긴다: MES → MES(연계), HIST → LEGACY(MES 도입 전 이력), MAN → MANUAL(수기 입력, 예외처리) — 2026-12-04 컨설턴트 결정(S2 제외 판정 정정).

사례: 2026년 10월 EWP-A100 MES A400 완공 양품 5,630개 = ERP 생산입고 MES 연계분 5,630개, 차이 179개는 수기 입력 1건(PR261008SP1, 보류 LOT E261003A1 — SOP-QA-006 위반 사례). 9월 이전의 큰 차이는 MES 도입 전 이력이다.
