---
doc_id: SOP-PP-017
version: 1
status: 현행
title: 품목·BOM·라우팅 관리
effective: '2026-12-04'
owner: D300
standard: STD-PP-02
standard_version: 1
generated: sopkit
nouns:
- ItemMaster
- BOM
- Routing
- Operation
- EngineeringChangeOrder
links:
- Department:D300
- ItemMaster:EWP-A100
- ItemMaster:EWP-B200
- ItemMaster:HSG-A100
- ItemMaster:HSG-B200
---
<!-- sopkit render: STD-PP-02 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 품목·BOM·라우팅 관리

## 1. 목적·적용 범위

품목 기준정보, BOM(자재 명세)과 라우팅(공정 순서·표준시간)을 등록·개정하는 절차를 정한다. 설계 변경이 생산에 정확히 반영되게 하는 것이 목적이다.

## 2. 용어·책임

BOM 판: 모품목의 자품목 구성(개정 번호, 시행일·종료일). 라우팅: 품목의 공정 순서, 작업장, 표준 작업시간, 마지막 공정 표시. 설계변경(ECO): BOM·라우팅을 바꾸는 승인 문서.

생산관리팀(D300, 기술 겸임)이 BOM·라우팅을 작성하고, 생산관리가 시행일을 정하며, 품질이 변경점 검증(SOP-PR-025)을 맡는다.

## 3. 절차

① 신규 품목은 품목 코드·단위·조달 구분·리드타임을 등록한다. ② BOM·라우팅 변경은 설계변경으로 요청·승인한다. ③ 새 판은 시행일을 정해 등록하고 이전 판은 종료일을 닫는다. ④ 판이 바뀌면 진행 중인 생산지시의 적용 판을 확인한다.

## 4. 기준·판정

BOM 판 적용은 시행일 기준으로 한다 — 기준일에 유효한 판만 전개한다. 판 사이에 추가·삭제된 자품목은 설계변경 기록으로 남긴다. 라우팅은 품목마다 마지막 공정을 하나 표시하며, 생산량 집계의 기준이 된다.

## 5. 이상 시 조치

판 적용 오류(구판 자재 투입 등)가 나면 해당 LOT을 보류하고 영향 범위를 추적한다(SOP-QA-006).

## 6. 기록과 데이터

표준 명사: 품목(ItemMaster), BOM(헤더·라인 — 개정 번호, 시행일), 라우팅(헤더·라인 — 공정 순서, 표준시간, 마지막 공정 표시), 공정(Operation), 설계변경(EngineeringChangeOrder). 원천: ERP 기준정보.

## 7. 관련 KPI·규칙·문서

추론 규칙: R-002 직접 자품목(기준일 유효 판), R-003 다단 BOM 전개. 관련 문서: SOP-PR-025 변경점(4M) 관리, SOP-PP-016 생산계획·생산지시, SOP-DM-035 기준정보·공통코드 관리.

## 8. IMPIX 적용

IMPIX 라우팅 마지막 공정: 완제품(EWP) 포장 A400, 하우징(HSG) 세척 P300. EWP-A100 BOM은 개정 1에서 2로 바뀌며 자품목 BOX-EWP·CON-3P가 추가되었다(ERP BOM 판, 시행일 기준).
