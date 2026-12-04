---
doc_id: SOP-QA-028
version: 1
status: 현행
title: 시정·예방조치(8D)
effective: '2026-12-04'
owner: D300
standard: STD-QA-04
standard_version: 1
generated: sopkit
nouns:
- CorrectiveActionRequest
- CorrectiveActionPlan
- CorrectiveActionResult
links:
- Department:D200
- Department:D210
---
<!-- sopkit render: STD-QA-04 v1 + IMPIX sop_values.yaml — 직접 고치지 말고 값 파일을 고친다 -->
# 시정·예방조치(8D)

## 1. 목적·적용 범위

고객 클레임·공정 불량·내부 심사 지적 등 문제의 원인을 찾아 재발을 막는 시정·예방조치 절차를 정한다.

## 2. 용어·책임

8D: 팀 구성, 문제 기술, 봉쇄, 근본 원인, 대책 선정, 대책 실행, 재발 방지, 종결의 8단계. 근본 원인: 발생 원인과 유출 원인.

품질경영팀(D200)이 주관하고 원인 부서가 대책을 실행한다.

## 3. 절차

① 문제를 접수해 담당 팀을 정한다. ② 24시간 안에 봉쇄 조치(선별·격리)를 한다. ③ 데이터(LOT 추적, 설비 파라미터, 알람·고장 이력)로 근본 원인을 찾는다. ④ 대책을 실행하고 표준 문서를 개정한다. ⑤ 3개월 동안 효과를 확인한 뒤 종결한다.

## 4. 기준·판정

시정조치는 30일 안에 종결을 목표로 한다. 원인과 대책은 데이터로 확인된 것만 적고, 추정은 추정이라고 표시한다. 대책은 해당 작업표준·절차서의 조항 개정으로 남긴다.

## 5. 이상 시 조치

같은 원인이 재발하면 이전 대책의 유효성을 다시 검증한다. 기한을 넘긴 시정조치는 경영 검토에 보고한다.

## 6. 기록과 데이터

표준 명사: 시정조치요청(CorrectiveActionRequest), 시정조치 계획(CorrectiveActionPlan), 시정조치 결과(CorrectiveActionResult). 원천: QMS.

## 7. 관련 KPI·규칙·문서

KPI: 고객 부적합 일정 준수율(QM02). 관련 문서: SOP-QA-007 고객 클레임, SOP-QA-008 수입검사·공급사 품질, SOP-QM-011 경영·품질 매뉴얼.
