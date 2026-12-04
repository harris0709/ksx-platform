---
doc_id: SOP-QA-006
version: 2
status: 현행
title: 부적합품·보류 LOT 처리 절차
effective: 2026-12-04
owner: D200
standard: STD-QA-02
standard_version: 1
nouns: [Lot, ProductionPerformanceQuality, StockTransfer, ProductionOrder, SalesOrder, ProductRelease, ProductIncoming]
links: [Department:D200, Department:D210, Department:D300, Operation:A400]
---
# 부적합품·보류 LOT 처리 절차

## 1. 목적·적용 범위

공정·출하 단계에서 부적합이 의심되거나 확인된 LOT을 격리하고, 판정(특채·재작업·폐기)과 영향 범위 확인을 빠르게 하기 위한 절차이다. IMPIX 1·2공장의 모든 LOT에 적용한다(산업 표준 STD-QA-02 적용).

## 2. 용어·책임

보류: 판정 전까지 사용·출하를 막은 LOT 상태 — MES 상태 H → 원장 LotState HOLD. 특채: 고객 승인을 받은 조건부 출하. MRB: 품질보증파트(D210)가 주관하는 판정 회의.

품질경영팀(D200)이 보류 등록을, 품질보증파트(D210)가 판정을, 생산관리팀(D300)이 격리 이동과 영향 수주 확인을 맡는다.

## 3. 절차

① 품질경영팀은 부적합 LOT의 상태를 보류(HOLD)로 바꾸고 사유(불량유형, 발견 공정)를 기록한다. ② 보류 LOT은 불량·보류창고(W900)로 옮긴다. ③ 보류 LOT이 걸린 생산지시와 수주라인·고객을 확인하고, 납기가 7일 안에 돌아오는 수주는 생산관리팀에 납기 리스크로 통보한다(SOP-SC-009). ④ 3일 안에 MRB에서 특채·재작업·폐기를 정한다.

## 4. 기준·판정

보류 LOT은 판정이 끝날 때까지 포장(A400)·ERP 생산입고·출하·다음 공정 투입을 하지 않는다. ERP 수기 입고(출처 MANUAL)나 수기 출하로 MES 보류를 우회하지 않는다. 특채 출하는 고객 승인 문서가 있어야 하며, 특채 LOT은 출하 후 고객 클레임 추적 대상으로 표시한다. 원재료·부품 LOT이 원인이면 같은 LOT을 투입한 다른 LOT도 추적해 보류한다.

## 5. 이상 시 조치

보류 LOT의 입고·출하가 확인되면 고객에 통보해 선별을 요청하고, 거래 경위를 조사해 시정조치를 시작한다. 사례: 2026-10-08 MES 보류 LOT E261003A1(EWP-A100)이 ERP에 수기 입고(PR261008SP1, 179개)된 뒤 같은 날 C001로 출하되었다 — 이 판에서 수기 우회 금지를 명시했다.

## 6. 기록과 데이터

원장: LOT(Lot — LotState HOLD), 생산실적 품질(ProductionPerformanceQuality), 재고 이동(StockTransfer), 생산지시(ProductionOrder), 수주(SalesOrder), 출고(ProductRelease — LOT), 생산입고(ProductIncoming — 출처 ProductIncomingOriginType). 원천: MES tb_lot(lot_stat), ERP tb_pp_rcpt(src), tb_sd_dlv.

## 7. 관련 KPI·규칙·문서

KPI: 공정 불량률(QM05), 공정별 불량금액(PR04). 추론 규칙: R-030 보류 LOT 생산지시, R-031 보류 LOT의 출하·수기 입고(이 문서 4절 위반 후보), R-020 스펙아웃 LOT, R-022 누설 불량 LOT 보류 대상. 관련 문서: SOP-SC-009 납기 리스크, SOP-IM-020 입출고·창고 관리, SOP-PR-023 생산실적과 MES·ERP 연계, SOP-QA-029 품질비용.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2024-03-04 | 제정 |
| 2 | 2026-12-04 | 산업 표준 STD-QA-02 적용. 보류 코드 HOLD, 보류 LOT의 수기 입고·출하 우회 금지(ERP 생산입고 출처 MANUAL 사례), 판정 기한 3일 |
