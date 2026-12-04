---
std_id: STD-MM-02
version: 1
title: 수입검사·공급사 품질 관리
level: 절차서
area: 구매
industry: 자동차 부품 제조(주조·가공·전장 조립)
basis:
- IATF 16949 8.4.2.4
- IATF 16949 8.6.4
- KS Q ISO 2859-1
nouns:
- SupplierInspectionResult
- CorrectiveActionRequest
- CorrectiveActionResult
- VendorPartyMaster
- GoodsReceipt
kpis:
- QM08
- QM09
rules: []
params:
- name: aql
  default: 0.65
  unit: ''
  desc: 수입검사 AQL
- name: car_reply_days
  default: 14
  unit: 일
  desc: 공급사 시정조치 회신 기한
- name: tightened_lots
  default: 3
  unit: 회
  desc: 회신 뒤 강화 검사 입고 횟수
- name: iqc_ppm_target
  default: 1000
  unit: PPM
  desc: 수입검사 불량률 목표
required: 필수
---
# 수입검사·공급사 품질 관리

## 1. 목적·적용 범위

공급사에서 들어오는 자재·부품의 입고 검사와 공급사 품질 관리(시정조치요청, 평가) 절차를 정한다.

## 2. 용어·책임

수입검사: 입고 LOT의 합격 판정. AQL: 합격 품질 수준. 시정조치요청(CAR): 공급사에 원인과 대책을 요구하는 문서.

품질보증 부서가 수입검사와 CAR을 주관하고, 구매는 공급사 소통과 평가를 맡는다.

## 3. 절차

① 입고 LOT을 품목별 검사 항목(치수·외관·기능)으로 샘플링 검사한다(KS Q ISO 2859-1 보통검사 수준 II, AQL {aql}). ② 합격 LOT만 사용 가능 재고로 옮긴다. ③ 불합격 LOT은 반품 또는 선별 후 사용으로 처리하고 CAR을 발행한다. ④ 공급사 회신을 검토해 대책을 확인한다.

## 4. 기준·판정

공급사는 {car_reply_days}일 안에 원인과 대책을 회신해야 한다. 회신 뒤 다음 {tightened_lots}회 입고는 강화 검사를 한다. 수입검사 불량률 목표는 {iqc_ppm_target} PPM 이하이다. 수입검사 불량은 수입검사 전용 불량 유형으로 기록한다.

## 5. 이상 시 조치

같은 공급사·같은 불량이 반복되면 공급사 평가 등급을 낮추고 공급망 리스크(STD-SC-04)에 반영한다. 공정·고객 단계에서 공급사 부품 불량이 확인되면 같은 입고 LOT을 추적해 격리한다.

## 6. 기록과 데이터

표준 명사: 수입검사 결과(SupplierInspectionResult), 시정조치요청·결과(CorrectiveActionRequest·Result), 공급사(VendorPartyMaster), 입고(GoodsReceipt). 원천: QMS 수입검사·CAR.

## 7. 관련 KPI·규칙·문서

KPI: 협력업체 불량건수(QM08), 수입검사 불량률(QM09). 관련 문서: STD-MM-01 구매·발주, STD-QA-04 시정·예방조치, STD-SC-04 공급망 리스크.

## 개정 이력

| 판 | 일자 | 내용 |
|---|---|---|
| 1 | 2026-12-04 | 제정 — 산업 표준 SOP 체계 1차 |
