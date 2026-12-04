---
doc_id: SOP-EQ-034
version: 1
status: 현행
title: 설비 기준정보·설비종합효율
effective: '2026-12-04'
owner: D130
standard: STD-EQ-03
standard_version: 1
generated: sopkit
nouns:
- Equipment
- OperationEquipment
- EquipmentParameter
- EquipmentState
- OperationEnd
links:
- Department:D130
- Equipment:DCM-01
- Equipment:CNC-01
- Equipment:ASM-01
- Equipment:LKT-01
---
<!-- sopkit render: STD-EQ-03 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 설비 기준정보·설비종합효율

## 1. 목적·적용 범위

설비 기준정보(설비·공정 배정·파라미터 규격)와 설비종합효율(OEE)의 계산 방법을 정한다.

## 2. 용어·책임

설비 기준정보: 설비 ID, 분류, 제조사, 취득일, 사용 여부, 공정 배정. 파라미터 규격: 규격 상·하한과 관리 한계. OEE = 시간가동율 × 성능가동율 × 양품율.

설비보전팀(D130)이 기준정보를, 생산팀(D110·D120)과 품질경영팀(D200)이 OEE 데이터를 제공한다.

## 3. 절차

① 설비를 등록할 때 분류·제조사·취득일과 공정 배정(사용 여부)을 기록한다. ② 공정 파라미터별 규격·관리 한계를 작업표준과 일치시켜 등록한다. ③ 매일 설비별 시간가동율·성능가동율·양품율로 OEE를 계산한다.

## 4. 기준·판정

OEE 목표는 85% 이상이다. 시간가동율의 부하시간에서 대기(작업 없음)·계획보전·계획 비가동은 뺀다. 파라미터 규격은 현행 작업표준과 같아야 한다.

## 5. 이상 시 조치

기준정보가 실물·작업표준과 다르면 즉시 고치고, 그동안의 판정(스펙아웃 등)을 다시 확인한다.

## 6. 기록과 데이터

표준 명사: 설비(Equipment), 공정 설비 배정(OperationEquipment — 사용 여부), 설비 파라미터(EquipmentParameter — 규격·관리 한계), 설비 상태(EquipmentState), 공정완료(OperationEnd).

## 7. 관련 KPI·규칙·문서

KPI: 분당 생산성(EQ01), 설비 양품율(EQ02), 작업시간(EQ03), 시간가동율(EQ06), 성능가동율(EQ07), OEE(EQ08). 관련 문서: SOP-EQ-010, SOP-EQ-033, 공정별 작업표준(STD-WI).

## 8. IMPIX 적용

IMPIX 다이캐스팅기는 DCM-01~04(P100 배정), CNC는 CNC-01~06(P200)이다. 설비 기준정보의 도입일은 원장 '취득일(AcquisitionDate)'이다.
