---
std_id: STD-IM-01
version: 1
title: 재고·LOT 수량 관리
level: 절차서
area: 재고
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.5.4
- IATF 16949 8.5.2
nouns:
- Inventory
- Lot
- ProductRelease
- ext:LotInventory
- WarehouseLocation
kpis:
- SC06
- SC07
- SC08
- PR02
rules: []
params:
- name: inventory_basis
  default: ERP LOT 재고
  unit: ''
  desc: 재고 질문의 기준 원천
- name: stock_days_fg
  default: 3
  unit: 일
  desc: 제품 재고 보유일수 목표
- name: stock_days_rm
  default: 5
  unit: 일
  desc: 자재 재고 보유일수 목표
required: 필수
---
# 재고·LOT 수량 관리

## 1. 목적·적용 범위

재고와 LOT 수량의 정의, 기준 원천, 시스템 간 대조 방법을 정한다. 같은 LOT의 수량을 현장 시스템(MES)과 재고 시스템(ERP)이 다르게 기록하므로, 묻는 것에 따라 어느 값을 쓸지 정하는 것이 목적이다.

## 2. 용어·책임

총생산량: LOT에 투입·생산한 전체 수량. 불량수량: 그중 불량으로 판정한 수량. 양품수량 = 총생산량 − 불량수량. 출고수량: 고객 출하·공정 이관 등으로 내보낸 수량. 양품 잔량 = 양품수량 − 출고수량. 재고: 창고에 실제로 남은 수량(재고 시스템 기준).

자재·물류 부서가 재고 기록과 대조를 주관하고, 생산은 LOT 실적을, 원가는 재고 금액을 맡는다.

## 3. 절차

① 생산 완료 LOT은 양품수량으로 제품 창고에 입고한다. ② 출고 시 LOT별 출고수량을 기록한다. ③ 매일 LOT별 양품 잔량(현장)과 재고 시스템의 LOT 재고를 대조한다. ④ 차이가 나면 출고 외 이동(폐기·이관·조정)과 반영 누락을 확인한다.

## 4. 기준·판정

질문·보고의 기준: "양품이 몇 개 나왔나"는 양품수량(현장), "현장 잔량·남은 양품"은 양품 잔량, "재고·출하 가능 수량·재고 금액"은 {inventory_basis}가 기준이다. 현장 시스템의 LOT 수량은 공정 실적으로만 갱신되고 출고가 빠지지 않을 수 있으므로 재고로 쓰지 않는다. 재고 보유일수 목표는 제품 {stock_days_fg}일, 자재 {stock_days_rm}일 이하이다.

## 5. 이상 시 조치

양품 잔량과 재고가 다르면 차이를 안내하고 원인을 찾는다. 원인이 확인되지 않은 차이는 재고 실사(STD-IM-03)로 확정한다.

## 6. 기록과 데이터

표준 명사: LOT(Lot — 총생산량, 불량수량, 현장 양품 수량), 출고(ProductRelease — LOT별 출고수량), 재고(Inventory — 품목 일별), LOT 재고(기업 확장 명사 — 창고·LOT별 현재고), 창고(WarehouseLocation). 원천: MES LOT, ERP 출고·재고.

## 7. 관련 KPI·규칙·문서

KPI: 재고 보유일수(SC06), 재고회전율(SC07), 재고정확도(SC08), 재공재고(PR02). 관련 문서: STD-IM-02 입출고·창고 관리, STD-IM-03 재고 실사·조정, STD-PR-01 생산실적과 MES·ERP 연계.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
