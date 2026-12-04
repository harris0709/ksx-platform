---
std_id: STD-MM-01
version: 1
title: 구매·발주
level: 절차서
area: 구매
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.4
- SCOR Source
nouns:
- PurchaseRequisition
- PurchaseOrder
- VendorPartyMaster
- BasePrice
- GoodsReceipt
kpis:
- SC04
rules: []
params:
- name: po_confirm_days
  default: 2
  unit: 일
  desc: 공급사 납기 회신 기한
- name: price_review_months
  default: 12
  unit: 개월
  desc: 단가 재검토 주기
required: 필수
---
# 구매·발주

## 1. 목적·적용 범위

구매 요청에서 발주, 공급사 납기 확인, 입고까지의 절차를 정한다. 원자재·부품·소모품 구매에 적용한다.

## 2. 용어·책임

구매 요청: 자재 소요(MRP)나 부서 요청으로 만든 구매 필요. 발주: 공급사에 보내는 주문(헤더·라인). 기준단가: 공급사·품목별 유효 단가.

구매 부서가 발주와 공급사 관리를, SCM은 소요를, 품질은 수입검사(STD-MM-02)를 맡는다.

## 3. 절차

① MRP 결과로 구매 요청을 만든다. ② 승인된 공급사와 유효 기준단가로 발주한다. ③ 공급사는 {po_confirm_days}일 안에 납기를 회신한다. ④ 입고 시 발주 라인과 대조해 입고를 등록하고 수입검사로 넘긴다. ⑤ 발주 잔량과 납기 지연을 매일 확인한다.

## 4. 기준·판정

발주는 승인된 공급사(공급사 평가 합격)와만 한다. 기준단가는 유효 기간 안의 단가만 쓰며 {price_review_months}개월마다 재검토한다.

## 5. 이상 시 조치

납기 지연은 공급망 리스크(STD-SC-04)로 넘기고, 품질 문제는 시정조치요청(STD-MM-02)을 발행한다.

## 6. 기록과 데이터

표준 명사: 구매 요청(PurchaseRequisition), 발주(PurchaseOrder — 헤더·라인), 공급사(VendorPartyMaster), 기준단가(BasePrice — 유효 기간), 입고(GoodsReceipt). 원천: ERP 구매 모듈. 구매는 사업장 공통으로 관리한다.

## 7. 관련 KPI·규칙·문서

KPI: 자재충족율(SC04). 관련 문서: STD-SC-02 공급계획·MRP, STD-MM-02 수입검사·공급사 품질, STD-IM-02 입출고·창고 관리.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
