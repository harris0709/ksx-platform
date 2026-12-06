# ksx-platform

KS X 9101 기반 제조 온톨로지 End-to-End 구현 저장소입니다. 구조와 단계(S0~S11)는 「KS X 9101 기반 제조 온톨로지 End-to-End 구현 안내서」를 따릅니다.

## 폴더 구조

| 폴더 | 내용 | 관리 주체 | 단계 |
|---|---|---|---|
| `standards/` | KS X 9101 표준 문서, 테이블 정의서, 공통코드 워크시트 (읽기 전용) | 표준 관리자 | S4 입력 |
| `extensions/{ent}/` | 기업 확장 정의서(테이블 정의서와 같은 양식) | 온톨로지 엔지니어 | S2, S4 |
| `mapping/{ent}/{src}/` | 원천→표준 매핑 명세(*.yaml), 코드·단위 대응표(*.csv) | 데이터 엔지니어 + 현업 승인 | S2 |
| `tools/ksxgen/` | 생성기 (표준·확장 정의서 → 생성물 12종) | 온톨로지 엔지니어 | S4 |
| `tools/automap/` | 매핑 추천기·명세 생성기 (결정론 매처 + 유사도 후보 + 검토자 계획) | 데이터 엔지니어 | S2 |
| `etl/dbt/` | stg → ksx/ext 변환 모델·테스트·매크로 | 데이터 엔지니어 | S3 |
| `ontologies/` | **생성물** (tbox, shapes, rules, mappings, vocab, catalog, ddl, graph, report) | 생성기만 수정 | S4~S9 |
| `services/` | MCP 도구 서버, rule-runner, pg-sync, decision-engine, bod-gateway | AI·백엔드 | S7~S10 |
| `dags/` | Airflow DAG (적재→물질화→검증→추론→동기화) | 데이터 엔지니어 | S3~S8 |
| `infra/` | docker-compose, helm, keycloak realm, opa 정책, postgres 초기화 | 인프라·보안 | S0 |
| `tests/` | 커버리지·회귀·E2E 인수 시나리오 | 전원 | S11 |
| `web/` | 웹 콘솔(명사 브라우저·적합성·추론 결과). `tools/build_web.py`가 데이터 생성, Vercel로 배포 | 전원 | S9·E12 |

## 규칙

1. `standards/`는 표준 개정 시에만 교체합니다(PR + 표준 관리자 승인).
2. `ontologies/`는 손으로 고치지 않습니다. `ksxgen build` 결과를 커밋하며, CI가 재생성 결과와 비교합니다.
3. 매핑 명세는 `status: approved`인 항목만 변환·생성에 쓰입니다.
4. 비밀번호·토큰은 저장소에 넣지 않습니다. `.env.example`을 복사해 `.env`로 쓰고, 운영은 비밀 저장소를 씁니다.
5. 표준 문서(docx·xlsx)는 일반 Git 파일로 관리합니다. 대용량 바이너리가 생기면 Git LFS로 전환합니다(.gitattributes 참고).

## 현재 구현 상태

| 단계 | 구현 | 위치 |
|---|---|---|
| S0 환경 | 개발 스택(PostgreSQL 16.4, Fuseki 5.2.0, Ontop 5.1.2, Qdrant, Keycloak, OPA) | `infra/docker/` |
| S4 T-Box 생성 | **ksxgen 0.3** — 테이블 정의서·공통코드 → **생성물 12종**(T-Box·SHACL·자동 전이 규칙·OBDA·물질화 매핑(R2RML)·DDL·AGE 스키마·SKOS 코드·단위·명사 카드·도구 스키마·적재 순서·커버리지). **기업 확장(`--ext`)** 금지 규칙 검사. **검증**: `ksxgen verify`(DL 선언·OWL RL·SHACL-SHACL) + ROBOT/HermiT, 물질화 = 가상화 트리플 일치(IMPIX 234만). 판단 사항 5건 결정(구현안내서 v1.3). **2026-11-02 승인** | `tools/ksxgen/` → `ontologies/`, `mapping/impix/S4_승인기록.md`, `docs/S4_온톨로지생성_실행가이드.docx` |
| S5 A-Box | **ksxkg 0.1** — 가상 그래프(Ontop, Core + 확장 합본 매핑)와 물질화 그래프(Morph-KGC → Fuseki 사업장 Named Graph, 기업 공통 기준정보 그래프, 시계열 이벤트만 물질화, 다시 실행 시 차이 반영). **완료 기준 검사** 10건(가상 = SQL, 물질화 = 기대치, 그래프 분리) — IMPIX 204,257 트리플. 판단 사항 5건 결정(구현안내서 v1.4). **2026-11-05 승인** | `tools/ksxkg/`, `mapping/impix/s5_plan.yaml`, `mapping/impix/S5_승인기록.md`, `docs/S5_지식그래프구성_실행가이드.docx` |
| S6 검증 | **ksxkg 0.2 `validate`** — Fuseki SHACL 서비스로 합집합 그래프 검증(적합성 셰이프 + 품질 셰이프 5종, 운영 방식 매개변수), 대상 그래프·차원별 리포트, 위반 표식(`graph/quality`)·추론 제외 확인, **의도적 위반 시험** 10/10 + 정상 대조군. IMPIX 331건 → 원인 위치 수정(S4 생성기 2건, 확장 단위, 창고 기본 구역) 후 위반 0 · 경고 0. 판단 사항 4건 결정(구현안내서 v1.5). **2026-11-09 승인** | `tools/ksxkg/`, `ontologies/quality/`, `mapping/impix/s6_plan.yaml`, `mapping/impix/S6_승인기록.md`, `docs/S6_검증_실행가이드.docx` |
| S7 추론 | **2026-12-04 SOP 연결**: 규칙마다 근거 SOP 조항(`ontologies/rules/basis.yaml` → 기업 SOP, `explain_inference`가 본문과 함께), SOP 판정 기준 규칙 3개(R-021 스펙아웃 반복·R-022 누설 불량 보류 대상·R-031 보류 LOT 출하·수기 입고). **ksxkg 0.3 `infer`** — 규칙 17개(자동 전이 A 9 + 업무 R 8: 계보·BOM·LOT 설비·영향 수주·스펙아웃 LOT·보류 LOT·납기 리스크), 추론 그래프 통째 교체, `audit.rule_run`·`rule_eval`, 정답 사례 16건(업무 질의 + 원천 전수) 정밀도·재현율 1.000, 약 2.5초. 규칙 ID 체계, 추론 어휘(`inf.ttl`). 판단 사항 5건 결정(구현안내서 v1.6). **2026-11-10 승인** | `ontologies/rules/`, `ontologies/inference/`, `tools/ksxkg/`, `mapping/impix/s7_plan.yaml`, `mapping/impix/S7_승인기록.md`, `docs/S7_규칙추론_실행가이드.docx` |
| S8 탐색·인덱스 | **ksxkg 0.4 `sync`** — 지식 그래프(S5·S7) → Apache AGE `ksx_graph` 차이 반영(노드 11,920·관계 68,720, 추론 이벤트·관계 포함), RDF–속성 그래프 정합 오차 0, cypher 탐색 확인 5건. Qdrant 4종(명사 카드 73·개체 147·이력 12·SOP 11, bge-m3), 검색 평가 199건(명사 카드 적중@5 0.929, 그 밖 recall@5 1.000). 판단 사항 3건 결정(구현안내서 v1.7). **2026-11-23 승인** | `tools/ksxkg/`, `services/pg-sync/`, `mapping/impix/s8_plan.yaml`, `mapping/impix/sop/`, `mapping/impix/S8_승인기록.md`, `docs/S8_속성그래프벡터인덱스_실행가이드.docx` |
| 시험 | 생성기 회귀, E2E 최소 시험(DDL → 시드 → OBDA → SHACL → 규칙), GitHub Actions CI | `tests/`, `.github/workflows/` |
| S1 원천 분석 | **업무 운영 매뉴얼 진단·보완·작성(2026-12-05)** — 산업 표준 업무 운영 매뉴얼(`standards/sop`, 36건, 현업의 업무 말)을 기준으로 기업이 가진 매뉴얼은 보완을, 없는 매뉴얼은 작성을 가이드. 업무 말과 데이터의 연결은 컨설턴트의 연결표(`mapping/<기업>/sop_links.yaml`), `sopkit check`가 차이 보고서(누락 문서·권장값 기준·점검 결과·IT 표기). 단계별 적용은 구현안내서 v1.8 1.5절과 S1·S2·S7·S8 실행 가이드 'SOP 적용' 절. **s1profiler 0.2** — 스키마·프로파일·코드·암묵 관계·품질 → 인벤토리, 시나리오 7종·업무 질의 155건, **전사 KPI 35종 정의·산출(Excel)**. IMPIX 가상 원천(ERP·MES·QMS) | `tools/s1profiler/`, `tools/sim/`, `mapping/impix/s1/`, `infra/docker-compose/impix-src/` |
| S2 표준 매핑 | **기업 확장 정의서 양식** + IMPIX 확장(확장 명사 5·확장 속성 테이블 17·확장 코드 52·판정 46), **automap 0.1** — 결정론 매칭(①~④)·검토자 판단 계획 → 매핑 명세 58건·코드 대응 165·단위·식별 대응·검토본(Excel). 필수 속성 100%·컬럼 판정 100%·결정론 71.9%. **2026-10-23 승인** | `extensions/`, `tools/automap/`, `mapping/impix/` |
| S3 데이터 전환·적재 | **ksxload 0.1** — 원천 → stg(56 테이블) → dbt 변환(xfm 뷰 79, 테스트 382) → 표준 원장(70 테이블, 28만 행) + 대사(행 수·합계·UK·필수 값·FK 고아·코드)·정제 규칙(S1 품질 이슈, **현업 공동 검토** 10건)·감사 기록·정제 규칙 검토서(Excel). 초기 적재(증분 CDC는 다음). **2026-10-30 조건부 승인** | `tools/ksxload/`, `etl/dbt/`, `mapping/impix/s3_plan.yaml`, `docs/S3_데이터전환적재_실행가이드.docx` |
| S8~S11 | 양식·설정 예시만 있음(다음 구현 대상) | `services/` |

## 시작하기

### 1) 생성기 실행 (Python 3.10+, openpyxl)

```bash
pip install openpyxl
PYTHONPATH=tools/ksxgen python -m ksxgen build --std standards --out ontologies   # 생성
PYTHONPATH=tools/ksxgen python -m ksxgen check --std standards --out ontologies   # 커버리지·최신 여부
```

### 2) 검증 (rdflib, pyshacl 추가 설치)

```bash
pip install rdflib pyshacl
python tests/coverage/test_ksxgen.py
KSX_TEST_PSQL="-h localhost -p 5432 -U ksx_admin -d ksx_test" python tests/regression/test_e2e_minimal.py   # 빈 DB 필요
# 또는 한 번에: ./scripts/verify.sh
```

### 3) 개발 스택 기동 (Docker Compose v2)

```bash
cp .env.example .env                      # 비밀번호 입력
# Ontop용 PostgreSQL JDBC jar를 infra/docker/ontop/jdbc/에 둔다(infra/docker/ontop/README.md)
docker compose -f infra/docker/docker-compose.yml --env-file .env up -d --build
docker compose -f infra/docker/docker-compose.yml exec postgres \
  psql -U ksx_admin -d ksx -c "ALTER ROLE ontop_ro PASSWORD '<.env의 ONTOP_DB_PASSWORD>'"
```

PostgreSQL은 첫 기동 때 `infra/postgres/init.sql`과 `ontologies/ddl/ksx.sql`(테이블 76개)을 자동 적용합니다.
접속 확인: Fuseki http://localhost:3030 · Ontop SPARQL http://localhost:8081/sparql · Qdrant http://localhost:6333 · Keycloak http://localhost:8080

### 4) 추론 규칙 실행 (Fuseki에 데이터가 적재된 뒤)

```bash
python services/rule-runner/runner.py --fuseki http://localhost:3030/ksx --ent IMPIX --site HQ
```

### 5) 웹 콘솔 배포(Vercel)

- `web/`이 그대로 정적 사이트입니다. Vercel 프로젝트 설정: Root Directory = `web`, Framework Preset = Other, Build Command 비움(설정은 `web/vercel.json`).
- 생성물이 바뀌면 `python tools/build_web.py`로 `web/data/nouns.js`를 다시 만든 뒤 커밋합니다(CI가 최신 여부 검사).
- Vercel 대시보드에서 이 저장소를 Import하면 `main`에 올릴 때마다 자동 배포, 병합 요청마다 미리보기 배포됩니다.
- 공개 사이트에는 표준 생성물과 가상 시드 결과만 둡니다. 고객사 매핑·실데이터는 넣지 않습니다.

## IRI 규칙

- 개체: `https://data.impix.co.kr/{EnterpriseID}/{Class}/{UK 값...}` — UK(회사+표준 식별 속성)만 쓰며 사업장·공장은 Named Graph로 구분합니다.
- 라인 구조체: `…/{Noun}/{헤더 키}/line/{라인 키}` (예: `IMPIX/BOM/BOM-A100_2/line/10`)
- 코드: `https://data.impix.co.kr/codelist/{그룹}/{코드}`, 단위: `…/uom/{단위코드}`
- 네임스페이스 호스트는 `ksxgen.yaml`에서 바꿉니다(의사결정 D8).
