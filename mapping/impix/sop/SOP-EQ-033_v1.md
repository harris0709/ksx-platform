---
doc_id: SOP-EQ-033
version: 1
status: 현행
title: 계획보전(PM)
effective: '2026-12-04'
owner: D130
standard: STD-EQ-02
standard_version: 1
generated: sopkit
nouns:
- EquipmentState
- Equipment
- WorkCalendar
links:
- Department:D130
- Equipment:DCM-01
- Equipment:DCM-02
- Equipment:CNC-03
- Equipment:LKT-01
---
<!-- sopkit render: STD-EQ-02 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 계획보전(PM)

## 1. 목적·적용 범위

설비 고장을 미리 막기 위한 계획보전의 주기·시간·기록 방법을 정한다.

## 2. 용어·책임

계획보전: 정해진 주기에 설비를 세우고 점검·교체하는 활동. 계획보전 구간은 설비 상태 '계획보전'으로 기록하며 고장(정지)과 구분한다. 부하시간: 가동 가능 시간에서 계획보전·계획 비가동을 뺀 시간.

설비보전팀(D130)이 계획·실시를 주관하고, 생산관리는 생산계획에 계획보전 시간을 반영한다.

## 3. 절차

① 설비별 점검 항목과 주기를 정한다. ② 계획보전은 매주 토요일 19:00에 1회 2시간을 기본으로 한다. ③ 실시 구간을 설비 상태 '계획보전'으로 기록한다. ④ 점검 결과와 교체 부품을 기록한다.

## 4. 기준·판정

계획보전 실시율 목표는 95% 이상이다. 계획보전 시간은 설비종합효율의 부하시간에서 뺀다 — 고장 정지 시간에 넣지 않는다.

## 5. 이상 시 조치

계획보전을 건너뛰면 다음 주기 안에 보충하고 사유를 기록한다. 같은 고장이 반복되면 점검 주기와 항목을 고친다.

## 6. 기록과 데이터

표준 명사: 설비 상태(EquipmentState — 상태 '계획보전', 시작·종료), 설비(Equipment), 작업 달력(WorkCalendar). 원천: MES 설비 상태.

## 7. 관련 KPI·규칙·문서

KPI: MTBF(EQ04), 시간가동율(EQ06), OEE(EQ08). 관련 문서: SOP-EQ-010 설비 알람·고장 대응, SOP-EQ-034 설비 기준정보·OEE.

## 8. IMPIX 적용

IMPIX 계획보전은 매주 토요일 19:00~21:00(2시간)에 하며, MES 설비 상태 4(계획보전) → 원장 EquipmentState PM으로 기록한다. 고장 정지(DOWN)와 섞지 않는다.
