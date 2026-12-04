---
doc_id: SOP-EQ-010
version: 2
status: 현행
title: 설비 알람·고장 대응 절차
effective: 2026-12-04
owner: D130
standard: STD-EQ-01
standard_version: 1
nouns: [Alarm, EquipmentState, Equipment, TraceParameter, CommonCodeMaster]
links: [Department:D130, Department:D110, Department:D200, Equipment:DCM-02, Equipment:CNC-03, Equipment:LKT-01]
---
# 설비 알람·고장 대응 절차

## 1. 목적·적용 범위

IMPIX 1·2공장 모든 생산 설비의 알람과 고장(정지)에 대응하고 기록하는 절차를 정한다. 같은 고장을 MES 알람 이력과 설비 상태 이력 두 곳이 기록하므로, 기록 방법과 보는 방법을 함께 정한다(산업 표준 STD-EQ-01 적용, 제1판의 A/B/C 등급과 E·A 코드 표기를 원장 기준으로 고침).

## 2. 용어·책임

알람: 설비가 자동으로 낸 이상 신호(MES tb_alarm). 등급은 원천 H·M·L → 원장 HIGH(고장 연동)·MEDIUM·LOW(경보, 설비가 서지 않음). 알람 코드(A코드)는 정지 원인 코드의 하위 코드로 대응한다 — 예: A101 금형온도 상한 초과 → EQ-003-01(온도 이상 EQ-003의 하위).

고장(정지): 알람을 보고 설비를 세운 뒤(온라인 ONLINE·수동 LOCAL/MANUAL) 작업자가 등록한 정지 구간(MES tb_eqp_stat 상태 3 → DOWN). 정지 원인은 E코드 → 표준 EQ-001~007(예: E03 → EQ-003 온도 이상, E07 → EQ-007 공구 마모·파손).

생산 작업자(주조가공팀 D110·조립팀 D120)가 정지와 원인 등록을, 설비보전팀(D130)이 원인 확인·수리를, 품질경영팀(D200)이 알람 구간 LOT 판정을 맡는다.

## 3. 절차

① HIGH 알람이 나면 작업자는 설비를 정지하고 설비보전팀(D130)을 호출한다. ② 보전팀은 30분 안에 도착해 원인을 확인한다. ③ 작업자는 정지 구간과 원인 코드(EQ-00x)를 설비 상태 이력에 등록한다. ④ 수리 후 첫 생산품은 초품 검사를 받는다. ⑤ MEDIUM·LOW 경보는 기록하고 추세를 본다.

## 4. 기준·판정

고장 집계는 두 기준을 구분한다. 등록 기준: 설비 상태 이력의 DOWN 구간과 원인 코드(정지시간 포함). 알람 기준: HIGH 알람. 기준이 드러나지 않은 질문·보고는 둘을 함께 보이고(같은 설비·시작 ±10분으로 짝지음), 두 기록의 원인 코드가 다르면 비정상으로 단정하지 않고 그 상황을 안내한다. MEDIUM·LOW 경보는 고장으로 세지 않는다. 평균 수리 시간 목표는 60분 이하이다.

## 5. 이상 시 조치

같은 알람이 1시간에 1건 넘게 반복되면 예방 점검을 앞당긴다. 다이캐스팅기 금형온도 상한 초과(EQ-003-01)는 SOP-DC-001 제3판 3절을 따른다. 알람 구간에 생산한 LOT은 품질경영팀이 보류 여부를 판단한다(SOP-QA-006).

## 6. 기록과 데이터

원장: 알람(Alarm — ErrorCode, AlarmSeverityCode, 발생·해제), 설비 상태(EquipmentState — DOWN 구간, ErrorCode, 제어·운전 모드), 설비(Equipment), 파라미터 이력(TraceParameter), 공통코드(EquipmentErrorCode — EQ-00x와 하위 EQ-00x-yy). 원천: MES tb_alarm(ALM_CD·ALM_LVL), tb_eqp_stat(stat_cd, err_cd).

## 7. 관련 KPI·규칙·문서

KPI: MTBF(EQ04), MTTR(EQ05), 시간가동율(EQ06), OEE(EQ08). 추론 규칙: R-020 스펙아웃 LOT, R-021 스펙아웃 반복(SOP-DC-001 3절 — 1시간 안 3회 이상이면 설비보전팀 호출). 관련 문서: SOP-EQ-033 계획보전, SOP-DC-001 다이캐스팅 작업표준, SOP-MC-002 CNC 가공 작업표준, SOP-QA-006 부적합·보류 LOT.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2024-03-04 | 제정 |
| 2 | 2026-12-04 | 산업 표준 STD-EQ-01 적용. 알람 등급 HIGH·MEDIUM·LOW, 정지 원인 EQ 코드와 하위 알람 코드, 고장의 두 기준(등록·알람) — 제조 컨설턴트 결정(2026-12-02·03) 반영 |
