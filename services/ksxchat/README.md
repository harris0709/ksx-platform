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
| ① 해석 | 명사 후보(벡터 색인 noun_cards) + 기준 시각("오늘"·"이번 달"·"지난달")·사용자 범위를 시스템 지시에 |
| ② 도구 루프 | LLM이 도구 선택(전용 도구 우선 규칙) → 결과를 보고 다음 도구, 최대 6단계 |
| ③ 근거 조합 | 도구 결과마다 [R번호], LLM에는 40행·6,000자 상한(전체는 화면·기록) |
| ④ 답변 | 도구 호출 없는 턴이 답변 — 스트리밍(첫 글자 시각 측정) |
| ⑤ 검사 | 수치가 도구 결과에 있는지·수치 문장에 근거 번호·결과 없이 단정 금지 → 실패 시 이유 붙여 1회 재생성 → 그래도 실패면 "확정하지 못함" |
| ⑥ 기록 | `out/chat/{날짜}.jsonl` — 질문·범위·도구 호출·검사·지연 |

## 실행 (PC, `infra/docker-compose`)

1. GPU 서버에 LLM 올리기(개발 24GB Pod): `bash infra/gpu/runpod/gpu.sh up <IP> <PORT>` → `bash infra/gpu/runpod/gpu.sh llm <IP> <PORT> gpt-oss-20b`
2. 새 창에서 터널(8082 임베딩 + 8000 LLM): `GPU_BIND=0.0.0.0 bash infra/gpu/runpod/gpu.sh tunnel <IP> <PORT>` → `bash infra/gpu/runpod/gpu.sh llmcheck`
3. Keycloak을 띄우고(`docker compose up -d keycloak`) 대화 서버: `docker compose --profile chat up -d --build chat` → http://localhost:8090 (dev-p1 · dev-p2 · dev-onto)
4. 평가(개발 세트): `docker compose --profile chat run --rm chat eval --set dev --limit 30` → `out/eval/*.md`
5. 모델 바꾸기: `gpu.sh llm … qwen3.5-9b` → `KSX_LLM_MODEL=qwen3.5-9b docker compose --profile chat up -d chat`
6. 끝나면 RunPod 콘솔에서 **Terminate**(30분 유휴면 스스로 멈춤)

명령줄 한 건: `docker compose --profile chat run --rm chat ask "10월 공정별 PPM은?" --plants P1`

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
