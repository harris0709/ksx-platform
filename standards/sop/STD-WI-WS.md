---
std_id: STD-WI-WS
version: 1
title: 세척·외관검사 작업표준
level: 작업표준
area: 공정
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.5.1.1
nouns:
- Operation
- Equipment
- ProductionPerformanceQuality
- TraceParameter
kpis:
- QM05
rules: []
params:
- name: wash_temp_spec
  default: 50~70
  unit: ℃
  desc: 세척수 온도 규격
- name: pore_limit
  default: 0.5
  unit: mm
  desc: 표면 기공 불합격 지름
required: 해당 시
---
# 세척·외관검사 작업표준

## 1. 목적·적용 범위

가공품의 절삭유·칩을 제거하고 외관을 검사하는 세척·외관 공정에 적용한다.

## 2. 용어·책임

세척수 온도·농도: 세척 품질을 정하는 조건. 외관 불량: 기공·찍힘·버(burr) 등.

세척 작업자가 조건과 외관 검사를, 품질이 판정을 맡는다.

## 3. 절차

① 세척수 온도·농도를 매일 측정하고 주 1회 교체한다. ② 외관을 전수 육안 검사한다. ③ 불합격품은 불량코드와 함께 기록하고 보류·불량 창고로 옮긴다.

## 4. 기준·판정

세척수 온도 규격 {wash_temp_spec}℃. 표면 기공은 지름 {pore_limit} mm 이상이면 불합격이다.

## 5. 이상 시 조치

세척수 온도가 하한 아래로 떨어지면 잔류 절삭유로 조립 실링 불량이 생길 수 있으므로 세척을 멈추고 조건을 회복한다.

## 6. 기록과 데이터

표준 명사: 공정(Operation), 설비(Equipment), 생산실적 품질(ProductionPerformanceQuality — 외관 불량코드), 파라미터 이력(TraceParameter — 세척수 온도).

## 7. 관련 KPI·규칙·문서

KPI: 공정 불량률(QM05). 관련 문서: STD-QA-01 공정검사·불량 기록, STD-WI-MC CNC 가공, STD-WI-AS 조립.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
