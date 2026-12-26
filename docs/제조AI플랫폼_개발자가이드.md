# 제조 AI 플랫폼 — 개발자 가이드

> 대상: 플랫폼 소스를 고치고 늘리는 개발자 · 기준: P1(설치 패키지 + 콘솔 골격, 결정 #128) · 설계: `docs/제조AI플랫폼_설계안.md`

## 1. 구성

| 위치 | 내용 |
|---|---|
| `services/platform/web/` | 콘솔 화면 — React 19 + TypeScript + Vite + Tailwind CSS 4 (shadcn/ui 방식 컴포넌트, framer-motion, lucide, Pretendard) |
| `services/platform/api/platform_api/` | 콘솔 API — Python Starlette. 화면 빌드(`web/dist`)도 함께 내보냄(포트 8088) |
| `services/platform/api/platform_api/menu.yaml` | **메뉴·권한·서비스 상태 목록** — 메뉴를 늘리거나 역할을 바꿀 때 여기만 고친다 |
| `services/platform/Dockerfile` | 2단계 빌드(화면 → API 이미지). 빌드 문맥은 저장소 루트 |
| `install/install.sh` | 설치 — 사전 점검 · `.env` · 빌드 · 기동 · 점검 |
| `tests/coverage/test_platform.py` | API 회귀 시험(Keycloak 없이 시험용 키로) |

토큰 검증은 대화 서버와 같은 코드(`services/ksxchat/ksxchat/auth.py`의 `Verifier`)를 쓴다. 범위(기업·사업장·공장)는 **토큰 클레임에서만** 정하고, 화면이 보낸 값으로 바꾸지 않는다.

```
브라우저 ──(Keycloak 로그인, PKCE: ksx-portal)──▶ Keycloak :8180
   │  Authorization: Bearer <토큰>
   ▼
platform :8088  /api/config · /api/me(역할별 메뉴) · /api/services(관리 역할) · 그 밖 = 화면(SPA)
   │  (P2~) 사용자 토큰을 그대로 MCP 도구·대화 서버에 → 범위 격리 유지
```

## 2. 설치·실행(사용자 PC, 단일 서버)

```bash
cd /c/work/ksx-platform
bash install/install.sh --check          # 사전 점검만(아무것도 바꾸지 않음)
bash install/install.sh                  # 설치·기동·점검 — 끝나면 http://localhost:8088
bash install/install.sh --verify         # 설치 후 점검만
```

- 이미 `.env`가 있으면 그대로 두고 새 키만 추가한다(`gen-secrets.sh --add-missing`).
- 기업 표시 이름은 `.env`의 `KSX_ENTERPRISE`(비우면 토큰의 enterpriseId). 처음 설치할 때 `--enterprise "<이름>"`으로 넣을 수도 있다.
- API 키는 설치 스크립트가 다루지 않는다. 필요할 때 `.env`에 클립보드로 넣는다(화면·로그·스크린숏에 내지 않음).
- 콘솔만 다시 빌드: `cd infra/docker-compose && docker compose up -d --build platform`

## 3. 화면 개발(핫 리로드)

```bash
cd services/platform/web
npm install                 # 처음 한 번
npm run dev                 # http://localhost:5173 — 저장하면 바로 반영, /api 는 :8088(compose의 platform)로 넘김
npm run typecheck           # 형식 검사만
npm run build               # 운영 빌드(dist/)
```

- Keycloak 클라이언트 `ksx-portal`의 돌아올 주소가 `http://localhost:*`라서 5173에서도 로그인된다.
- API를 compose 없이 띄우려면(4절) `PLATFORM_API=http://localhost:8088 npm run dev`.
- 경로 별칭 `@/` = `src/`.

| 폴더 | 내용 |
|---|---|
| `src/lib/auth.ts` | 로그인(oidc-client-ts) — 설정은 `/api/config`에서 받음 |
| `src/lib/api.ts` | API 호출(토큰 자동 첨부)·응답 형식 |
| `src/lib/session.tsx` | 로그인 사용자·메뉴 상태 |
| `src/components/Layout.tsx` | 사이드바(역할별 메뉴)·머리글(범위 배지·테마·사용자) |
| `src/components/ui/` | 버튼·카드·배지 등 기본 컴포넌트 |
| `src/pages/` | 화면. 준비 안 된 메뉴는 `Placeholder`(단계 표시) |

**새 화면 붙이기**: ① `menu.yaml`에 항목(id·path·icon·phase·roles) ② `src/pages/<화면>.tsx` ③ `src/App.tsx`의 `READY`에 `{ <id>: <화면> }` 추가. 아이콘 이름은 `src/components/Icon.tsx`.

## 4. API 개발

```bash
cd /c/work/ksx-platform
pip install -r services/platform/api/requirements.txt
PYTHONPATH=services/ksxchat:services/platform/api KSX_KC_PUBLIC=http://localhost:8180 python -m platform_api --port 8088
python tests/coverage/test_platform.py   # 회귀 시험
```

환경 변수: `KSX_KC_PUBLIC`(브라우저가 보는 Keycloak) · `KSX_KC_INTERNAL`(서명 키를 받을 주소) · `KSX_REALM` · `PLATFORM_CLIENT` · `PLATFORM_WEB` · `PLATFORM_MENU` · `KSX_ENTERPRISE` — 자세한 뜻은 `config.py` 머리말.

## 4-1. 콘솔 데이터·AI 에이전트(P2, 결정 #131)

```
화면 ──/api/tool {server, tool, args}──▶ platform ──토큰 그대로──▶ chat(ksxchat) /tool ──사용자 허브──▶ MCP 도구
화면 ──/api/chat {question, history}──▶ platform ──SSE 그대로──▶ chat /chat
```

- 콘솔 화면이 쓰는 도구는 `services/ksxchat/ksxchat/app.py`의 `CONSOLE_TOOLS`(결과가 정해진 전용 도구만, `sparql_query`·`sql_query` 제외). 범위는 대화와 같은 허브(토큰 클레임)로 적용된다.
- KPI 목록은 `/api/kpis`(get_kpi의 unknown_kpi 응답에 실린 카탈로그).
- 그래서 P2 화면(AI 에이전트·추론 사건·KPI)은 **대화 서버가 떠 있어야** 데이터가 보인다.

**실제 LLM API 없이 시험(결정 #122)** — 모의 LLM(OpenAI 호환)을 띄우고 대화 서버가 그쪽을 보게 한다.

```bash
cd infra/docker-compose
docker compose --profile chat up -d --build mockllm
KSX_LLM_URL=http://mockllm:8000/v1 docker compose --profile chat up -d --build chat
docker compose up -d --build platform
```

모의 LLM은 질문에 SOP·조항·문서·절차가 있으면 `search_docs`, 그 밖에는 `find_inferred_events`를 한 번 부르고, 결과에 근거 번호만 붙인 짧은 답(“모의 LLM 답”)을 낸다. 도구 호출·근거 패널·점검 표시까지 실제 흐름 그대로 시험된다.
실제 모델로 되돌리기: `docker compose --profile chat up -d chat`(KSX_LLM_URL 없이).

## 4-2. 대화 기록(#136)

- AI 에이전트 대화는 플랫폼 컨테이너의 SQLite 파일(`/data/platform.db`, 볼륨 `platform-data`)에 사용자별로 저장된다. 다시 빌드해도 남는다.
- API: `GET/POST /api/conversations`, `GET/PATCH/DELETE /api/conversations/{id}`, `POST /api/conversations/{id}/turns` — 소유자는 토큰(기업/사용자).
- 백업: `docker compose cp platform:/data/platform.db ./platform-backup.db` (대화에는 원장 값이 들어 있을 수 있다 — 백업 파일도 같은 보안 등급으로 보관).
- 개발 모드(compose 없이)는 `services/platform/data/platform.db`(git 제외) 또는 `PLATFORM_DATA`로 바꾼다.

## 4-3. 음성 입력(STT, 설계안 12절·결정 #138)

- 흐름: 질문창 마이크(또는 Ctrl+Shift+Space) → 녹음(webm/opus, 60초까지) → `POST /api/stt` → `stt` 서비스(Whisper) → 글을 **질문창에 채우기만**(받아쓰기 후 확인, #129). 브라우저 엔진은 화면 안에서 변환(Web Speech API).
- 엔진 고르기: 관리 › 시스템 › 음성 입력(STT) — Whisper · 브라우저 내장(외부 전송, 고르기 전 확인) · 끄기. 기본값은 `.env` `KSX_STT_ENGINE`, 화면에서 바꾸면 그 값(SQLite `setting`).
- 기록: `stt_log`에 엔진·경로(주/대체)·길이·처리 ms·성공만. **음성·받아쓴 글·사용자는 남기지 않는다.**
- 설치 서버 CPU로 켜기(처음엔 모델을 받느라 수 분):
  ```
  docker compose --profile stt up -d stt
  docker compose logs stt --tail 5        # "ksxstt: whisper · large-v3-turbo · cpu · 용어 N개"
  ```
  PC 메모리가 빠듯하면 `.env`에 `KSX_STT_MODEL=small`(빠르지만 인식률 낮음 — 평가 세트로 비교).
- 클라우드 GPU(기본 엔진, 12.2): 같은 이미지를 GPU용으로 빌드해 GPU 서버(RunPod 등, 한국 가까운 리전)에서 띄운다.
  ```
  docker build --build-arg GPU=1 -t ksx/stt:0.1-gpu services/stt
  # GPU 서버에서: -e KSX_STT_DEVICE=cuda -e KSX_STT_KEY=<키> -e KSX_STT_TERMS=… -p 8000:8000 -v <볼륨>:/models
  ```
  설치 서버 `.env`: `KSX_STT_URL=https://<GPU 주소>` · `KSX_STT_FALLBACK_URL=http://stt:8000` · `KSX_STT_KEY=<같은 키>` → 플랫폼을 다시 띄운다. GPU가 꺼져 있으면(연결 실패·502·503·504) CPU로 자동 전환하고 관리 화면에 "대체 사용" 수가 오른다. 키는 `.env`에만.
- 용어 사전: `mapping/<기업>/stt_terms.txt`(한 줄에 하나). `문장:` 줄과 한국어 낱말은 Whisper 앞말로, 코드(영문+숫자) 줄은 **코드 후보 목록**으로 쓴다(코드 나열을 앞말에 넣으면 한국어 낱말까지 영문으로 끌려감 — PC 확인, #139). P4에서 온톨로지 라벨·KPI·설비·품목·LOT 목록으로 자동 생성.
- 코드 후보: 받아쓴 코드가 목록에 없거나 표기가 다르면(DCM-83, DCM 02) 질문창 아래에 "코드 확인" 칩으로 비슷한 코드를 보여 주고, 눌러야 바꾼다(자동 치환 없음).
- 시간 표시: "받아쓰기 N초(변환 M초)" — N은 말을 멈춘 뒤 글이 채워질 때까지, M은 모델 변환만. 차이가 크면 업로드·디코드, M이 크면 CPU 한계(→ 클라우드 GPU).
- 평가: `mapping/<기업>/stt_eval/`(문장 100개, 녹음은 `audio/<화자-환경>/<id>.wav`) →
  `PYTHONPATH=services/stt python -m ksxstt eval --set mapping/impix/stt_eval --url http://localhost:8095 --out docs/STT_평가_<이름>.md`
  (CER·코드 정확도·지연 p50/p95를 합격 기준과 비교).
- 마이크는 **HTTPS나 localhost**에서만 열린다. 다른 PC에서 쓰려면 HTTPS 설정(P8).
- 시험: `tests/coverage/test_platform.py`(모의 엔진 — 엔진 설정 권한·대체 전환·키·크기 제한), CI는 stt 이미지를 Whisper tiny로 띄워 변환 경로 확인.

## 5. 문제 해결

**로그인 후 "연결할 수 없습니다 · Failed to fetch"** — 브라우저가 Keycloak 토큰 주소(:8180)를 부를 때 CORS로 막힌 것이다. `ksx-portal` 클라이언트의 웹 출처(webOrigins)에 콘솔 주소(`http://localhost:8088`, 개발 모드 `http://localhost:5173`)가 있어야 한다. 돌아올 주소가 `http://localhost:*`처럼 와일드카드이면 `+`(돌아올 주소에서 출처를 자동으로 만듦)가 출처를 만들지 못한다.
- 새 설치: `realm-ksx.json`에 반영되어 있음.
- 이미 realm을 가져온 Keycloak(realm 가져오기는 처음 기동할 때 한 번만): 실행 중인 Keycloak에 직접 고친다.

```bash
cd infra/docker-compose
MSYS_NO_PATHCONV=1 docker compose exec keycloak bash -c 'K=/opt/keycloak/bin/kcadm.sh; $K config credentials --server http://localhost:8080 --realm master --user "$KC_BOOTSTRAP_ADMIN_USERNAME" --password "$KC_BOOTSTRAP_ADMIN_PASSWORD" >/dev/null && ID=$($K get clients -r ksx -q clientId=ksx-portal --fields id --format csv --noquotes) && $K update clients/$ID -r ksx -s "webOrigins=[\"http://localhost:8088\",\"http://localhost:5173\"]" && $K get clients/$ID -r ksx --fields clientId,webOrigins'
```

- 서버 이름(예: `http://<서버>:8088`)으로 접속하면 그 주소도 webOrigins·돌아올 주소에 넣는다(P8 설치 패키지에서 자동화).

## 6. 규칙

- **G1**: 플랫폼 코드·메뉴에 특정 기업 값을 두지 않는다(시험 `test_g1_no_company_values`). 기업 값은 `mapping/<기업>/`·`.env`에.
- 권한은 Keycloak realm 역할로. 관리 그룹은 `admin_roles` 중 하나가 있어야 보이고, 항목별 `roles`로 다시 거른다. 서버 API도 같은 규칙으로 막는다(화면에서 숨기는 것만으로 끝내지 않음).
- 비밀값(API 키·비밀번호)은 화면·응답·로그에 내지 않는다. 서비스 상태 점검의 키 머리글도 서버 안에서만 쓴다.
- 커밋 전: `npm run build`(형식 검사 포함) + `python tests/coverage/test_platform.py`. CI(verify)가 같은 검사와 이미지 빌드·기동 점검을 한다.
- 실제 LLM API는 개발·시험에 쓰지 않는다(결정 #122) — 대화 배관은 모의 LLM으로.
