---
std_id: STD-WI-LT
version: 1
title: 누설시험 표준
level: 작업표준
area: 공정
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.6.2
- IATF 16949 8.5.1.1
nouns:
- Operation
- Equipment
- ProductionPerformanceQuality
- Lot
- TraceParameter
kpis:
- QM05
rules:
- R-001
- R-022
params:
- name: test_pressure
  default: 190~210
  unit: kPa
  desc: 시험압력 규격
- name: leak_limit
  default: 2.0
  unit: cc/min
  desc: 누설량 합격 기준
- name: hold_rate
  default: 5
  unit: '%'
  desc: 조립 LOT 보류 기준 누설 불량률
required: 해당 시
---
# 누설시험 표준

## 1. 목적·적용 범위

조립 완제품 전수를 누설시험기로 시험하는 누설시험 공정에 적용한다.

## 2. 용어·책임

누설량: 시험압력에서 새는 양. 재시험: 불합격품의 1회 재시험.

시험 작업자가 시험과 기록을, 품질이 판정과 보류를 맡는다.

## 3. 절차

① 시험압력 {test_pressure} kPa에서 시험한다. 압력이 규격을 벗어난 시험은 무효로 하고 다시 시험한다. ② 불합격품은 1회에 한해 재시험한다. ③ 재시험도 불합격이면 누설 불량으로 확정해 기록한다.

## 4. 기준·판정

누설량 {leak_limit} cc/min 이하를 합격으로 한다. 같은 조립 LOT의 누설 불량률이 {hold_rate}%를 넘으면 해당 LOT 전체를 보류하고 품질 판정을 받는다.

## 5. 이상 시 조치

누설 불량이 몰리면 투입 하우징 LOT을 역추적해 주조 시점의 금형온도 스펙아웃과 기공 이력을 확인한다. 하우징 기공이 원인이면 같은 주조 LOT으로 만든 다른 조립 LOT도 보류한다.

## 6. 기록과 데이터

표준 명사: 공정(Operation), 설비(Equipment), 생산실적 품질(ProductionPerformanceQuality — 누설 불량코드), LOT(Lot), 파라미터 이력(TraceParameter — 누설량·시험압력).

## 7. 관련 KPI·규칙·문서

KPI: 공정 불량률(QM05). 추론 규칙: R-001 LOT 계보, R-022 누설 불량 LOT 보류 대상({hold_rate}% 초과). 관련 문서: STD-QA-02 부적합·보류 LOT, STD-WI-DC 다이캐스팅, STD-PR-02 LOT 식별·추적.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
