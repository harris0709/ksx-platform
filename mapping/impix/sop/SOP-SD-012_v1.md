---
doc_id: SOP-SD-012
version: 1
status: 현행
title: 수주·납기 관리
effective: '2026-12-04'
owner: D300
standard: STD-SD-01
standard_version: 1
generated: sopkit
nouns:
- SalesOrder
- CustomerPartyMaster
- ProductRelease
- Delivery
links:
- Department:D300
- CustomerPartyMaster:C001
- CustomerPartyMaster:C002
- CustomerPartyMaster:C003
---
<!-- sopkit render: STD-SD-01 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 수주·납기 관리

## 1. 목적·적용 범위

고객 주문을 받아 검토·등록하고 약속한 납기에 납품하기까지의 절차를 정한다. 완성품·보수용 부품의 모든 수주에 적용한다.

## 2. 용어·책임

수주: 고객이 품목·수량·납기를 정해 요청한 주문(헤더와 라인). 요청 납기: 고객이 원하는 납품일. 납기이행: 요청 납기 안에 요청 수량을 납품한 것.

생산관리팀(D300, 영업 겸임)은 수주 접수·검토·등록과 고객 소통을 맡는다. 생산관리팀(D300)은 생산 가능성과 약속 납기를 회신한다. 생산관리팀(D300, 물류 겸임)은 출하와 납품 기록을 맡는다.

## 3. 절차

① 접수: 고객 주문(EDI·문서)을 받으면 품목·수량·납기·단가를 확인한다. ② 검토: 24시간 안에 재고·생산능력·자재 가용성을 확인해 약속 납기를 정한다. ③ 등록: 수주 헤더·라인을 ERP에 등록한다. ④ 진행 관리: 수주와 연결된 생산지시·실적을 추적한다. ⑤ 출하·납품: 출고와 납품 실적을 수주 라인에 반영하고 잔량을 관리한다.

## 4. 기준·판정

납기이행율 목표는 98% 이상이다. 수주 라인의 납품 수량 누계가 수주 수량 이상이면 완료로 닫는다. 납기 변경은 고객 합의 기록이 있을 때만 바꾼다.

## 5. 이상 시 조치

약속 납기를 지키지 못할 것으로 보이면 납기 리스크 대응(SOP-SC-009)을 시작하고 고객에게 미리 알린다. 품절·결품이 나면 원인을 기록하고 재발 방지를 시정조치로 관리한다.

## 6. 기록과 데이터

표준 명사: 수주 헤더·라인(SalesOrderHeader·SalesOrderLine — 요청 납기, 수주 수량), 고객(CustomerPartyMaster), 출고(ProductRelease — LOT별 출고 수량), 납품(Delivery — 헤더·라인). 원천: ERP 영업 모듈. 납품 누계는 납품 라인 합계로 계산하고 원천의 누계 칸을 그대로 쓰지 않는다.

## 7. 관련 KPI·규칙·문서

KPI: 납기이행율(CS01), 품절율(CS02), 결품율(CS03). 추론 규칙: R-010 영향 수주(LOT·생산실적 → 생산지시 → 수주). 관련 문서: SOP-SC-009 납기 리스크 대응, SOP-PP-016 생산계획·생산지시, SOP-IM-020 입출고·창고 관리.

## 8. IMPIX 적용

IMPIX 고객은 완성차·전장 1차 협력사 C001~C003이다. 수주는 ERP 수주 헤더·라인(tb_sd_so_h·tb_sd_so_d), 출하는 LOT 단위 출고(tb_sd_dlv)로 남는다. 수주 라인의 납품 누계 칸(dlv_qty)은 원장에 옮기지 않고 납품 라인 합계로 계산한다(S2 결정).
