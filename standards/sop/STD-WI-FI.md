---
std_id: STD-WI-FI
version: 1
title: 최종검사·포장 작업표준
level: 작업표준
area: 공정
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.6
- IATF 16949 8.5.4
nouns:
- Operation
- Equipment
- ProductionPerformanceQuality
- ProductPacking
- Lot
kpis:
- QM05
- PR01
rules: []
params:
- name: pack_unit
  default: 고객 지정 포장 단위
  unit: ''
  desc: 포장 단위
- name: label_check
  default: 전수
  unit: ''
  desc: 라벨 검사 방식
required: 해당 시
---
# 최종검사·포장 작업표준

## 1. 목적·적용 범위

완제품의 최종 외관·기능 검사와 포장 공정에 적용한다. 포장은 라우팅의 마지막 공정이며, 최종검사를 통과한 양품만 포장한다.

## 2. 용어·책임

최종검사: 출하 전 마지막 품질 판정. 포장 완공 양품: 생산량의 기준이 되는 마지막 공정 실적.

검사 작업자가 최종검사를, 포장 작업자가 포장·라벨을, 품질이 출하 판정을 맡는다.

## 3. 절차

① 최종검사(외관·기능·라벨)를 한다. ② 합격품을 {pack_unit}로 포장하고 포장 라벨에 품목·LOT·수량을 표시한다. ③ 라벨은 {label_check} 확인한다. ④ 포장 완공 실적이 생산입고(ERP)로 넘어간다(STD-PR-01).

## 4. 기준·판정

최종검사 불합격품은 포장하지 않는다. 포장 완공 양품이 현장 생산량의 기준이다. 보류 LOT은 포장·생산입고하지 않는다.

## 5. 이상 시 조치

라벨 오기가 발견되면 같은 포장 단위를 전수 재확인한다. 최종검사 불량이 몰리면 앞 공정에 알리고 부적합 처리를 시작한다.

## 6. 기록과 데이터

표준 명사: 공정(Operation), 설비(Equipment), 생산실적 품질(ProductionPerformanceQuality), 포장(ProductPacking), LOT(Lot).

## 7. 관련 KPI·규칙·문서

KPI: 공정 불량률(QM05), 생산실적(PR01). 관련 문서: STD-PR-01 생산실적과 MES·ERP 연계, STD-QA-02 부적합·보류 LOT, STD-IM-02 입출고·창고.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
