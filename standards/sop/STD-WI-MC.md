---
std_id: STD-WI-MC
version: 1
title: CNC 가공 작업표준
level: 작업표준
area: 공정
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.5.1.1
- IATF 16949 8.5.1.5
nouns:
- Operation
- Equipment
- OperationEquipment
- TraceParameter
kpis:
- QM05
- EQ08
rules: []
params:
- name: vib_spec
  default: 4.5
  unit: mm/s
  desc: 스핀들 진동 규격 상한
- name: vib_ctl
  default: 3.5
  unit: mm/s
  desc: 진동 관리 한계
- name: load_spec
  default: 85
  unit: '%'
  desc: 스핀들 부하 상한
- name: tool_life
  default: 엔드밀 3,000개
  unit: ''
  desc: 공구 교체 기준
required: 해당 시
---
# CNC 가공 작업표준

## 1. 목적·적용 범위

주조품을 머시닝센터로 가공하는 CNC 가공 공정에 적용한다. 공정 설비 배정에서 사용 중인 설비만 생산에 투입한다.

## 2. 용어·책임

진동·부하: 스핀들 상태를 나타내는 설비 파라미터. 공구 수명: 교체까지 가공할 수 있는 수량.

가공 작업자가 조건과 공구 교체를, 설비보전이 스핀들 이상을, 품질이 치수 판정을 맡는다.

## 3. 절차

① 첫 제품과 공구 교체 후 첫 제품은 3차원 측정기로 치수 검사한다. ② 주요 치수(실링면 평탄도, 보어 지름)는 전수 게이지 검사한다. ③ 공구는 {tool_life} 기준으로 교체한다.

## 4. 기준·판정

스핀들 진동 {vib_spec} mm/s 이하(관리 한계 {vib_ctl} mm/s), 스핀들 부하 {load_spec}% 이하. 치수 불량은 불량코드(치수 — 초과·미달)로 기록한다.

## 5. 이상 시 조치

진동이 관리 한계를 넘는 추세가 2시간 이상 이어지면 공구 마모를 의심하고 교체한다 — 방치하면 공구 마모·파손 고장으로 이어진다. 주조 기공이 가공면에 드러나면 주조 LOT을 확인해 주조 공정에 알린다.

## 6. 기록과 데이터

표준 명사: 공정(Operation), 설비(Equipment), 공정 설비 배정(OperationEquipment — 사용 여부), 파라미터 이력(TraceParameter — 진동·부하).

## 7. 관련 KPI·규칙·문서

KPI: 공정 불량률(QM05), OEE(EQ08). 관련 문서: STD-EQ-01 설비 알람·고장 대응, STD-QA-01 공정검사·불량 기록, STD-WI-DC 다이캐스팅.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
