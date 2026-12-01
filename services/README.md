| 서비스 | 단계 | 내용 |
|---|---|---|
| ksxmcp | S9 ③ | MCP 도구 서버 5개(ksx-ontology·ledger·kpi·timeseries·docs) · 도구 17종 — 한 패키지, 서버 이름으로 골라 띄운다(README) |
| ksxchat | S9 ④ | 대화 서버(GraphRAG, D-10 직접 구현) + 최소 대화 화면(D-11) + 평가 실행기(README) |
| mcp-action | S10 | 조치 제안·승인 상태(Decision Engine과 함께, S9 D-4) |
| rule-runner | S7 | 추론 규칙 실행·추론 그래프 교체 |
| pg-sync | S8 | 지식 그래프 → 속성 그래프·벡터 동기화(지금은 `ksxkg sync` 배치, README) |
| decision-engine | S10 | 정책 평가·승인 라우팅 |
| bod-gateway | S10 | BOD 송수신·원장 |
