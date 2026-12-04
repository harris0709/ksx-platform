---
std_id: STD-QA-03
version: 1
title: 품질지표·수율 관리
level: 절차서
area: 품질
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 9.1.1
- IATF 16949 9.1.3
nouns:
- OperationEnd
- OperationStart
- ProductionPerformanceItem
- ProductionPerformanceQuality
kpis:
- PR03
- QM05
- EQ02
rules:
- R-001
params:
- name: fpy_target
  default: 97
  unit: '%'
  desc: 직행률(FPY) 목표
- name: op_yield_target
  default: 99.5
  unit: '%'
  desc: 공정 양품율 목표
required: 필수
---
# 품질지표·수율 관리

## 1. 목적·적용 범위

공정 불량률, 양품율, 직행률, LOT 추적 수율의 정의와 계산·보고 방법을 정한다. 같은 '수율'이라도 계산 기준이 달라 혼동이 생기므로 질문의 뜻에 맞는 지표를 쓰게 한다.

## 2. 용어·책임

공정 양품율 = 공정 양품 ÷ (양품 + 불량). 직행률(FPY) = 공정 양품율의 곱 — 기간 공정 실적으로 계산한 추정치. LOT 추적 수율 = 최종 공정 양품 ÷ 첫 공정 투입 — 같은 LOT을 계보로 끝까지 따라간 실적치(최종 공정까지 끝난 LOT만). 공정 PPM = 불량 ÷ 처리수량 × 1,000,000.

품질 부서가 지표 정의와 보고를 주관한다.

## 3. 절차

① 매일 공정별 양품·불량으로 공정 양품율과 PPM을 계산한다. ② 월별로 직행률을 계산한다. ③ 완료 LOT은 LOT 추적 수율과 공정 단계별 누적 수율을 계산한다. ④ 투입 − 최종 양품 − 공정 불량 합계로 불량으로 기록되지 않은 손실을 확인한다.

## 4. 기준·판정

공정 양품율 목표 {op_yield_target}%, 직행률 목표 {fpy_target}%. '공정별 수율·양품율·직행률'은 공정 지표로, 'LOT이 최종 공정까지 가는 수율·투입 대비 최종 양품'은 LOT 추적 수율로 답한다. 뜻이 드러나지 않으면 둘을 함께 보이고 차이를 밝힌다.

## 5. 이상 시 조치

미기록 손실이 있으면 시료·이관·기록 누락을 조사한다. 지표가 목표를 벗어나면 원인 공정을 찾아 시정조치를 시작한다.

## 6. 기록과 데이터

표준 명사: 공정완료(OperationEnd — 양품·불량), 공정착공(OperationStart — 투입 수량), 생산실적 투입품목(ProductionPerformanceItem — 투입 LOT), 생산실적 품질(ProductionPerformanceQuality).

## 7. 관련 KPI·규칙·문서

KPI: 양품율·직행률(PR03), 공정 불량률(QM05), 설비 양품율(EQ02). 추론 규칙: R-001 LOT 계보. 관련 문서: STD-QA-01 공정검사·불량 기록, STD-PR-02 LOT 식별·추적.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
