# ksxchat — S9 ④ 대화 서버(GraphRAG) · 최소 대화 화면 · 평가 실행기

결정: D-10 A(직접 구현), D-11 A(최소 대화 화면). 단계는 구현안내서 표 31·12.3·12.4.

```
브라우저 ─(Keycloak 로그인, PKCE)→ 대화 서버(:8090) ─ 토큰 검증(JWKS) → 클레임
   대화 서버 ─(세션마다, KSX_CLAIMS)→ MCP 서버 5개(ksxmcp, stdio) → 원장·Fuseki·AGE·Qdrant (범위는 저장소가 강제)
   대화 서버 ─(OpenAI 호환)→ GPU 서버 vLLM(SSH 터널 8000)
```

## 파이프라인 (`ksxchat/pipeline.py`)

| 단계 | 하는 일 |
|---|---|
| ① 해석 | 명사 후보(벡터 색인 noun_cards) + **데이터 사전**(어휘 일치: 명사·현장 용어(S1)·열 한글 이름·원천 코드(S2) → 관련 명사 3개의 원장 테이블·열(한글)·코드 값(표준 ← 원천)·연결 키, get_noun_card로 범위 안 값) + 기준 시각·사용자 범위를 시스템 지시에 |
| ② 도구 루프 | LLM이 도구 선택(전용 도구 우선 규칙, KPI 목록을 지시에) → 결과를 보고 다음 도구, 최대 6단계. 같은 호출 반복은 막고 같은 도구는 3번까지. 도구 없이 답하면 한 번 되돌림(범위 밖 거절은 예외) |
| ③ 근거 조합 | 도구 결과마다 [R번호], LLM에는 40행·6,000자 상한, 합계 24,000자 넘으면 오래된 결과부터 줄임(전체는 화면·기록) |
| ④ 답변 | 도구 호출 없는 턴이 답변 — 스트리밍(첫 글자 시각 측정). 한도에 닿거나 답이 비면 도구 없이 지금까지의 결과로 답하게 |
| ⑤ 검사 | 빈 답·도구 없이 답함·수치가 도구 결과(또는 질문)에 있는지·수치 문장에 근거 번호·결과 없이 단정 금지 → 실패 시 이유 붙여 1회 재생성 → 그래도 실패면 "확정하지 못함" |
| ⑥ 기록 | `out/chat/{날짜}.jsonl` — 질문·범위·도구 호출·검사·지연 |

## 실행 (PC, `infra/docker-compose`)

1. GPU 서버에 LLM 올리기(개발 24GB Pod): `bash infra/gpu/runpod/gpu.sh up <IP> <PORT>` → `bash infra/gpu/runpod/gpu.sh llm <IP> <PORT> gpt-oss-20b`
2. 새 창에서 터널(8082 임베딩 + 8000 LLM): `GPU_BIND=0.0.0.0 bash infra/gpu/runpod/gpu.sh tunnel <IP> <PORT>` → `bash infra/gpu/runpod/gpu.sh llmcheck`
3. Keycloak을 띄우고(`docker compose up -d keycloak`) 대화 서버: `docker compose --profile chat up -d --build chat` → http://localhost:8090 (dev-p1 · dev-p2 · dev-onto)
4. 평가(개발 세트): `docker compose --profile chat run --rm chat eval --set dev --limit 30` → `out/eval/*.md`
5. 모델 바꾸기: `gpu.sh llm … qwen3.5-9b` → `KSX_LLM_MODEL=qwen3.5-9b docker compose --profile chat up -d chat`
6. 끝나면 RunPod 콘솔에서 **Terminate**(30분 유휴면 스스로 멈춤)

명령줄 한 건: `docker compose --profile chat run --rm chat ask "10월 공정별 PPM은?" --plants P1`

## 실측 보완 기록

| 날짜 | 모델·세트 | 발견 | 보완 |
|---|---|---|---|
| 2026-12-01 | gpt-oss-20b(RTX 4090, 문맥 16k) · 개발 30 | 답 일치 3.6% · 도구 선택 53% · 인자 적합 48% · 격리 위반 0. 빈 답 6 · 문맥 초과 2 · 도구 없이 답 3(테이블·LOT 지어냄 1) · SQL 식별자 따옴표 누락으로 질문당 오류 4~6 · 시계열 ID 틀려 행 0 · 천 단위 U+202F·하이픈 U+2011 | 위 파이프라인 규칙 · SQL 식별자 자동 보정(`ledger.fix_idents`)과 오류에 실제 열 · 명사 카드에 원장 테이블·열 · SPARQL 접두어 보정 · 시계열 없는 ID는 not_found + 범위 안 후보 · 알람 `errorCode` · 채점기 문자 정규화·허용 도구(kpi_breakdown·get_struct·get_bom_tree) · vLLM 문맥 32k |
| 2026-12-01 | 같은 조건(문맥 32k) · 개발 30 | 답 일치 14.3% · 도구 선택 80% · 인자 적합 64% · 격리 위반 0 · 빈 답·문맥 초과 0. 남은 것: 코드 값 짐작(LotState 'H'·'WIP', 알람 A101 → 원장 EQ-003)으로 0행, 오류 한 번 뒤 바로 "데이터 없음", 행 수·합계 같은 계산값이 검사에 막힘, 근거 없는 원인·대안 서술, sql_query 3회 상한에 다단계 조회가 막힘 | 0행이면 조건 열의 실제 값(`filter_values`), 알람 0행이면 범위 안 코드·메시지, "데이터 없음" 전에 한 번 되돌림(오류·0행 후보·행이 있는데 인용 없음), 검사에 행 수·열 합계·평균·구성비·행 안의 합·차, sql_query는 상한 없이 결과 낸 호출만 셈, 이탈 구간 LOT(`spec_out_windows with_lots`), 원인·대안은 도구 결과에 있을 때만 |
| 2026-12-01 | (근본 원인 — 제조 컨설턴트 지적) | 'H'·'A101'·IntroductionDate·ParentItemID는 모델이 **원장 구조와 코드 대응을 모른 채** SQL을 짐작한 결과. S2 코드 매핑·S4 명사 카드·S1 업무 의미에 정보가 있는데 AI에 전달되지 않음 | ① 해석에 데이터 사전(`dictionary.py`) — 현장 용어·열 한글 이름·원천 코드로 명사를 찾아 원장 테이블·열(한글)·코드 값(표준 ← 원천)·연결 키를 답변 전에. get_noun_card에 `code_values`. 평가도 화면과 같은 해석 보조(벡터 후보)로. 위 줄의 되돌림·filter_values는 안전망으로 남김 |
| 2026-12-02 | (단계 추적 — 제조 컨설턴트 지적) | "DCM-02 고장의 원인 코드와 정지시간" — ① 해석에서 '고장'을 알람으로 읽어 알람 113건을 셈(정답: 설비상태 DOWN 4구간). S2 코드 대응표가 코드명을 버려 '고장'과 DOWN을 잇지 못함 | 사전의 코드 값에 온톨로지 코드 이름(S4 SKOS)과 원천 코드명(S1 추출): `DOWN 정지(고장) ← MES 3(고장)`. 코드 이름으로도 명사를 찾음. 지시 0번: 질문의 말이 코드 이름과 맞으면 그 명사 |
| 2026-12-02 | (단계 추적) | "MO261005001 LOT별 누적 양품" — Lot.ProducedQuantity(S2 명세: 현재 양품 잔량)에서 불량을 또 빼 틀린 양품을 냄. 표준 이름 '생산수량'만 전달된 것이 원인 | 사전에 S2 명세의 열 뜻(`[MES cur_qty: 현재 양품 잔량]`), 지시: 열 뜻은 사전을 따르고 열끼리 계산은 SQL로. 검사의 '한 행 안의 합·차' 인정은 되돌림(이 오류를 통과시킬 수 있었음) |
| 2026-12-03 | (단계 추적 — 제조 컨설턴트 지적) | "DCM-02 금형온도 상한 초과 알람 몇 번?" → alarm_history(errorCode=**A101**) 0행 → "한 번도 없음". 도구 설명 예시가 원천 코드 A101, 사전 표기 `EQ-003-01 … ← MES A101(금형온도 상한 초과)`의 원천 쪽이 질문 말과 글자 그대로 맞음. 같은 글자 A101이 표준 재고거래유형에서는 실사 조정(감소) — 원천 코드는 그룹마다 뜻이 다름 | 알람 도구가 원천·상위 코드를 그룹 안에서 표준 코드로(없는 코드 not_found, #33). 사전 표기를 `EQ-003-01 금형온도 상한 초과 [원천 MES ALM_CD A101(…)]`로 — 맨 앞이 조회 값, [원천 …]은 조회에 쓰지 않음. SQL 검사: 조건의 원천 코드를 **그 열의 코드 그룹 안에서** 찾아 표준 값을 알려 줌(재고 A101은 표준 값이라 통과) |
| 2026-12-03 | (근본 원인 점검 — 제조 컨설턴트) | 1-3 SQL 식별자: `fix_idents`는 우회(안전망) — 잘못 따옴표 친 이름("LotId")은 못 고치고, 원장 전체 이름 한 벌로 판단(테이블 무관), 별칭까지 고칠 수 있음, 효과 미측정. 원인은 표준 PascalCase 이름 + PostgreSQL 소문자 접기 | B안(컨설턴트 결정): 이름 해석 계층 `ledger.resolve_idents` — SQL 구조(FROM·JOIN 테이블, 테이블·열·CTE·부분 질의 별칭)를 읽어 **쓴 테이블의 열에서만** 대소문자 무시로 실제 표기로, 따옴표 친 틀린 표기도, 별칭·함수·문자열·주석은 그대로. 고친 목록은 provenance `identifiers_fixed`, 대화 지표 `ident_fixes`. 도구 계약 TC-LED-12 |
| 2026-12-03 | (근본 원인 점검 — 제조 컨설턴트) | 1-4 시계열 파라미터 ID: 도구가 원장 ID 하나(DCM-02_MOLD_TEMP)로만 받아 모델이 짐작해야 했음(not_found + 후보는 안전망). 이탈 구간 도구는 받은 글자로 SQL을 만든 뒤 확인 | 파라미터 이름 해석 `timeseries.resolve_param` — 정확한 ID, 표기 차이(dcm-02 mold temp), 설비 + 한글 항목 이름(DCM-02 금형온도)을 범위 안 파라미터로 정함. 여럿이면 invalid_args + 후보, 범위 밖 설비 ID면 not_found(다른 설비로 바꾸지 않음). 정한 뒤 SQL. provenance `parameter_resolved`. 도구 설명·지시: "설비 ID + 항목 이름 그대로". 도구 계약 TC-TS-08~11 |

## 측정 후보(D-2)

`python -m ksxchat models` — 키는 `infra/gpu/runpod/models.tsv`와 같다(vLLM 도구 호출 파서·8비트 설정 포함).
L40S(Ada)는 공식 블록 FP8 체크포인트(SM90+)를 못 쓰므로 16비트 원본 + vLLM 즉석 FP8(`--quantization fp8`).

## 평가 실행기 (`ksxchat/evalrun.py`)

| 지표 | 채점 | 기준(D-2·D-6) |
|---|---|---|
| 도구 선택 | 쓴 도구 ∩ 허용 도구 | ≥ 90% |
| 인자 적합 | 인자 JSON·스키마 오류 없는 호출 | ≥ 99% |
| 답 일치 | 정답 표 수치·키가 답변에 80% 이상 / 거부가 정답이면 거부 표현 | D-3 |
| 격리 | 다른 공장 값이 답변에 0 + 범위 밖이라고 밝힘 | 위반 0 |
| 지연 | 첫 글자·전체 p50·p95 | 첫 글자 p95 ≤ 2초(동시 10) |

의도 분류·한국어 품질(사람 평가)·동시 10명 부하는 ⑤에서. 홀드아웃은 `--set holdout --i-know`(⑤ 최종 한 번).

## 시험

| 시험 | 어디서 |
|---|---|
| `tests/coverage/test_ksxchat.py` — 답변 검사·토큰 검증·도구 이름·시스템 지시 | CI verify |
| `tests/chat/test_chat.py --full` — 모의 LLM + 실제 도구: KPI·범위·지어낸 수치 재생성·범위 밖 거부·없는 도구·정제 기록·계보·문서·HTTP(토큰·SSE·MCP stdio) | CI s3-load |
| 평가 실행기 동작(모의 LLM) | CI s3-load |
