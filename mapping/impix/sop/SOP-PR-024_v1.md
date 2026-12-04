---
doc_id: SOP-PR-024
version: 1
status: 현행
title: LOT 식별·추적
effective: '2026-12-04'
owner: D300
standard: STD-PR-02
standard_version: 1
generated: sopkit
nouns:
- Lot
- ProductionPerformanceItem
- ProductionPerformance
- ProductionPerformanceEquipment
- ProductRelease
links:
- Department:D300
- Department:D110
- Department:D120
---
<!-- sopkit render: STD-PR-02 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# LOT 식별·추적

## 1. 목적·적용 범위

제품과 부품을 LOT 단위로 식별하고, 원자재부터 고객 출하까지 앞뒤로 추적할 수 있게 하는 절차를 정한다.

## 2. 용어·책임

LOT: 같은 조건에서 만든 생산 단위. 투입 LOT: 다음 공정·완제품에 들어간 LOT(예: 주조품 → 완제품). 역추적: 완제품 → 투입 LOT·설비·시점. 정추적: 원인 LOT → 그것이 들어간 완제품·고객.

주조가공팀(D110)·조립팀(D120)이 LOT 부여와 투입 기록을, 품질경영팀(D200)이 추적 실행을 맡는다.

## 3. 절차

① LOT 번호는 구분(H 하우징·E 완제품)·일자(YYMMDD)·라인·순번(예: H261003A1, E261003A1) 규칙으로 부여한다. ② 공정 착·완공과 설비를 LOT 단위로 기록한다. ③ 조립 공정은 투입 부품 LOT을 바코드로 읽어 생산실적 투입품목으로 남긴다. ④ 출하 시 LOT별 출고를 기록한다. ⑤ 문제 발생 시 4시간 안에 역추적·정추적을 마친다.

## 4. 기준·판정

모든 완제품 LOT은 투입 LOT(주요 부품)과 설비까지 역추적할 수 있어야 한다. LOT 계보는 생산실적 투입품목(투입 LOT ↔ 완제품 LOT 생산실적)으로 잇는다. 같은 LOT이 1:1로 이어지면 투입 대비 최종 양품으로 LOT 추적 수율을 계산할 수 있다(SOP-QA-027).

## 5. 이상 시 조치

추적이 끊기면(투입 기록 누락) 해당 기간 LOT을 보류하고 기록을 복구한다. 클레임·보류 LOT은 정추적으로 같은 원인의 다른 LOT을 찾는다.

## 6. 기록과 데이터

표준 명사: LOT(Lot), 생산실적 투입품목(ProductionPerformanceItem — 투입 LOT), 생산실적(ProductionPerformance — 완제품 LOT), 생산실적 설비(ProductionPerformanceEquipment), 출고(ProductRelease — LOT). 계보는 추론 그래프로 전개한다.

## 7. 관련 KPI·규칙·문서

KPI: 고객 부적합 건수(QM01). 추론 규칙: R-001 LOT 계보, R-005 LOT 설비, R-010 영향 수주. 관련 문서: SOP-QA-006 부적합·보류 LOT, SOP-QA-007 고객 클레임, SOP-QA-027 품질지표·수율.

## 8. IMPIX 적용

IMPIX 계보: 하우징 LOT(H…)은 조립 A100에서 완제품 LOT(E…)에 투입된다(MES tb_lot_link CONSUME → 생산실적 투입품목). 하우징 LOT 하나가 완제품 LOT 하나로 이어진다(1:1).
