---
doc_id: SOP-MM-018
version: 1
status: 현행
title: 구매·발주
effective: '2026-12-04'
owner: D300
standard: STD-MM-01
standard_version: 1
generated: sopkit
nouns:
- PurchaseRequisition
- PurchaseOrder
- VendorPartyMaster
- BasePrice
- GoodsReceipt
links:
- Department:D300
- VendorPartyMaster:V001
- VendorPartyMaster:V003
---
<!-- sopkit render: STD-MM-01 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 구매·발주

## 1. 목적·적용 범위

구매 요청에서 발주, 공급사 납기 확인, 입고까지의 절차를 정한다. 원자재·부품·소모품 구매에 적용한다.

## 2. 용어·책임

구매 요청: 자재 소요(MRP)나 부서 요청으로 만든 구매 필요. 발주: 공급사에 보내는 주문(헤더·라인). 기준단가: 공급사·품목별 유효 단가.

생산관리팀(D300, 구매 겸임)이 발주와 공급사 관리를, SCM은 소요를, 품질은 수입검사(SOP-QA-008)를 맡는다.

## 3. 절차

① MRP 결과로 구매 요청을 만든다. ② 승인된 공급사와 유효 기준단가로 발주한다. ③ 공급사는 2일 안에 납기를 회신한다. ④ 입고 시 발주 라인과 대조해 입고를 등록하고 수입검사로 넘긴다. ⑤ 발주 잔량과 납기 지연을 매일 확인한다.

## 4. 기준·판정

발주는 승인된 공급사(공급사 평가 합격)와만 한다. 기준단가는 유효 기간 안의 단가만 쓰며 12개월마다 재검토한다.

## 5. 이상 시 조치

납기 지연은 공급망 리스크(SOP-SC-015)로 넘기고, 품질 문제는 시정조치요청(SOP-QA-008)을 발행한다.

## 6. 기록과 데이터

표준 명사: 구매 요청(PurchaseRequisition), 발주(PurchaseOrder — 헤더·라인), 공급사(VendorPartyMaster), 기준단가(BasePrice — 유효 기간), 입고(GoodsReceipt). 원천: ERP 구매 모듈. 구매는 사업장 공통으로 관리한다.

## 7. 관련 KPI·규칙·문서

KPI: 자재충족율(SC04). 관련 문서: SOP-SC-014 공급계획·MRP, SOP-QA-008 수입검사·공급사 품질, SOP-IM-020 입출고·창고 관리.
