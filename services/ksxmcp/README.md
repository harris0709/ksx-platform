# ksxmcp — S9 ③ MCP 도구 서버 (서버 5개 · 도구 17종)

구현안내서 12.2(표 30)·12.4, S9 결정 D-4(1차 서버 범위)·D-5(공장 단위 격리)·D-9(정제 기록 도구).
한 패키지에 서버 5개를 두고 이름으로 골라 띄운다. ksxkg(S5~S8)의 설정·접속 모듈을 함께 쓴다.

| 서버 | 도구 | 저장소 |
|---|---|---|
| ksx-ontology | get_noun_card · sparql_query · get_lot_genealogy · find_affected_orders · explain_inference · graph_path · find_inferred_events · ground_question(해석 단계 전용) | 명사 카드 · Fuseki(지식 그래프·추론) · AGE(속성 그래프) |
| ksx-ledger | sql_query · get_struct · get_bom_tree · get_cleansing_history | 원장(PostgreSQL, 조회 계정 + RLS) · S3 정제 기록 뷰 |
| ksx-kpi | get_kpi · kpi_breakdown | S1 KPI 산식 + 원장 데이터(`mapping/impix/s9/kpi_ledger.yaml`) |
| ksx-timeseries | trace_parameter_summary · spec_out_windows · alarm_history | 원장 TraceParameter·EquipmentParameter·Alarm(시계열 저장소 대체, D-4) |
| ksx-docs | search_docs · get_clause | Qdrant documents(현행 판만) |

## 공통 규칙

- 출력 `{rows, provenance, scope, truncated}`, 오류 `{error: {code, message}}` — 코드: `invalid_args` · `unknown_kpi` · `scope_denied` · `write_denied` · `not_found` · `unavailable`
- **범위는 인자로 받지 않는다.** 프로세스 하나 = 사용자 세션 하나. ④ 대화 서버가 Keycloak 토큰을 검증한 뒤 클레임을 `KSX_CLAIMS`로 넘겨 띄운다(없으면 기동 거부).
  클레임 → OPA `ksx.authz`와 같은 규칙(`OPA_URL`이 있으면 OPA에 묻는다) → 원장 RLS 세션 변수 · 허용 Named Graph · 속성 그래프 노드 범위 · 문서 사업장
- 생성 질의 검증(12.4): SQL — 한 문장 SELECT, 쓰기·세션 함수 거부, `ksx`·`ext`만, PostgreSQL 파서(EXPLAIN)로 구문·어휘(유사 이름 제안), LIMIT ≤ 1,000, 30초.
  SPARQL — SELECT·ASK·CONSTRUCT만, 갱신·SERVICE 거부, 직접 지정한 그래프가 허용 밖이면 거부, 데이터셋은 허용 그래프로 강제, T-Box 어휘(유사 이름 제안), LIMIT ≤ 1,000, 30초
- KPI는 산식을 만들지 않는다 — S1 KPI 정의서 산식 그대로(원장 데이터), 카탈로그에 없으면 `unknown_kpi`

## 실행 (PC, `infra/docker-compose`)

```bash
docker compose --profile tools build mcp
docker compose --profile tools run --rm mcp tools                 # 서버·도구 목록
docker compose --profile tools run --rm mcp kpi-check             # 원장 KPI vs S1 값 → mapping/impix/S9_KPI원장대조.md
docker compose --profile tools run --rm mcp contract              # 도구 계약 61건 → mapping/impix/S9_도구계약결과.md (Fuseki·AGE·Qdrant·임베딩 필요)
docker compose --profile tools run --rm mcp call ksx-kpi.get_kpi '{"kpi":"QM05","period":"2026-10"}' --plants P1
```

MCP 클라이언트(stdio) 설정 예 — 클레임은 클라이언트가 검증한 값을 넣는다:

```json
{"command": "docker", "args": ["compose", "-f", "infra/docker-compose/docker-compose.yml", "--profile", "tools", "run", "--rm", "-i",
  "-e", "KSX_CLAIMS={\"enterpriseId\":\"IMPIX\",\"siteId\":\"HQ\",\"plants\":[\"P1\"]}", "mcp", "serve", "ksx-ledger"]}
```

## 시험

| 시험 | 어디서 | 내용 |
|---|---|---|
| `tests/coverage/test_ksxmcp.py` | CI verify | 범위 규칙(OPA와 같음)·SQL/SPARQL 사전 거부·KPI 규칙·스키마 = 구현 = 계약 |
| `python -m ksxmcp kpi-check` | CI s3-load | 원장 KPI 35종 vs S1 값 — 다르면 사유(결정 카드·S3 정제) 필수 |
| `python -m ksxmcp contract` | CI s3-load | 도구 계약 61건(정답 = 조회 계정 + 세션 범위로 산출한 answers.json) |
| `tests/mcp/smoke_stdio.py` | CI s3-load | 서버 5개 stdio 기동·도구 목록·호출, 세션 함수 우회 거부, 클레임 없으면 기동 거부 |
