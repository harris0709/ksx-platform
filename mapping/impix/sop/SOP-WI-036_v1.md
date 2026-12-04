---
doc_id: SOP-WI-036
version: 1
status: 현행
title: 최종검사·포장 작업표준
effective: '2026-12-04'
owner: D120
standard: STD-WI-FI
standard_version: 1
generated: sopkit
nouns:
- Operation
- Equipment
- ProductionPerformanceQuality
- ProductPacking
- Lot
links:
- Department:D120
- Operation:A300
- Operation:A400
- Equipment:VIS-01
- Equipment:PKG-01
---
<!-- sopkit render: STD-WI-FI v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 최종검사·포장 작업표준

## 1. 목적·적용 범위

완제품의 최종 외관·기능 검사와 포장 공정에 적용한다. 포장은 라우팅의 마지막 공정이며, 최종검사를 통과한 양품만 포장한다.

## 2. 용어·책임

최종검사: 출하 전 마지막 품질 판정. 포장 완공 양품: 생산량의 기준이 되는 마지막 공정 실적.

조립팀(D120) 작업자가 최종검사를, 조립팀(D120) 작업자가 포장·라벨을, 품질이 출하 판정을 맡는다.

## 3. 절차

① 최종검사(외관·기능·라벨)를 한다. ② 합격품을 고객 지정 포장 단위로 포장하고 포장 라벨에 품목·LOT·수량을 표시한다. ③ 라벨은 전수 확인한다. ④ 포장 완공 실적이 생산입고(ERP)로 넘어간다(SOP-PR-023).

## 4. 기준·판정

최종검사 불합격품은 포장하지 않는다. 포장 완공 양품이 현장 생산량의 기준이다. 보류 LOT은 포장·생산입고하지 않는다.

## 5. 이상 시 조치

라벨 오기가 발견되면 같은 포장 단위를 전수 재확인한다. 최종검사 불량이 몰리면 앞 공정에 알리고 부적합 처리를 시작한다.

## 6. 기록과 데이터

표준 명사: 공정(Operation), 설비(Equipment), 생산실적 품질(ProductionPerformanceQuality), 포장(ProductPacking), LOT(Lot).

## 7. 관련 KPI·규칙·문서

KPI: 공정 불량률(QM05), 생산실적(PR01). 관련 문서: SOP-PR-023 생산실적과 MES·ERP 연계, SOP-QA-006 부적합·보류 LOT, SOP-IM-020 입출고·창고.

## 8. IMPIX 적용

IMPIX 최종검사는 A300(비전검사기 VIS-01), 포장은 A400(포장기 PKG-01)이다. A400 포장 완공 양품이 현장 생산량과 ERP 생산입고(MES 연계)의 기준이다.
