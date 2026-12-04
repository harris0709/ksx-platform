---
std_id: STD-EQ-03
version: 1
title: 설비 기준정보·설비종합효율
level: 절차서
area: 설비
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.5.1.5
- TPM OEE
nouns:
- Equipment
- OperationEquipment
- EquipmentParameter
- EquipmentState
- OperationEnd
kpis:
- EQ01
- EQ02
- EQ03
- EQ06
- EQ07
- EQ08
rules: []
params:
- name: oee_target
  default: 85
  unit: '%'
  desc: OEE 목표
required: 필수
---
# 설비 기준정보·설비종합효율

## 1. 목적·적용 범위

설비 기준정보(설비·공정 배정·파라미터 규격)와 설비종합효율(OEE)의 계산 방법을 정한다.

## 2. 용어·책임

설비 기준정보: 설비 ID, 분류, 제조사, 취득일, 사용 여부, 공정 배정. 파라미터 규격: 규격 상·하한과 관리 한계. OEE = 시간가동율 × 성능가동율 × 양품율.

설비보전 부서가 기준정보를, 생산·품질 부서가 OEE 데이터를 제공한다.

## 3. 절차

① 설비를 등록할 때 분류·제조사·취득일과 공정 배정(사용 여부)을 기록한다. ② 공정 파라미터별 규격·관리 한계를 작업표준과 일치시켜 등록한다. ③ 매일 설비별 시간가동율·성능가동율·양품율로 OEE를 계산한다.

## 4. 기준·판정

OEE 목표는 {oee_target}% 이상이다. 시간가동율의 부하시간에서 대기(작업 없음)·계획보전·계획 비가동은 뺀다. 파라미터 규격은 현행 작업표준과 같아야 한다.

## 5. 이상 시 조치

기준정보가 실물·작업표준과 다르면 즉시 고치고, 그동안의 판정(스펙아웃 등)을 다시 확인한다.

## 6. 기록과 데이터

표준 명사: 설비(Equipment), 공정 설비 배정(OperationEquipment — 사용 여부), 설비 파라미터(EquipmentParameter — 규격·관리 한계), 설비 상태(EquipmentState), 공정완료(OperationEnd).

## 7. 관련 KPI·규칙·문서

KPI: 분당 생산성(EQ01), 설비 양품율(EQ02), 작업시간(EQ03), 시간가동율(EQ06), 성능가동율(EQ07), OEE(EQ08). 관련 문서: STD-EQ-01, STD-EQ-02, 공정별 작업표준(STD-WI).

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
