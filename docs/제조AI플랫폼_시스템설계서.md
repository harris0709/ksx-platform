# 제조 AI 플랫폼 시스템 설계서

| 항목 | 내용 |
|---|---|
| 문서 | 제조 AI 플랫폼 시스템 설계서 v1.0 |
| 작성일 | 2026-12-26 |
| 작성 | 장홍관(제조 컨설턴트) · Claude |
| 대상 | 제조 AI 플랫폼(가칭 "제조 LLM 시스템·기업용 AI 에이전트 플랫폼") 전체 — 설치 패키지, 콘솔(화면·API), AI 에이전트, 도구, 작업 실행기, 음성 입력, 모니터링 |
| 근거 | `docs/제조AI플랫폼_설계안.md`(기획안, 결정 #123~#127) · `docs/제조컨설턴트_결정기록.md`(#123~#139) · S0~S9 실행가이드 · 저장소 코드(main) |
| 관계 | 설계안은 **범위·순서를 정한 기획 문서**, 이 설계서는 **구축 기준이 되는 시스템 설계**다. 둘이 다르면 이 설계서를 따르고, 바꿀 때는 결정 기록에 남긴다. |

**표기** — 각 절의 상태: **[구현]** main에 있고 PC에서 확인함 · **[1차]** 일부 구현, 남은 것 표시 · **[설계]** 아직 구현 전(이 문서가 기준).

---

## 1. 개요

### 1.1 목적

KS X 9101 표준 온톨로지로 정리한 제조 데이터(원장·지식 그래프·KPI·SOP 문서) 위에서, 현업은 **모니터링을 넘어 AI 추론으로 의사결정**하고, 관리자는 **S0~S9 구축 단계를 화면에서 실행·검증**하는 단일 제품을 만든다.

- 사용자: 자기 공장 범위 안에서 AI 에이전트에 묻고(글·음성), 근거(도구 결과·SOP 조항)를 확인하고, 지식·사건·품질·KPI·문서를 탐색한다.
- 관리자: 파이프라인(S3~S9)을 실행하고, 데이터 표준화(S1~S3)·온톨로지·규칙·문서 지식화·AI 평가를 화면에서 다룬다.
- 컨설턴트: 새 기업에 설치하고(설치 1개 = 기업 1개), 방법론 웹앱(후속)과 연결한다.

### 1.2 범위

| 포함 | 제외(별도 과제) |
|---|---|
| 설치 패키지(`install/`) · 콘솔(`services/platform`) · AI 에이전트(`services/ksxchat`) · MCP 도구(`services/ksxmcp`) · 작업 실행기(`services/worker`, P3) · 음성 입력(`services/stt`) · 통합 모니터링(P7) | **후속 과제(프론트엔드 단 후, #141)**: S10 의사결정 엔진·BOD(Action 연동) · S11 운영(CDC·야간 배치·운영 지표·압축 운영). 저장소의 `bod-gateway`·`decision-engine`·`mcp-action`·`pg-sync`·`rule-runner`는 이 설계서 범위 밖 |
| 데모 기업 IMPIX(원천 시뮬레이터) 전체 실행 | 방법론 웹시스템(이 플랫폼 완료 후, 같은 기술로) |
| 모의 LLM으로 전체 배관 시험, 실제 모델은 관리자가 켤 때만 | 온프레미스 LLM 정확도 개선(PB-005) |

### 1.3 설계 원칙

| ID | 원칙 | 적용 |
|---|---|---|
| G1 | **특정 기업에 특화하지 않는다** — 기업 값은 `mapping/<기업>/`·`extensions/<기업>/`에만 | 코드·화면에 기업명·코드 금지(시험 `test_g1_no_company_values`, ksxkg G1 래칫) |
| F8 | 기본 모델은 Claude, 소형 모델 판단 원칙은 설계 때 구분 | 지시문의 보조 층 `[[aux]]`(#116) |
| 범위 | **범위는 토큰에서만** — 화면·요청이 보낸 값으로 범위를 바꾸지 않는다 | 플랫폼·대화 서버·도구 모두 토큰 클레임(enterpriseId·siteId·plants) |
| 경로 하나 | 콘솔은 DB에 직접 붙지 않는다 — **조회는 MCP 도구를 사용자 토큰 범위로** | 원장 RLS·그래프 범위·벡터 필터가 화면에도 똑같이 걸림(S9 D-5) |
| 근거 | 숫자는 도구 결과에서만, 근거 번호 [R]를 붙이고 검사기가 확인 | ksxchat 검사(⑤), 막힌 답은 확정하지 않음 |
| 정해진 명령 | 관리자 실행은 **정해진 명령 목록만**(임의 명령·도커 소켓 금지) | 작업 실행기(9장) |
| 비밀값 | 키는 서버 `.env`에만, 화면·로그·커밋에 내지 않는다 | `.env` 커밋 금지, 키 입력은 클립보드 |
| 소스 제공 | 화면(React·TS)·API(Python) 모두 소스로, 개발 모드 제공 | 개발자 가이드 |

### 1.4 용어

| 용어 | 뜻 |
|---|---|
| 원장 | 표준 원장(PostgreSQL `ksx`·`ext` 스키마) — S3 적재 결과, RLS로 범위 격리 |
| 지식 그래프 | Fuseki의 사업장·공장별 Named Graph(S5 물질화) + 추론 그래프(S7) + 위반 표식(S6) |
| 속성 그래프 | Apache AGE(S8) — 탐색·계보용 |
| 벡터 색인 | Qdrant(S8) — 노드·명사 카드·문서 등, bge-m3 임베딩 |
| 범위(scope) | 기업 > 사업장 > 공장. 토큰 클레임 `enterpriseId`·`siteId`·`plants` |
| 도구 | MCP 도구(서버 5개 · 도구 26종) — AI 에이전트와 콘솔이 함께 씀 |
| 근거 [R번호] | 답에 쓴 도구 결과의 번호 |
| 작업 실행기 | worker — 관리자 화면의 실행 요청을 받아 정해진 명령을 돌리는 서비스 |
| 모의 LLM | `ksxchat mockllm` — 실제 모델 없이 배관·화면을 시험하는 OpenAI 호환 서버 |

---

## 2. 아키텍처

### 2.1 구성도

```
브라우저(콘솔 SPA) ──HTTPS──▶ platform :8088 (화면 + 콘솔 API, Starlette)
                                 │  ├─ Keycloak :8180 (로그인 PKCE, 토큰 검증 JWKS)
                                 │  ├─ SQLite /data/platform.db (대화·설정·음성 기록)
                                 │  ├─▶ chat :8090 (ksxchat: 대화 파이프라인·검사·도구 허브)
                                 │  │      ├─▶ LLM (Claude API | 자체 호스팅 vLLM | mockllm)
                                 │  │      └─▶ MCP 도구 5개(ksxmcp, 세션별 stdio)
                                 │  │             ├─ PostgreSQL+AGE :5432 (원장 RLS · 속성 그래프)
                                 │  │             ├─ Fuseki :3030 (지식 그래프) · Ontop :8081 (가상, 검증)
                                 │  │             ├─ Qdrant :6333 (벡터) · embed :8082 / rerank :8083 (bge-m3)
                                 │  │             └─ OPA :8181 (범위 정책 → 그래프·RLS·필터)
                                 │  ├─▶ stt :8095 (Whisper CPU) | 클라우드 GPU stt (주) → CPU (대체)
                                 │  └─▶ worker (P3: 정해진 명령 — ksxload·dbt·ksxkg·ksxmcp·ksxchat eval)
                                 └─ (P7) Grafana · Prometheus — 인프라·파이프라인 대시보드
원천 시뮬레이터 impix-src :5433 (IMPIX ERP·MES·QMS) ──▶ S3 적재(stg → ksx)
```

### 2.2 서비스 목록

| 서비스 | 이미지 | 포트(호스트) | profile | 역할 | 상태 |
|---|---|---|---|---|---|
| platform | ksx/platform:0.1 | 127.0.0.1:8088 | (기본) | 콘솔 화면(정적) + 콘솔 API | [구현] |
| keycloak | quay.io/keycloak | 8180, 9000(health) | 기본 | 인증(realm `ksx`, 공개 클라이언트 `ksx-portal`) | [구현] |
| postgres | apache/age | 5432 | 기본 | 원장(stg·ksx·ext·audit) + AGE | [구현] |
| fuseki | ksx/fuseki | 3030 | 기본 | 지식 그래프(`/ksx`) | [구현] |
| ontop | ksx/ontop | 8081 | 기본 | 가상 그래프(S5 검증 전용) | [구현] |
| qdrant | qdrant/qdrant | 6333 | 기본 | 벡터 색인 | [구현] |
| opa | openpolicyagent/opa | 8181 | 기본 | 범위 정책(`ksx.authz`) | [구현] |
| embed · rerank | text-embeddings-inference | 8082 · 8083 | ai | bge-m3 임베딩·재정렬(재정렬은 D-3으로 끔) | [구현] |
| chat | ksx/chat:0.1 | 8090 | chat | 대화 서버·도구 허브·최소 대화 화면(개발용) | [구현] |
| mockllm | ksx/chat:0.1 | (내부 8000) | chat | 모의 LLM | [구현] |
| stt | ksx/stt:0.1 | 127.0.0.1:8095 | stt | 음성 → 글(Whisper, CPU) | [1차] |
| impix-src | apache/age | 5433 | sim, tools | 데모 원천 시뮬레이터 | [구현] |
| s1-tools · s3-tools · s5-tools · mcp · robot | ksx/* | — | tools | 명령줄 도구(일회 실행) | [구현] → s3·s5·mcp는 P3, s1·robot은 P4·P5에서 worker로 통합 |
| worker | ksx/worker:0.1 | (내부) | 기본 | 작업 실행기 | [설계] P3 |
| grafana · prometheus | — | — | monitoring | 대시보드·지표 | [설계] P7 |
| kafka · airflow-* | apache/* | 29092 · 8080 | 기본 | S10 실시간·배치 예약(보류) | 범위 밖 |

모든 포트는 `127.0.0.1`에만 연다. 다른 PC에서 쓰려면 HTTPS 역방향 프록시(P8, 11장)를 둔다.

### 2.3 주요 흐름

**로그인**
1. 브라우저 → platform `/api/config`(issuer·client) → Keycloak 로그인(PKCE, `ksx-portal`).
2. 토큰은 브라우저 세션 저장소(oidc-client-ts). 만료 30초 전 자동 갱신, 401이면 갱신 후 한 번 재시도, 그래도 안 되면 다시 로그인(#93).
3. platform은 요청마다 토큰을 JWKS로 검증(`ksxchat.auth.Verifier`)하고 클레임에서 사용자·범위·역할을 꺼낸다.

**AI 에이전트 질문**
1. 화면 → `POST /api/chat {question, history}` → platform이 사용자 토큰 그대로 chat `/chat`에 SSE 중계.
2. chat: ① 해석(명사 후보·기준 시각·범위를 지시문에) → ② 도구 루프(LLM이 도구 선택, 최대 단계) → ③ 근거 번호 → ④ 답 스트리밍 → ⑤ 검사(수치·인용·근거 없는 단정, 실패 시 한 번 다시) → ⑥ 기록.
3. 사건(SSE event): `scope`·`hints`·`tool_call`·`tool_result`·`delta`·`discard`·`check`·`final`·`error`.
4. 화면은 사건을 모아 끝나면 `POST /api/conversations/{id}/turns`로 저장(#136).

**콘솔 화면 조회**
- 화면 → `POST /api/tool {server, tool, args}` → chat `/tool`(허용 목록 `CONSOLE_TOOLS`, `sparql_query`·`sql_query` 제외) → 사용자 허브 → 도구. 범위는 도구가 토큰 클레임으로 적용.

**관리자 실행(P3)** — 9장.

**음성 입력** — 8장.

### 2.4 배포 구성

- **단일 서버 Docker Compose**(#124 "설치 1개 = 기업 1개"). 사양: Docker 메모리 12GB 이상·디스크 여유 20GB 이상(설치 점검 기준, `install.sh`), 권장 호스트 메모리 32GB·CPU 8코어 이상(stt·임베딩을 함께 켤 때). PC(메모리 16GB, Docker 9.7GB)에서는 서비스를 골라 켠다.
- GPU는 선택 — 자체 호스팅 LLM·클라우드 GPU stt는 RunPod 등 외부 GPU 서버(`infra/gpu/runpod`, SSH 터널, 30분 유휴 자동 정지).
- 실제 LLM은 상용 API(기본 claude-opus-5.5, #112). 키는 `infra/docker-compose/.env`.

### 2.5 기술 스택

| 층 | 기술 |
|---|---|
| 화면 | React 19 · TypeScript · Vite 8 · Tailwind CSS 4 · shadcn 방식 컴포넌트(Radix) · Framer Motion · lucide · Pretendard · ECharts · Cytoscape.js · oidc-client-ts |
| 콘솔 API | Python 3.12 · Starlette · httpx · PyJWT · SQLite |
| AI | ksxchat(직접 구현 파이프라인, D-10 A안) · MCP SDK · OpenAI 호환 LLM 클라이언트 |
| 데이터 | PostgreSQL 16 + Apache AGE · dbt · Jena Fuseki · Ontop · Morph-KGC · Qdrant · bge-m3(TEI) |
| 정책·인증 | Keycloak · OPA(Rego) |
| 음성 | faster-whisper(CTranslate2) · PyAV |
| 라이선스 | 모두 상업 이용 가능한 허용형(Grafana AGPL은 수정 없이 별도 서비스, #126) |

---

## 3. 데이터 설계

### 3.1 저장소 지도

| 저장소 | 내용 | 쓰는 쪽 | 읽는 쪽 |
|---|---|---|---|
| PostgreSQL `stg` | 원천 복제 | ksxload stage(ksx_loader) | dbt |
| PostgreSQL `ksx`·`ext` | 표준 원장·기업 확장 | ksxload publish | 도구(ksx_reader, RLS) · 물질화(ksx_batch) |
| PostgreSQL `audit` | 실행·적재·검증·추론·동기화·검색 평가 기록 | 도구들 | 콘솔(품질·파이프라인) |
| AGE 그래프 | 속성 그래프(노드·관계) | ksxkg sync | 도구(계보·경로) |
| Fuseki `/ksx` | 데이터·추론·위반 표식·T-Box Named Graph | ksxkg materialize·infer·validate | 도구(SPARQL, 범위 그래프만) |
| Qdrant | 벡터 컬렉션(nodes·noun_cards·documents 등) | ksxkg sync | 도구(검색, 범위 필터) |
| platform SQLite | 대화·설정·음성 기록 | platform | platform |
| worker 로그 | `/data/logs/{run_id}.log`(P3) | worker | 콘솔(파이프라인) |
| 저장소 파일 | 계획(`mapping/<기업>/*_plan.yaml`)·보고서(`S*_*.md`)·온톨로지·규칙·SOP | 도구·사람 | 콘솔(보고서 보기) |
| chat 기록 | `out/chat/{날짜}.jsonl`(질문·도구·근거·검사·지연) | chat | 평가·모니터링(P7) |

### 3.2 원장 계정(최소 권한)

| 계정 | RLS | 쓰는 곳 |
|---|---|---|
| ksx_owner | 적용 | 스키마 소유(DDL) |
| ksx_loader | 우회 | S3 적재 |
| ksx_reader | **적용** | MCP 도구(사용자 범위 세션 변수) |
| ksx_batch | 우회(읽기) | 물질화·검사(전 범위) |
| ksx_bod · ksx_audit | 적용 | S10(보류) · 감사 |

### 3.3 audit 스키마

| 표 | 내용 | 상태 |
|---|---|---|
| `audit.run` | **실행 ID 원장** — run_id·parent_run_id·stage(S0~S11)·job·actor·범위·status(running/succeeded/failed/cancelled)·시각·detail(jsonb) | [구현] → **작업 실행기 기록에 그대로 쓴다**(설계안의 `audit.job_run` 대신, 9.4) |
| `audit.load_log` · `audit.quarantine` · `audit.cleansing_history`(뷰) | S3 적재·격리·정제 | [구현] |
| `audit.kg_load` | S5 물질화 | [구현] |
| `audit.shacl_result` | S6 검증 결과 | [구현] |
| `audit.rule_run` · `audit.rule_eval` | S7 추론·정답 사례 평가 | [구현] |
| `audit.graph_sync` · `audit.search_eval` | S8 동기화·검색 평가 | [구현] |

### 3.4 플랫폼 저장소(SQLite, `PLATFORM_DATA`, 볼륨 `platform-data:/data`)

| 표 | 열 | 한도·규칙 |
|---|---|---|
| conversation | id·owner(`기업/사용자`)·title·created·updated | 사용자당 500개 |
| turn | conv_id·seq·question·answer·sources(최대 20행)·check·metrics | 대화당 200개. 다른 사용자는 404 |
| setting | key·value·updated_by·updated_at | 예: `stt.engine` |
| stt_log | at·engine·via(주/대체)·audio_s·ms·ok | 최근 5,000건. **음성·글·사용자는 저장 안 함** |

백업: `docker compose cp platform:/data/platform.db ./platform-backup.db`(개발자 가이드 4-2).

### 3.5 파일 산출물

- 단계 보고서 `mapping/<기업>/S*_*.md`(S3 검토서 xlsx 포함) — 작업 실행기가 쓰고 콘솔이 읽는다.
- 평가 세트 `mapping/<기업>/s9/eval/`(dev·isolation·holdout — **홀드아웃은 봉인**, D-3).
- 음성 평가 세트 `mapping/<기업>/stt_eval/`, 용어 사전 `mapping/<기업>/stt_terms.txt`.

### 3.6 보관·백업

| 대상 | 방법 | 주기(권장) |
|---|---|---|
| 원장·audit | `pg_dump`(볼륨 `pg-data`) | 매일 |
| Fuseki·Qdrant | 다시 만들 수 있음(S5·S8 재실행) — 볼륨 스냅숏은 선택 | — |
| platform.db | 파일 복사 | 매일 |
| 저장소 파일 | git | 변경 때 |

---

## 4. 보안·권한·격리

### 4.1 인증 [구현]

| 항목 | 설계 |
|---|---|
| IdP | Keycloak realm `ksx` |
| 콘솔 클라이언트 | `ksx-portal` — 공개 클라이언트, Authorization Code + PKCE. redirect `http://localhost:8088/*`·`:5173/*`(개발), webOrigins 같은 두 주소(와일드카드 `+` 쓰지 않음 — #86) |
| 토큰 클레임 | `preferred_username`·`enterpriseId`·`siteId`·`plants`(배열)·realm 역할 |
| 검증 | 플랫폼·대화 서버 모두 JWKS(내부 주소 `KSX_KC_INTERNAL`)로 서명·만료·발급자(`KSX_KC_PUBLIC`) 확인 |
| 갱신 | 만료 30초 전 자동 갱신(signinSilent), 401이면 갱신 후 한 번 재시도(#93) |
| 서비스 계정 | `service-account-ksx-mcp`(도구 허브 토큰 교환) |

### 4.2 역할과 권한

Keycloak realm 역할을 그대로 쓴다. 메뉴는 `menu.yaml`이 역할별로 정하고 `/api/me`가 내려 준다. **화면에서 메뉴를 숨기는 것과 별개로 API가 다시 확인한다.**

| 역할 | 뜻 | 사용자 메뉴 | 관리 메뉴 |
|---|---|---|---|
| (모든 로그인 사용자) | 현업 | 개요·AI 에이전트·지식 탐색·추론 사건·데이터 품질·KPI·문서 | — |
| customer-reviewer | 고객 검토자 | 위와 같음 | — |
| pm | 프로젝트 관리 | 위와 같음 | 모든 관리 메뉴 |
| pi-consultant | 공정혁신 컨설턴트 | | 데이터 표준화·온톨로지·규칙·기업 |
| data-engineer | 데이터 엔지니어 | | 파이프라인·데이터 표준화·시스템 |
| ontology-engineer | 온톨로지 엔지니어 | | 파이프라인·온톨로지·규칙·문서 지식화·시스템 |
| ai-engineer | AI 엔지니어 | | 파이프라인·문서 지식화·AI 관리·모니터링·시스템 |
| backend-engineer | 백엔드 | | 모니터링·시스템 |
| infra-security | 인프라·보안 | | 모니터링·시스템 |
| auditor | 감사 | (P7) 감사 기록 조회 | — |

기능 권한(API가 확인):

| 기능 | 필요 역할 |
|---|---|
| 서비스 상태(`/api/services`) | 관리 역할(admin_roles) |
| 음성 엔진 설정(`/api/admin/stt`) | 시스템 메뉴 역할 ∩ 관리 역할 |
| 파이프라인 작업 실행(P3) | 파이프라인 메뉴 역할. **원장·그래프 변경 작업은 실행 전 확인 창**(#140) |
| AI 평가 — 모의 LLM(P3) | AI 관리 메뉴 역할 |
| AI 평가 — 실제 모델(P3) | AI 관리 메뉴 역할 + 실행 전 비용 확인, 기록에 모델·문항 수 |
| 홀드아웃 평가 | 화면에서 불가(봉인, D-3) |

### 4.3 범위 격리 [구현]

범위 키 K = `{기업}` | `{기업}/{사업장}/{사업장}`(사업장 공통) | `{기업}/{사업장}/{공장}`.

| 저장소 | 강제 방법 |
|---|---|
| 원장 | `ksx_reader` + RLS 세션 변수(`app.enterprise_id` 등, OPA `ledger_session`) |
| 지식 그래프 | OPA `graphs`·`graph_prefixes`로 허용 Named Graph만 `FROM NAMED`(데이터 `graph/{K}`, 추론 `graph/inferred/{K}/{규칙}`, 위반 `graph/quality/{K}`) |
| 속성 그래프·벡터 | OPA `scopes`로 범위 키 필터 |
| 콘솔 조회 | 같은 도구를 사용자 토큰으로 — 별도 경로 없음 |
| 대화 기록 | owner = `기업/사용자`, 다른 사용자 404 |

- 클레임이 불완전하면 **기본 거부**.
- 확인: OPA 정책 시험(CI) · `check_scope_rls.sh` · 격리 평가 세트(isolation) · PC 확인(dev-p1에게 P2 완제품 LOT가 보이지 않음 — #137).

### 4.4 비밀값

| 값 | 위치 | 규칙 |
|---|---|---|
| DB·Keycloak·Qdrant 비밀번호 | `infra/docker-compose/.env`(`gen-secrets.sh`) | 커밋 금지 |
| LLM API 키(`ANTHROPIC_API_KEY` 등) | `.env` | 화면에 입력받지 않는다 — 설치 후 클립보드로 `.env`에, 화면·로그·스크린숏 금지 |
| stt 키(`KSX_STT_KEY`) | `.env`(플랫폼·클라우드 GPU stt 양쪽) | 머리글 `x-stt-key` |
| RunPod 키·SSH 키 | 사용자 PC | 저장소·화면에 두지 않는다 |
| 관리 화면 | 모델 이름·엔진 선택만 보여 준다 | 키 값은 내려 주지 않는다 |

### 4.5 감사

| 무엇 | 어디 |
|---|---|
| 관리자 실행(누가·무엇을·언제·결과) | `audit.run`(9장) |
| 설정 변경 | `setting.updated_by·updated_at` |
| AI 질문·도구·근거·검사 | `out/chat/*.jsonl`(P7에서 감사 DB·대시보드로) |
| 음성 입력 | `stt_log`(길이·시간·엔진만) |

### 4.6 네트워크

- 모든 포트 `127.0.0.1` 바인딩. 외부 접속은 P8의 HTTPS 역방향 프록시만.
- 마이크(getUserMedia)는 HTTPS 또는 localhost에서만 → 다른 PC 사용 전제 조건이 HTTPS.
- 클라우드 GPU(LLM·stt)는 SSH 터널 또는 키 검사 HTTPS.

---

## 5. API 명세

### 5.1 공통

- 기본 주소: 콘솔 `http://localhost:8088`. 모두 JSON(UTF-8). 인증: `Authorization: Bearer <액세스 토큰>`.
- 오류: `{ "error": "<한국어 설명>" }` + 상태 코드 — 400 잘못된 요청 · 401 토큰 없음·거부 · 403 역할 부족 · 404 없음(남의 대화 포함) · 409 지금 할 수 없음 · 413 너무 큼 · 502/503 뒤쪽 서비스 오류.
- 범위는 토큰에서만. 요청 본문의 범위 값은 무시한다.

### 5.2 콘솔 API [구현]

| 메서드·경로 | 권한 | 요청 | 응답 |
|---|---|---|---|
| GET `/api/config` | 없음 | — | `{product, enterprise, issuer, clientId, version}` |
| GET `/api/health` | 없음 | — | `{status, version, web}` |
| GET `/api/me` | 토큰 | — | `{username, name, roles, admin, scope:{enterprise, site, plants}, menu:[{id,label,items:[{id,label,path,icon,ready,phase?}]}]}` |
| GET `/api/services` | 관리 역할 | — | `[{id,label,group,ok,ms,detail,optional}]` |
| POST `/api/tool` | 토큰 | `{server, tool, args}` | 도구 결과 `{rows, row_count, truncated, ...}` — 허용 목록 밖은 403 |
| POST `/api/chat` | 토큰 | `{question, history}` | SSE(2.3의 사건) |
| GET `/api/kpis` | 토큰 | — | `{as_of, months, period_note, kpis:[{id,name,unit,period,direction,target,headline,dims,area,group,daily}]}` |
| GET `/api/quality` | 토큰 | — | 정제 기록(S3)·SHACL(S6) 요약 |
| GET `/api/docs` | 토큰 | — | `[{doc_id, rev, title, sections}]`(현행 판) |
| GET·POST `/api/conversations` | 토큰 | POST `{title}` | 목록 · `{id}` |
| GET·PATCH·DELETE `/api/conversations/{id}` | 토큰(본인) | PATCH `{title}` | 대화+질문들 |
| POST `/api/conversations/{id}/turns` | 토큰(본인) | `{question, answer, sources, check, metrics}` | `{seq}` |
| GET `/api/stt/config` | 토큰 | — | `{engine, max_s, external, note}` |
| POST `/api/stt` | 토큰 | 본문 = 음성(webm·ogg·wav…) ≤ 4MB | `{text, ms, asr_ms, audio_s, via, candidates:[{text, options}]}` · 409(서버 변환 안 쓰는 설정) · 503(stt 없음) |
| GET·PUT `/api/admin/stt` | 시스템 역할 | PUT `{engine: whisper|browser|off}` | `{engine, default, engines, stats:{n,fail,fallback,p50,p95}, primary, fallback, updated_by, updated_at}` |

### 5.3 콘솔 API — P3 이후 [설계]

| 메서드·경로 | 권한 | 내용 |
|---|---|---|
| GET `/api/jobs` | 파이프라인·AI 관리 역할 | 작업 목록(단계·작업·명령 표시·원장 변경 여부·보고서·마지막 실행) |
| POST `/api/jobs/{job_id}/run` | 역할 + (변경 작업) `{confirm: true}` | 실행 요청 → `{run_id}` · 다른 작업 실행 중이면 409 |
| POST `/api/jobs/plan/{plan_id}/run` | 같음 | 묶음 실행(예: 데모 전체 S3→S9, 단계 전체) |
| GET `/api/runs?stage=&limit=` | 같음 | 실행 기록(`audit.run`) |
| GET `/api/runs/{run_id}` | 같음 | 상태·요약·종료 코드 |
| GET `/api/runs/{run_id}/log` | 같음 | 로그 SSE(실행 중이면 이어서) |
| POST `/api/runs/{run_id}/cancel` | 실행 요청자 또는 pm | 취소 |
| GET `/api/reports/{name}` | 같음 | `mapping/<기업>/{name}.md` 본문(허용 목록만) · `?download=1` |
| GET `/api/ai/rounds` | AI 관리 역할 | 평가 회차 목록·지표 |
| POST `/api/ai/eval` | AI 관리 역할 | `{set: dev|isolation, limit, model: mock|real, confirm_cost?}` → 작업 실행기 |
| (P4~P6) `/api/standardize/*` · `/api/ontology/*` · `/api/rules/*` · `/api/knowledge/*` · `/api/kpi-report/*` | 각 메뉴 역할 | 13장 단계별 |

### 5.4 내부 API

| 서비스 | 경로 | 내용 | 상태 |
|---|---|---|---|
| chat | `/health` · `/config` · `/chat`(SSE) · `/tool` · `/kpi_catalog` · `/quality` · `/docs_catalog` · `/auth/token` · `/`(최소 대화 화면, 개발용) | 사용자 토큰 그대로 받는다 | [구현] |
| mockllm | `/v1/chat/completions` · `/health` | OpenAI 호환 | [구현] |
| stt | `GET /health` · `POST /transcribe`(본문 음성, `x-stt-key`) → `{text, audio_s, ms, asr_ms, engine, model, device, candidates}` | 플랫폼만 부른다 | [1차] |
| worker | `GET /jobs` · `POST /runs {job_id, actor, params}` · `GET /runs/{id}` · `GET /runs/{id}/log`(SSE) · `POST /runs/{id}/cancel` · `GET /health` | 플랫폼만 부른다(공유 키 `KSX_WORKER_KEY`) | [설계] P3 |

### 5.5 MCP 도구(서버 5개 · 도구 26종) [구현]

| 서버 | 도구 | 콘솔 허용 |
|---|---|---|
| ksx-ontology | get_noun_card · sparql_query · get_lot_genealogy · find_affected_orders · explain_inference · graph_path · find_inferred_events · ground_question · trace_lot(LOT 추적 묶음, #144) | sparql_query 제외 |
| ksx-ledger | sql_query · get_struct · get_bom_tree · get_cleansing_history · production_output · lot_quantity · defect_breakdown · lot_yield · order_progress(오더 진행 묶음, #148) | sql_query 제외 |
| ksx-kpi | get_kpi · kpi_breakdown | 모두 |
| ksx-timeseries | trace_parameter_summary · spec_out_windows · alarm_history · equipment_faults | 모두 |
| ksx-docs | search_docs · get_clause | 모두 |

도구 계약 67건(`S9_도구계약결과.md`)이 입력·출력·범위를 고정한다. 범위는 인자로 받지 않는다. 도구가 돌려주는 사람이 쓴 설명 글(정제 규칙 등)의 범위 밖 개체 ID는 가린다(#147).

---

## 6. 화면 명세

### 6.1 공통 [구현]

- 레이아웃: 왼쪽 메뉴(홈·업무·관리, 접기) · 위쪽 막대(화면 이름·범위 배지 `기업·사업장·공장`·테마·사용자 메뉴) · 본문(최대 1840px, 스크롤은 본문만).
- 준비 안 된 메뉴: "준비 중" 배지와 안내 화면(단계 번호는 관리 역할에게만 — 공장 코드 P1·P2와 헷갈리지 않게, #86).
- 테마: 밝게·어둡게. 글꼴 Pretendard(동적 부분 집합).
- 상태 처리: 불러오는 중(스켈레톤) · 빈 결과(이유 안내) · 오류(한국어 설명 + 다시 시도) · 401은 자동 갱신.
- 시안 배너: 예시 데이터 화면은 위쪽에 "화면 시안" 표시.

### 6.2 메뉴별 화면

| 메뉴 | 구성 | 데이터 | 상태 |
|---|---|---|---|
| 개요 | 내 범위·서비스 상태 요약·단계 진행 | `/api/me`·`/api/services` | [구현] |
| AI 에이전트 | 왼쪽 지난 대화·이 대화의 질문 · 가운데 질문/스트리밍 답(마크다운 표)·도구 칩·점검 배지·범위·응답 시간 · 오른쪽 근거 [R] 펼치기(도구 결과 표) · **입력창 화면 아래 고정**·마이크(음성 입력)·코드 후보 칩 | `/api/chat`·`/api/conversations`·`/api/stt` | [구현] #131·#136·#137·#138·#139 |
| 지식 탐색 | 개체 검색(문서 번호는 제목으로 변환) · 관계 그래프(Cytoscape, 12개 넘으면 cose, 넓게·맞춤) · 명사 카드 · LOT 계보(LOT 입력)·영향 수주(판매 라인별) · 연결된 SOP·추론 사건·정제 | ground_question·get_noun_card·get_lot_genealogy·find_affected_orders | [구현] #133 |
| 추론 사건 | 종류·기간별 목록 · 상세(판단 값·근거 SOP 조항·원인 사슬) · 주어 → 지식 탐색 링크 | find_inferred_events·explain_inference·get_clause | [구현] #131 |
| 데이터 품질 | 정제 기록(규칙별·원천 행 펼치기) · SHACL 결과(차원별) | `/api/quality` | [구현] #134 |
| KPI | 대표값 카드·월 선택·영역 필터·월×구분 표·일별 차트·목표 대비. 시점 KPI(재공재고)는 현재 값만 | `/api/kpis`·get_kpi | [구현] #132 |
| 문서 | 현행 판 목록·의미 검색·관련 절(bestSection)·절 목록·조항 본문 | `/api/docs`·search_docs·get_clause | [구현] #135 |
| 관리 › 파이프라인 | 단계 카드 6장(S3·S5·S6·S7·S8·S9: 상태·작업 수·핵심 지표) · 단계 작업 목록(명령·원장 변경 표시·마지막 결과·실행·보고서) · 로그(실시간)·결과 리포트(표 렌더링·내려받기)·실행 기록 탭 · 데모 전체 실행 · 실행 전 확인 창 | `/api/jobs`·`/api/runs`·`/api/reports` | [설계] P3 — 시안 확인 중 |
| 관리 › AI 관리 | 요약 카드(도구 계약·KPI 대조·최근 평가·격리 위반) · 평가 실행(세트: 개발·격리·홀드아웃 잠금 / 모델: 모의·실제(비용 경고) / 문항 수) · 회차 비교(추이 차트·표) · 도구 계약 서버별 · KPI 원장 대조(차이 사유) | `/api/ai/*`·`/api/jobs` | [설계] P3 — 시안 확인 중 |
| 관리 › 데이터 표준화 | 원천 연결·프로파일(S1) · 업무 질의서·KPI 편집(목표) · 매핑 의사결정(후보·확장 판정·코드 대응·승인, 엑셀 내려받기/올리기, 자동 매핑) · 적재·대사·정제 규칙 검토(S3) | worker + 저장소 | [설계] P4 |
| 관리 › 기업 | 기업 설정 현황 · 새 기업 초기 설정(양식) · 원천 연결 · 단계 진행 | worker | [설계] P4 |
| 관리 › 온톨로지·규칙 | 생성·검증 · Import/Export(TTL·OWL/XML) · 규칙 파라미터 폼 → `params.yaml` · IF-THEN 편집 → CONSTRUCT 컴파일·검토·정답 사례 평가 | worker | [설계] P5 |
| 관리 › 문서 지식화 | SOP 올리기 · 머리말 확인 · `sopkit check` · 색인·연결 · 검색 평가 · 폐기 판 노출 0 | worker | [설계] P6 |
| KPI 분석 보고서 | 값·추이·목표 대비·분해·관련 사건 → AI 초안(근거 번호) → 편집 → Word/PDF | 도구 + LLM | [설계] P6 |
| 관리 › 모니터링 | Grafana 열기(인프라·파이프라인) · 콘솔 요약 카드 · AI 답변 품질 상세(막힌 답·버린 초안·도구 오류 → 대화 기록·근거) | Prometheus·audit·chat 기록 | [설계] P7 |
| 관리 › 시스템 | 서비스 상태(그룹별) · 음성 입력 엔진 · (P3~) 인증·범위 정책 점검 · 모델 설정(이름만) · 사용자(Keycloak 링크) | `/api/services`·`/api/admin/*` | [1차] |

### 6.3 화면 도구(#126)

shadcn/ui(Radix)·Tailwind · ECharts · Cytoscape.js(또는 React Flow — 파이프라인 흐름) · TanStack Table(큰 표·엑셀 내려받기, P4~) · Framer Motion · lucide · Pretendard · 마크다운(현재 자체 렌더러 `components/Md.tsx`·AI 답 렌더러 — 복잡해지면 react-markdown).

---

## 7. AI 설계

### 7.1 대화 파이프라인(ksxchat) [구현]

| 단계 | 내용 |
|---|---|
| ① 해석 | 명사 후보(벡터 noun_cards, 실패해도 계속) · 기준 시각(원장 마지막 기록)·"이번 달/지난달" 환산 · 사용자 범위를 지시문에 |
| ② 도구 루프 | LLM이 도구 선택(전용 도구 우선 규칙: KPI → 전용 집계 → 그래프 → 원장 SQL), 같은 도구 반복 상한, 결과 행·글자 수 상한 |
| ③ 근거 | 도구 결과마다 [R번호], LLM에는 줄여 넣고 전체는 화면·기록에 |
| ④ 답 | 마지막 턴이 답 — 스트리밍 |
| ⑤ 검사 | 수치 근거(도구 결과·파생 계산)·인용 번호·잘린 결과 고지·오류 인용·근거 없는 단정 → 실패면 이유를 붙여 한 번 다시, 그래도 실패면 "확정하지 않음" |
| ⑥ 기록 | 질문·도구·근거·검사·지연 → `out/chat/*.jsonl` |

- 지시문은 기업 값을 비운 틀(G1) + 회사 값 파일. 소형 모델 보조 층 `[[aux]]`(F8·#116).
- 질문 연결(`KSX_GROUND`)·근거 먼저 조회(`KSX_PREFETCH`)는 기본 끔(#75·#77).
- 응답 속도(S9 ⑧): Anthropic API·프롬프트 캐시·도구 병렬·진행 문장(#142), 답 모양 concise(#146), 묶음 도구 trace_lot·order_progress와 조회 묶기(#144·#148).
- **같은 질문 답 저장(#148)**: 대화 첫 질문이 질문·범위·데이터 기준(`audit.data_version` — 마지막 성공 S3·S5~S8 실행)·지시문 판까지 같으면 저장된 답을 보낸다(검사 통과만, 대화 서버 메모리 최근 500건). 화면은 '저장된 답 · 데이터 기준' 배지와 '다시 조회'. 적재 뒤에는 다시 조회한다. 평가는 쓰지 않는다. 표 단위 무효화·미리 계산은 PB-010(S11).

### 7.2 LLM 구성 [구현]

| 모드 | 설정 | 쓰는 때 |
|---|---|---|
| 모의 LLM | `KSX_LLM_URL=http://mockllm:8000/v1` | 개발·화면 시험·CI·마무리 단계 기본 |
| 상용 API | `KSX_LLM_URL` 비움 → 계획 모델 claude-opus-5.5(#112), 키 `.env` | 실제 확인·운영 |
| 자체 호스팅 | `KSX_LLM_MODEL=gpt-oss-20b` 등 + GPU 서버 vLLM(SSH 터널) | 온프레미스 요구(PB-005) |

- 모델 표(`s9_plan.yaml chat.llm.models`)가 모델별 요청 인자·시간 제한·파이프라인 상한을 정한다.
- 판정(평가 채점)은 답 모델과 다른 계열(#112 — 자기 채점 편향 회피).
- 관리 › 시스템의 "모델 설정"(P3~)은 **이름 선택만**, 키는 `.env`.

### 7.3 평가 [구현 — 명령줄] → 화면 [설계 P3]

| 구성 | 내용 |
|---|---|
| 세트 | dev(개발) · isolation(격리) · holdout(봉인 — 화면 실행 불가) · 도구 계약 세트 · 인과 세트 |
| 지표 | 답 일치 · 도구 선택 · 인자 적합 · 격리 위반 · 오답 원인(시스템/모델) · 지연 |
| 명령 | `ksxchat eval·judge·recheck·evaldiff·probe` · `ksxkg evalset`(정답 재산출) · `ksxmcp contract·kpi-check` |
| 화면(P3) | AI 관리: 세트·모델(모의/실제)·문항 수 → 작업 실행기 → 회차 저장 → 회차 비교·오답 추적 |
| 실제 모델 평가 | 관리자가 켤 때만, 실행 전 비용 확인(문항 수 × 예상 토큰), 기록에 모델·문항 수·요청자 |

### 7.4 실제 모델 확인 결과(#137)

질문 5개 모두 점검 통과, 응답 13~44초, 범위 격리 정상. 개선: 답의 표 렌더링·입력창 고정·R04 정제 설명.

---

## 8. 음성 입력(STT) [1차]

설계 근거: 설계안 12절, 결정 #129·#130·#138·#139.

### 8.1 목표

| 지표 | 목표 | 측정 |
|---|---|---|
| 지연 p50 / p95 | ≤ 0.8초 / ≤ 1.5초(말을 멈춘 뒤 글이 채워질 때까지) | 평가 세트 · 화면 "받아쓰기 N초(변환 M초)" |
| CER | ≤ 5%(띄어쓰기·문장부호 제외) | 평가 세트 100문장 |
| 코드 정확도 | ≥ 95% | 평가 세트 코드 포함 40문장 |

### 8.2 구성

| 구성 | 설계 |
|---|---|
| 흐름 | 마이크(또는 Ctrl+Shift+Space) → 녹음(webm/opus, 60초까지, 파형·경과) → `/api/stt` → stt → **질문창에 채우기만**(받아쓰기 후 확인) |
| 엔진(관리자 선택) | Whisper(우리 서버) · 브라우저 내장(외부 전송 — 확인 창) · 끄기. 상용 한국어 엔진(CLOVA·RTZR)은 어댑터로 추가(P2 후반) |
| 서버 배치 | 주 = 클라우드 GPU stt(`--build-arg GPU=1`), 대체 = 설치 서버 CPU stt. 주가 연결 실패·502~504면 대체로 자동 전환 |
| 모델 | 기본 large-v3-turbo(int8 CPU / float16 GPU), 한국어 미세조정본은 평가 세트로 선정 |
| 인식 보정 | 용어 사전: `문장:` 줄·한국어 낱말 → 앞말(initial prompt), 코드 줄 → **코드 후보 목록**(앞말에 넣지 않음 — #139) |
| 코드 후보 | 받아쓴 코드가 목록에 없거나 표기가 다르면 "코드 확인" 칩, 눌러야 바꿈(자동 치환 없음) |
| 개인정보 | 음성·글·사용자 저장 안 함. 기록은 엔진·경로·길이·처리 시간·성공 |

### 8.3 측정 현황(#139 이후, PC CPU 10코어)

| 항목 | 결과 |
|---|---|
| 인식 | 시험 4문장·코드 4개 정확(용어 사전에 없는 LOT 번호 포함). 띄어쓰기만 다름 |
| 지연 | 변환 3.2~3.3초 — CPU 대체로는 쓸 만함, 목표는 GPU 몫 |
| 남은 것 | 클라우드 GPU 측정(RunPod, `gpu.sh stt`) · 평가 세트 녹음(화자 3명 이상 × 사무실·현장) · 스트리밍 · 상용 엔진 어댑터 · 용어 사전 자동 생성(P4) |

---

## 9. 작업 실행기·파이프라인 [설계 — P3 기준]

### 9.1 목적과 범위(2026-12-26 컨설턴트 결정)

- 관리자가 **S3 적재 실행 + S5~S9**를 화면에서 실행하고, 로그·결과 리포트·이력을 본다. 정제 규칙·매핑 **편집**은 P4.
- 끝나는 조건: **화면에서 데모 전체(S3→S9) 실행 결과 = CI 결과**(9.8).
- AI 평가는 모의 LLM 기본, 실제 모델은 관리자가 켤 때만.
- 원장·그래프를 다시 쓰는 작업은 메뉴 역할 + 실행 전 확인 창.

### 9.2 구성

```
platform(콘솔 API) ──(KSX_WORKER_KEY)──▶ worker :9100 (내부망만)
   권한·확인 검사                            ├─ 작업 목록 jobs.yaml (정해진 명령만)
   /api/jobs·/api/runs·/api/reports          ├─ 큐(한 번에 한 작업) · 하위 실행(parent_run_id)
                                             ├─ 서브프로세스(argv 고정, shell 없음) → 로그 파일 + SSE
                                             ├─ audit.run 기록(ksx_owner) · 보고서 요약 추출
                                             └─ /repo(저장소, 보고서 쓰기) · /data(로그)
```

- **이미지 하나**(`ksx/worker:0.1`): Python 3.12 + ksxload·dbt-postgres + ksxkg(Morph-KGC·rdflib·pyshacl) + ksxmcp + ksxchat(평가) + postgresql-client. 지금의 s3-tools·s5-tools·mcp 이미지 의존성을 합친다. S4(ROBOT·HermiT, Java)는 P5에서.
- **도커 소켓을 쓰지 않는다.** 다른 서비스는 네트워크로만 부른다.
- 환경 변수: 원장 계정 비밀번호·Fuseki·Ontop·Qdrant·임베딩 주소는 s3/s5-tools와 같은 값을 `.env`에서. LLM 키는 실제 모델 평가 작업에만 넘긴다.

### 9.3 작업 목록(jobs.yaml)

필드: `id`·`stage`·`label`·`argv`(고정)·`env`(계획 파일 등)·`writes`(원장·그래프 변경)·`needs`(먼저 살아 있어야 할 서비스)·`report`(결과 파일)·`summary`(보고서·로그에서 요약을 뽑는 규칙)·`timeout`.

| 단계 | 작업 ID | 명령(CI와 같음) | 변경 | 필요 서비스 | 결과 보고서 |
|---|---|---|---|---|---|
| S3 | s3.ddl | `ksxload ddl` | ● | postgres | — |
| S3 | s3.stage | `ksxload stage` | ● | postgres·impix-src | — |
| S3 | s3.dbt | `dbt build`(seed → run → test) | ● | postgres | dbt 결과 요약 |
| S3 | s3.publish | `ksxload publish` | ● | postgres | 대사 결과 |
| S3 | s3.review | `ksxload review` | | postgres | S3 정제규칙 검토서(미결정 0) |
| S3 | s3.rls | `check_scope_rls.sh <기업> <사업장>` | | postgres | 범위 격리 확인 |
| S5 | s5.materialize | `ksxkg materialize` | ● | postgres·fuseki | — |
| S5 | s5.check | `ksxkg check` | | fuseki·ontop | S5_검증결과 |
| S6 | s6.seed | `ksxkg validate --seed` | (시험 그래프, 끝나면 지움) | fuseki | S6_의도적위반시험 |
| S6 | s6.validate | `ksxkg validate` | ● | fuseki·postgres | S6_검증결과 |
| S7 | s7.infer | `ksxkg infer` | ● | fuseki·postgres | S7_추론결과 |
| S8 | s8.schema | `psql -f ontologies/graph/age_schema.sql` | ● | postgres | — |
| S8 | s8.sync | `ksxkg sync` | ● | postgres·fuseki·qdrant·**embed** | S8_동기화결과 |
| S8 | s8.check | `ksxkg sync-check` | ●(바꾼 뒤 되돌림) | 같음 | S8_기능점검결과 |
| S9 | s9.evalset | `ksxkg evalset` | | postgres·fuseki | S9_평가세트 |
| S9 | s9.kpi | `ksxmcp kpi-check` | | postgres | S9_KPI원장대조 |
| S9 | s9.contract | `ksxmcp contract` | | 도구 저장소 전부 | S9_도구계약결과 |
| S9 | s9.eval | `ksxchat eval --set {dev|isolation} --limit N --model {mock|<모델>}` | | chat 의존·mockllm(모의) | 평가 회차 |

- 계획 파일은 단계별(`s3_plan`·`s5_plan`·`s8_plan`·`s9_plan` 등) — 기업 값은 `mapping/<기업>/`에서만 고른다(G1). 기업 코드는 설치 설정 `KSX_ENTERPRISE`에서.
- **묶음(plan)**: `demo`(S3→S9 위 순서 전체, CI와 같은 순서) · `stage:<S>`(단계 전체). 묶음은 부모 실행 하나 + 작업별 하위 실행. 하나가 실패하면 멈춘다.
- **필요 서비스 사전 점검**: 실행 전 `needs`의 health를 확인하고, 꺼져 있으면 시작하지 않고 안내한다(예: "임베딩 서버가 꺼져 있습니다 — docker compose --profile ai up -d embed").

### 9.4 실행 기록(audit.run 재사용)

설계안의 `audit.job_run`을 새로 만들지 않고 이미 있는 **`audit.run`**을 쓴다(같은 목적·열).

| 열 | 값 |
|---|---|
| run_id · parent_run_id | 실행 ID · 묶음 부모 |
| stage · job | `S3`… · 작업 ID |
| actor | 요청자 `기업/사용자`(토큰) |
| enterprise_id · site_id | 설치 기업·사업장 |
| status | running → succeeded · failed · cancelled |
| started_at · ended_at | 시각 |
| detail(jsonb) | `{argv, params, exit_code, summary, report, log, model, limit, confirm_by}` |

- 로그 본문은 `/data/logs/{run_id}.log`(볼륨 `worker-data`), 30일 보관. 화면은 실행 중 SSE, 끝난 뒤 파일.
- worker 재시작 시 `running`으로 남은 실행은 `failed`(사유 "작업 실행기 재시작")로 정리.

### 9.5 실행 규칙

| 규칙 | 설계 |
|---|---|
| 동시 실행 | 한 번에 한 작업(묶음 포함). 실행 중 요청은 409 + 실행 중인 작업 안내 |
| 확인 | `writes` 작업·묶음은 `confirm: true` 없으면 거부(화면 확인 창) |
| 실제 모델 평가 | `model=real`이면 `confirm_cost: true` 필수, detail에 모델·문항 수 |
| 시간 제한 | 작업별 `timeout`(예: s8.sync 30분) — 넘으면 종료·failed |
| 취소 | 요청자 또는 pm. 프로세스 그룹 SIGTERM → 10초 뒤 SIGKILL → cancelled. 변경 작업 취소 뒤에는 "다시 실행 권장" 표시 |
| 실행 중 안내 | 변경 작업이 도는 동안 콘솔 위쪽에 "파이프라인 실행 중 — 조회 결과가 잠시 달라질 수 있음" |
| 명령 주입 방지 | argv 고정, 사용자 입력은 정해진 매개변수(세트·문항 수·모델)만 화이트리스트로 |

### 9.6 요약 추출

작업별 `summary` 규칙으로 보고서·로그에서 한 줄 요약을 뽑아 단계 카드·실행 기록에 보인다. 예: 도구 계약 "결과: **61/61 통과**" → `61/61 통과`, KPI 대조 "같음 24 · 차이(사유 있음) 10 · 사유 없는 차이 0", S7 "합계 2,088 트리플 · 26.3초".

### 9.7 화면

6.2의 관리 › 파이프라인·AI 관리. 시안(2026-12-26): 단계 카드 6장·작업 목록·로그·결과 리포트·실행 기록·확인 창 / AI 관리 요약 카드·평가 실행·회차 비교·도구 계약·KPI 대조.

### 9.8 완료 기준(P3)

| No | 기준 |
|---|---|
| 1 | 화면에서 `demo` 묶음 실행 → 모든 하위 실행 succeeded |
| 2 | 핵심 수치가 CI와 같음 — 기대값 파일(`mapping/<기업>/p3_expect.yaml`: 도구 계약 전건 통과·KPI 사유 없는 차이 0·S6 위반 0·의도 위반 10/10·S8 정합 오차 0 등)과 자동 대조, 결과를 화면에 |
| 3 | 권한: 역할 없는 사용자 403, 확인 없는 변경 작업 거부, 동시 실행 409 |
| 4 | 취소·시간 제한·worker 재시작 정리 동작 |
| 5 | 시험: 플랫폼 API 시험(가짜 worker) · worker 시험(가짜 명령) · CI에서 worker 이미지 빌드·작업 하나 실행 |

---

## 10. 비기능 요구

| 구분 | 요구 | 기준·측정 | 상태 |
|---|---|---|---|
| 응답(화면) | 콘솔 조회 화면 첫 표시 ≤ 2초(도구 1~3회) | 화면 시험·P7 지표 | 측정 예정 |
| 응답(AI) — **S9 D-6** | **동시 10 요청에서 첫 토큰 p95 ≤ 2초 · 답변 끝 p95: 조회·집계·추적 ≤ 10초, 진단·판단 ≤ 20초, 인과(E2E-08) ≤ 10초.** 재정렬은 recall@5 +0.05 이상·지연 ≤ 0.5초일 때만 켬 | 부하 시험(동시 10)·평가 회차(첫 글자·전체 p95) | **미달로 마감(#149)** — 개선 1차(#142) 표본 30: 첫 토큰 p95 3.5초, 조회·집계·추적 p95 34.1초, 진단·판단 p95 42.1초. 마무리 측정(#147, 동시 10): 첫 토큰 p95 3.8초, 조회·집계·추적 p95 23.9초, 진단·판단 p95 44.4초, 인과 p95 52.1초 — 정확도 회귀 없음(표본 30 답 일치 90%·인과 100%). #148 확인 후 남은 안은 단축이 확실하지 않아 시도하지 않고 마감(#149) — 원인: 답 쓰기 단계 모델 생성 속도·순차 단계 × 공급사 지연. 더 빠른 모델이 나오면 같은 표본으로 재측정 |
| 음성 | p50 ≤ 0.8초 · p95 ≤ 1.5초 · CER ≤ 5% · 코드 ≥ 95% | 8.1 | CPU 3.2초, GPU 측정 예정 |
| 배치 | S7 추론 ≤ 600초 · S8 반영 지연 p95(E2E-07) 기준 충족 · 데모 전체 실행 시간 기록 | 보고서·`audit.run` | S7 26.3초 |
| 정확성 | 숫자는 근거 [R]로 검사 통과한 것만 확정 · 도구 계약 전건 통과 · KPI 사유 없는 차이 0 | 검사기·contract·kpi-check | 충족 |
| 격리 | 다른 공장 값 노출 0 | 격리 세트·OPA 시험·RLS 확인 | 충족 — 격리 32 전수 1건(설명 글의 범위 밖 ID) → 수정(#147) → 재측정 0건(#148) |
| 가용성 | 단일 서버 — 서비스 재시작으로 복구, 선택 서비스(chat·stt·embed)가 꺼져도 콘솔은 뜨고 안내 | healthcheck | 충족 |
| 용량(데모 기준) | 원장 76+확장 표·RDF 노드 1.2만·관계 6.8만·데이터 그래프 4개·트리플 약 20만(204,257) · 대화 사용자당 500개 | — | |
| 브라우저 | 최신 Chrome·Edge(음성 브라우저 엔진은 이 둘만) · 화면 너비 1280px 이상 권장(1840px까지 확장) | 화면 시험 | |
| 접근성 | 키보드 조작(Enter 보내기·Ctrl+Shift+Space 음성), 아이콘 버튼 aria-label, 밝은/어두운 테마 대비 | 화면 시험 | 부분 |
| 국제화 | 한국어 우선(화면·오류·보고서). 영문화는 범위 밖 | — | |
| 이식성 | Windows(Docker Desktop·WSL)·Linux 서버 같은 compose | 설치 점검 | PC 확인 |

---

## 11. 설치·운영·모니터링

### 11.1 설치 패키지(`install/install.sh`) [구현 P1 → 확장 P8]

| 단계 | 내용 | 상태 |
|---|---|---|
| 사전 점검 `--check` | Docker·Compose 버전, Docker 메모리 12GB·디스크 20GB, 포트 충돌 | [구현] |
| 비밀값 | `.env` 생성(`gen-secrets.sh`) — API 키는 설치 후 클립보드로 | [구현] |
| 이미지 | 빌드 또는 받기 | [구현] |
| 기동 | 기본 서비스 + 선택 profile(chat·ai·stt) | [구현] |
| 초기화 | 데모(IMPIX: 원천 시뮬레이터 → **화면에서 데모 전체 실행**, P3) 또는 새 기업(양식, P4) | [설계] |
| 점검 `--verify` | 서비스 상태·로그인·도구 호출 한 번·대화 배관(모의 LLM) | [구현] |
| HTTPS | 역방향 프록시(Caddy 등)·인증서 — 다른 PC 접속·마이크 조건 | [설계] P8 |
| 업그레이드 | `git pull` → 이미지 다시 빌드 → `docker compose up -d` · DB 이전 스크립트(필요 시) · 백업 먼저 | [설계] P8 |

### 11.2 운영 수칙

- 실제 LLM은 확인할 때만 켠다(`KSX_LLM_URL` 비움). 끝나면 모의 LLM으로 되돌린다.
- 무거운 선택 서비스(embed·stt·GPU 서버)는 쓸 때만 켜고 끝나면 끈다(`docker compose stop embed`·`stop stt`, RunPod Pod Stop — 네트워크 볼륨 `ksx-models`는 지우지 않는다).
- 키·비밀번호는 화면·스크린숏·채팅에 내지 않는다.

### 11.3 모니터링 [설계 P7]

| 대상 | 지표 | 표시 |
|---|---|---|
| 인프라 | 컨테이너 상태·CPU·메모리·디스크, DB 연결, Fuseki·Qdrant 응답 | Grafana(Prometheus, cAdvisor·exporter) |
| 파이프라인 | 작업 성공·실패·소요(`audit.run`), 단계별 마지막 성공 시각 | Grafana + 콘솔 개요 카드 |
| AI 답변 품질 | 막힌 답·버린 초안·도구 오류·근거 없음 비율, 응답 시간 분포, 모델별 비용 추정 | **콘솔 자체**(대화 기록·근거까지 추적, #126) |
| 음성 | 처리 p50·p95, 대체 사용 수, 실패 수 | 관리 › 시스템(구현) → 대시보드 |
| 알림 | 서비스 다운·파이프라인 실패·AI 막힌 답 급증 | Grafana 알림(메일·메신저) |

Grafana는 Keycloak 단일 로그인, 콘솔 메뉴에서 연다. AGPL — 수정 없이 별도 서비스(#126).

### 11.4 장애 대응(자주 겪은 것)

| 증상 | 원인 | 조치 |
|---|---|---|
| 로그인 후 "Failed to fetch" | Keycloak webOrigins | realm `ksx-portal` webOrigins 확인(개발자 가이드 §5) |
| "401 토큰 거부: Signature has expired" | PC 절전 후 만료 | 자동 갱신(#93) — 계속되면 다시 로그인 |
| 문서 검색·S8 실패 | 임베딩 서버 꺼짐 | `docker compose --profile ai up -d embed` |
| 마이크 버튼이 안 열림 | HTTPS 아님 | localhost로 접속 또는 HTTPS(P8) |
| 음성이 느림 | CPU 변환 | 클라우드 GPU stt, 또는 `KSX_STT_THREADS` 조정 |

---

## 12. 시험 전략

| 층 | 시험 | 위치 | CI |
|---|---|---|---|
| 단위·회귀 | 생성기·ksxkg·ksxmcp·ksxchat·automap·ksxload·sopkit 회귀 | `tests/coverage/test_*.py` | verify |
| 플랫폼 API | 로그인·역할별 메뉴·서비스 상태 권한·대화 기록 격리·도구 중계·음성(엔진 권한·대체 전환·키·크기)·G1 | `tests/coverage/test_platform.py`(13개) | verify |
| 화면 | 형식 검사(tsc)·빌드·이미지 기동 health | CI | verify |
| 화면 동작 | Playwright(가짜 대화 서버·가짜 stt·가짜 마이크)로 주요 흐름 캡처 | 작업 환경 하네스 → **P8에서 CI로** | 설계 |
| 통합(E2E) | DDL → 시드 → OBDA → SHACL → 규칙 최소 시험 · S3~S9 전체(원천 초기화부터) | `tests/regression`·s3-load | s3-load(15~25분) |
| 격리 | OPA 정책 시험 · RLS 확인 · 격리 평가 세트 · 콘솔 사용자별 확인 | CI·PC | verify·s3-load |
| AI | 대화 배관(모의 LLM) · 평가 실행기(dev 10·isolation 6, 모의) · 실제 모델 평가는 관리자 수동 | s3-load·수동 | 일부 |
| 음성 | stt 이미지 Whisper tiny 변환 경로 · 평가 세트(CER·코드·지연) | CI·수동 | verify |
| 작업 실행기(P3) | 가짜 명령으로 큐·취소·시간 제한·기록 · 플랫폼 권한·확인 · 이미지 빌드·작업 하나 | 설계 | 설계 |
| PC 확인 | 단계마다 컨설턴트가 PC에서 화면 확인(캡처) | — | — |

병합 규칙: 검사 3개(verify·s3-load·Vercel Preview Comments)가 모두 완료·성공이고 컨설턴트가 PR마다 승인한 뒤 squash 병합.

---

## 13. 단계별 구축 계획·완료 기준

구축은 **백엔드 단**(S0~S9: 데이터·온톨로지·지식 그래프·추론·도구·대화 서버)과 **프론트엔드 단**(제조 AI 플랫폼 화면: 사용자용 → 관리자용)으로 나눈다(결정 #141). **백엔드 단을 먼저 끝내고 프론트엔드 단 나머지(관리자용)를 이어서 한다.**

### 13.1 백엔드 단

| 단계 | 내용 | 완료 기준 | 상태 |
|---|---|---|---|
| S0~S8 | 환경·원천 분석·표준 매핑·적재·온톨로지·지식 그래프·검증·규칙 추론·속성 그래프·벡터 | 단계별 승인 기록 | **완료** |
| S9 ①~⑦ | 기반·평가 세트·MCP 도구·대화 서버·시스템 검증·모델 선정·승인 | `S9_승인기록.md` | **완료**(#113) |
| **S9 ⑧ 마무리** | **응답 속도(D-6)** — 지연 분해 측정 → 정확도와 무관한 개선(Anthropic 원래 API·프롬프트 캐시·도구 허브 상시 대기·도구 병렬 실행·첫 토큰 스트리밍) → 정확도 회귀가 필요한 개선(입력 줄이기·검사 재생성 줄이기·빠른 경로·모델 나눔) · **동시 10 부하 시험** · **격리 32·인과 25 전수** | D-6 수치 충족(첫 토큰 p95 ≤ 2초 · 조회·집계·추적 ≤ 10초 · 진단·판단 ≤ 20초 · 인과 ≤ 10초) + 같은 표본에서 정확도 회귀 없음 + 격리 위반 0 · 인과 전수 통과 | **완료**(#149) — 정확도·격리·인과 충족, D-6 첫 토큰·답변 끝은 미달로 기록 |
| **후속 과제** | S11 운영(CDC 증분 적재·야간 하류 배치·운영 지표·14일 압축 운영) · S10 의사결정 엔진·BOD(Action 연동) — 결정 카드(S11 D-1~D-8)는 확정돼 있음 | — | **프론트엔드 단 마무리 후 진행**(#141 — 그때 안내) |
| 별도 과제 | PB-005 온프레미스 모델 정확도 · 홀드아웃 96건(봉인, 모델 교체·첫 고객사 운영 때) | — | 별도 |

### 13.2 프론트엔드 단

| 단계 | 내용 | 완료 기준 | 상태 |
|---|---|---|---|
| P1 | 설치 패키지 + 콘솔 골격(로그인·레이아웃·권한) | 새 환경 설치 → 로그인 → 역할별 메뉴 | **완료**(#128) — 사용자용 |
| P2 | 사용자 콘솔(AI 에이전트·지식 탐색·추론 사건·데이터 품질·KPI·문서) + 지난 대화 + 음성 입력 | 실데이터 화면, 모의·실제 LLM 확인, 격리(P1 사용자에게 P2 값 0) | **완료**(#131~#139) — 사용자용. 음성 GPU 측정·평가 세트·스트리밍·상용 엔진은 P2 후반 |
| P3 | 작업 실행기 + 관리 › 파이프라인(S3 실행·S5~S8) · AI 관리(S9) — **관리자용 시작** | 9.8 | 시안 확인됨 — **다음**(S9 ⑧ 완료 #149, PB-009 완료 #150) |
| P4 | 데이터 표준화(S1 프로파일·업무 질의서·KPI 편집·S2 매핑 의사결정·S3 적재·대사·정제 규칙) + 기업 추가 + 음성 용어 사전 자동 생성 | 양식으로 새 기업 → 원천 연결·프로파일 → 매핑 검토·승인 → 적재·대사 | 설계 |
| P5 | 온톨로지(S4) Import/Export · 규칙 편집기(파라미터·IF-THEN → CONSTRUCT·검토·정답 사례) | 확장 가져오기 → verify 통과 반영 · 규칙 수정 → 회귀 평가 → 승인 반영 | 설계 |
| P6 | 문서(SOP) 등록·지식화 · KPI 분석 보고서 | 문서 올리기 → 색인·연결 → 검색 평가, 폐기 판 노출 0 · 보고서 Word/PDF | 설계 |
| P7 | 통합 모니터링·대시보드(Grafana + 콘솔 요약·AI 품질 상세) · 알림 | 지표 수집·대시보드·알림 동작 | 설계 |
| P8 | 통합 시험(화면 시험 CI)·HTTPS·업그레이드·설치·사용자·개발자 가이드 | 새 서버에 설치 가이드대로 → 데모 전체 실행 → 화면 시험 통과 | 설계 |
| 후속 | 방법론 웹시스템(컨설팅·구축 방법론, Phase·Task·Activity, 템플릿·엑셀, AI 지원, 유스케이스) | — | 플랫폼 완료 후 |


### 13.3 컨설턴트 검토 요청 — 프론트엔드 개발 때 안내(#141)

설계서 확정 항목 중 컨설턴트가 직접 판단할 것. 해당 프론트엔드 단계를 시작할 때 하나씩 안내하고 답을 받아 반영한다.

| 항목 | 설계서 위치 | 안내 시점 |
|---|---|---|
| 역할별 메뉴·기능 권한이 실제 운영 의도와 맞는지(누가 파이프라인을 실행하고, 누가 AI 평가·실제 모델을 켜는지) | 4.2 | P3 착수 때 |
| 원장·그래프 변경 작업의 확인 창 범위, 작업 취소 권한(요청자·pm) | 9.5 | P3 착수 때 |
| 데이터 표준화·기업 추가 화면의 승인 흐름(매핑 승인자·반려) | 6.2 · 13.2 P4 | P4 착수 때 |
| 규칙 편집기의 현업·엔지니어 역할 분담, 승인 반영 절차 | 6.2 · 13.2 P5 | P5 착수 때 |
| 문서(SOP) 등록·KPI 보고서의 AI 초안 사용 범위 | 6.2 · 13.2 P6 | P6 착수 때 |
| 모니터링 알림 대상·채널, 감사 기록 보관 기간 | 11.3 · 4.5 | P7 착수 때 |
| 비기능 목표 중 화면 응답(≤ 2초)·브라우저·접근성 수준 | 10 | P8 착수 때 |
| 단계 순서·완료 기준 전반 | 13 | 프론트엔드 단 재개 때(P3 착수 전) |

진행 방식(프론트엔드): 단계마다 **화면 시안 → 컨설턴트 확인 → 구현 → PR(검사 3개) → PC 확인 → 결정 기록**.

---

## 14. 결정 기록 색인(플랫폼)

| No | 일자 | 구분 | 요지 |
|---|---|---|---|
| 123 | 12-22 | 결정 | 방법론 요구사항 정리 · 시스템(제조 AI 플랫폼) 먼저 |
| 124 | 12-22 | 결정 | React+TS · 설치 1개 = 기업 1개 · 최소 대화 화면은 개발용 · 소스 제공 |
| 125 | 12-22 | 결정 | 범위 추가 — 데이터 수집·표준화 도구, 통합 모니터링·대시보드 |
| 126 | 12-22 | 결정 | 대시보드 혼합(Grafana + 콘솔 AI 품질) · 세련된 화면(외부 UI 도구) |
| 127 | 12-22 | 결정 | 관리자 모드에 S0~S9 도구 전부 · 컨설턴트 요구 5건 · 진행 순서 P1~P8 |
| 128 | 12-22 | 구현 | P1 설치 패키지 + 콘솔 골격 |
| 129 | 12-22 | 결정 | 음성 입력 — 엔진 관리자 선택, 받아쓰기 후 확인 |
| 130 | 12-22 | 결정 | 음성 목표(속도·인식률) · 클라우드 GPU 기본 · 상용 엔진 선택지 |
| 131 | 12-23 | 구현 | P2 1차 — 콘솔 데이터 경로(대화 서버 /tool·/chat), 모의 LLM |
| 132 | 12-23 | 수정 | KPI 대표값은 S1 정의서 그대로 · 시점 KPI는 현재 값 |
| 133 | 12-23 | 구현 | 지식 탐색 실데이터 |
| 134 | 12-23 | 구현 | 데이터 품질 화면 |
| 135 | 12-24 | 구현 | 문서 화면 |
| 136 | 12-24 | 구현 | 지난 대화 저장 |
| 137 | 12-26 | 확인 | 실제 모델로 AI 에이전트 확인(5문항 통과·격리 정상) |
| 138 | 12-26 | 구현 | 음성 입력 1차 |
| 139 | 12-26 | 수정 | 음성 보정(앞말·예열·코드 후보 칩) |
| 140 | 12-26 | 결정 | **시스템 설계서 v1.0** · P3 범위(S3 실행 + S5~S9)·모의 LLM 기본·역할 + 확인 창·`audit.run` 재사용 |
| 141 | 12-26 | 결정 | 백엔드 단(S0~S9)·프론트엔드 단(사용자용 → 관리자용)으로 나눔 · 백엔드 S9 ⑧(응답 속도 D-6·부하·격리·인과 전수) 먼저 |
| 142 | 12-26 | 구현 | S9 ⑧ 응답 속도 1차 — Anthropic API·프롬프트 캐시·도구 병렬·진행 문장·허브 기동·계측 |
| 143 | 12-26 | 수정 | LLM 스트림 예외 때 멈춤 수정(PC 측정 2회차) |
| 144 | 12-27 | 구현 | S9 ⑧ 응답 속도 2차 — 답 간결화(핵심 답 먼저)·모델 나눔(도구 단계 Sonnet 5.5 · 답 Opus 5.5)·LOT 추적 묶음 도구(trace_lot) |
| 145 | 12-27 | 결정 | S9 ⑧ 3·4회차 — 모델 나눔 끔(빠르지 않고 캐시 손해) · 답 모양 비교 스위치(표 없음·작은 표만) |
| 146 | 12-27 | 결정 | 답 모양 concise 확정 + 보완(원인 질문의 확인할 점·조치, 설비별 질문의 전체 값) — 표 줄이기는 진단 조회가 얕아져 채택 안 함 |
| 147 | 12-27 | 측정·수정 | S9 ⑧ 마무리 측정(표본 30·동시 10·인과 25·격리 32) · 격리 위반 1건(정제 규칙 설명 글의 범위 밖 ID) 수정 — 설명 글의 범위 밖 개체 ID 가림 |
| 148 | 12-27 | 구현 | S9 ⑧ 응답 속도 3차 — 조회 묶기·오더 진행 묶음 도구(order_progress)·되돌림 사유 기록·같은 질문 답 저장 · 격리 32 재측정 위반 0 |
| 149 | 12-27 | 결정 | S9 ⑧ 마감 — #148 확인(오더 질문 30→14~19초) · 남은 안은 단축이 확실하지 않아 시도하지 않음 · D-6 첫 토큰·답변 끝 미달로 기록 · 정확도 관찰 PB-011·PB-012 |
| 150 | 12-27 | 결정·구현 | PB-009 원천 시뮬레이터 교정(개수 단위 자재 소모를 정수로) — 원천·S1·S2 표본·S9 정답 재산출, 홀드아웃 Q-SC06-16 rubric 숫자만 고쳐 재봉인 |
