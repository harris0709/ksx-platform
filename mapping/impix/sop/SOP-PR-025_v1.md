---
doc_id: SOP-PR-025
version: 1
status: 현행
title: 변경점(4M) 관리
effective: '2026-12-04'
owner: D300
standard: STD-PR-03
standard_version: 1
generated: sopkit
nouns:
- EngineeringChangeOrder
- Equipment
- Personnel
- ItemMaster
- Lot
links:
- Department:D200
- Department:D130
---
<!-- sopkit render: STD-PR-03 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 변경점(4M) 관리

## 1. 목적·적용 범위

사람(Man)·설비(Machine)·자재(Material)·방법(Method)이 바뀔 때 품질 영향을 확인하고 기록하는 절차를 정한다.

## 2. 용어·책임

4M 변경: 작업자 교체, 설비·금형 교체·수리, 자재·공급사 변경, 공법·조건 변경. 초품 검사: 변경 직후 첫 제품의 검사.

변경을 일으킨 부서가 신고하고, 품질경영팀(D200)이 검증을 주관하며, 고객 통보가 필요하면 영업이 맡는다.

## 3. 절차

① 변경 전에 변경 신고(내용·시점·영향 공정)를 등록한다. ② 변경 직후 초품 3개를 검사한다. ③ 변경 시점의 LOT을 표시해 추적할 수 있게 한다. ④ 고객 승인이 필요한 변경은 30일 전에 통보하고 승인 뒤 시행한다.

## 4. 기준·판정

초품 검사 합격 전에는 양산하지 않는다. 설비 수리·금형 교체 후 첫 생산 제품도 초품으로 본다.

## 5. 이상 시 조치

초품 불합격이면 변경을 되돌리거나 조건을 조정하고 다시 초품 검사를 한다. 변경 기록 없이 품질 문제가 나면 해당 기간 LOT을 보류하고 변경 여부를 조사한다.

## 6. 기록과 데이터

표준 명사: 설계변경(EngineeringChangeOrder), 설비(Equipment), 인력(Personnel), 품목(ItemMaster), LOT(Lot — 변경 시점 표시). 원천: QMS 변경 신고, MES 설비 이력.

## 7. 관련 KPI·규칙·문서

관련 문서: SOP-PP-017 품목·BOM·라우팅, SOP-EQ-010 설비 알람·고장 대응, SOP-QA-026 공정검사·불량 기록.
