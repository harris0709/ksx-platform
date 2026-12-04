---
std_id: STD-WI-AS
version: 1
title: 조립 작업표준
level: 작업표준
area: 공정
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.5.1.1
- IATF 16949 8.5.2
nouns:
- Operation
- Equipment
- ProductionPerformanceItem
- Lot
- BOM
kpis:
- QM05
- PR01
rules:
- R-001
params:
- name: torque_spec
  default: 5.5~7.0
  unit: N·m
  desc: 체결토크 규격
- name: torque_ctl
  default: 5.8~6.7
  unit: N·m
  desc: 체결토크 관리 한계
required: 해당 시
---
# 조립 작업표준

## 1. 목적·적용 범위

가공·세척한 하우징과 부품을 조립해 완제품을 만드는 조립 공정에 적용한다.

## 2. 용어·책임

투입 부품 LOT: 조립에 들어간 하우징·임펠러·모터·PCB 등의 LOT. 체결토크: 볼트 조임 힘.

조립 작업자가 부품 LOT 기록과 체결을, 품질이 판정을 맡는다.

## 3. 절차

① BOM 현행 판의 자품목을 투입한다. ② 주요 부품은 투입할 때 부품 LOT을 바코드로 읽어 생산실적 투입품목으로 남긴다. ③ 조립 LOT 번호는 품목·일자·라인 순번으로 정한다. ④ 조립을 마친 제품은 누설시험으로 넘긴다.

## 4. 기준·판정

체결토크 규격 {torque_spec} N·m(관리 {torque_ctl} N·m). 토크 이상은 설비가 자동으로 불합격 처리하며, 연속 3회 이상이면 공구를 점검한다. 부품 LOT 기록이 없으면 다음 공정으로 넘기지 않는다.

## 5. 이상 시 조치

부품 LOT 기록이 빠진 것이 확인되면 해당 조립 LOT을 보류하고 투입 기록을 복구한다.

## 6. 기록과 데이터

표준 명사: 공정(Operation), 설비(Equipment), 생산실적 투입품목(ProductionPerformanceItem — 투입 LOT), LOT(Lot), BOM.

## 7. 관련 KPI·규칙·문서

KPI: 공정 불량률(QM05), 생산실적(PR01). 추론 규칙: R-001 LOT 계보. 관련 문서: STD-PR-02 LOT 식별·추적, STD-PP-02 BOM, STD-WI-LT 누설시험.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
