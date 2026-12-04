---
std_id: STD-WI-DC
version: 1
title: 다이캐스팅 작업표준
level: 작업표준
area: 공정
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.5.1.1
- IATF 16949 8.5.1.3
nouns:
- Operation
- Equipment
- EquipmentParameter
- TraceParameter
- Alarm
- Lot
kpis:
- QM05
- EQ08
rules:
- R-020
- R-021
params:
- name: mold_temp_spec
  default: 180~240
  unit: ℃
  desc: 금형온도 규격
- name: mold_temp_ctl
  default: 192~228
  unit: ℃
  desc: 금형온도 관리 한계
- name: pressure_spec
  default: 600~900
  unit: bar
  desc: 사출압력 규격
- name: cycle_spec
  default: 40~60
  unit: 초
  desc: 사이클타임 규격
- name: specout_call
  default: 3
  unit: 회/시간
  desc: 보전 호출 기준 스펙아웃 횟수
required: 해당 시
---
# 다이캐스팅 작업표준

## 1. 목적·적용 범위

알루미늄 합금을 금형에 고압 주입해 주조품(하우징 등)을 만드는 다이캐스팅 공정에 적용한다.

## 2. 용어·책임

규격: 벗어나면 불합격인 한계. 관리 한계: 규격 안쪽의 조기 경보 한계. 스펙아웃: 파라미터가 규격을 벗어난 기록.

주조 작업자가 조건 유지와 기록을, 설비보전이 설비 이상을, 품질이 판정을 맡는다.

## 3. 절차

① 작업 전 금형 예열과 이형제 상태를 확인한다. ② 설비 파라미터(금형온도·사출압력·사이클타임)는 MES가 주기적으로 수집한다. ③ 주조 LOT은 설비·교대·일자 단위로 만들고 투입 원재료 LOT을 기록한다. ④ 교대마다 첫 제품을 외관 검사한다.

## 4. 기준·판정

금형온도 규격 {mold_temp_spec}℃(관리 {mold_temp_ctl}℃), 사출압력 규격 {pressure_spec} bar, 사이클타임 규격 {cycle_spec}초. 규격을 벗어난 값은 스펙아웃으로 판정해 기록한다.

## 5. 이상 시 조치

금형온도가 상한을 넘으면 즉시 사출을 멈추고 냉각수 유량과 온도조절기를 점검한다. 같은 설비에서 1시간 안에 스펙아웃이 {specout_call}회 이상이면 설비보전을 호출한다. 이상 구간에 주조한 LOT은 보류하고 기공 검사 후 품질 판정을 받는다 — 금형온도 상승은 기공을 만들어 조립 후 누설 불량으로 이어진다.

## 6. 기록과 데이터

표준 명사: 공정(Operation), 설비(Equipment), 설비 파라미터(EquipmentParameter — 규격), 파라미터 이력(TraceParameter — 측정값·판정), 알람(Alarm), LOT(Lot). 원천: MES 설비 파라미터·알람.

## 7. 관련 KPI·규칙·문서

KPI: 공정 불량률(QM05), OEE(EQ08). 추론 규칙: R-020 스펙아웃 LOT, R-021 스펙아웃 반복(1시간 안 {specout_call}회 → 보전 호출). 관련 문서: STD-EQ-01 설비 알람·고장 대응, STD-QA-02 부적합·보류 LOT, STD-WI-LT 누설시험.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
