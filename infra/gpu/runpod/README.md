# GPU 서버 — RunPod (S9 D-1)

S9 개발·검증용 GPU는 RunPod 시간제로 쓴다(`mapping/impix/S9_판단사항_결정카드.md` D-1). GPU 서버는 **계산만** 맡고,
원장 DB·Fuseki·AGE·Qdrant·소스는 PC에 그대로 둔다. PC ↔ GPU는 SSH 터널(공개 포트 없음).

| 항목 | 값 |
|---|---|
| GPU | 개발: 재고 있는 24GB GPU(RTX 3090·4090·L4 등) / 검증: 48GB급 Ada(L40S, 재고 없으면 RTX 6000 Ada) — 모두 Any region, 볼륨 없이(D-1, 2026-12-10) |
| 데이터센터 | US-TX-3 |
| 디스크 | 네트워크 볼륨은 쓰지 않는다(2026-12-10 삭제 — US-TX-3 재고가 없어 거의 못 쓰고 요금만 나감). **Container Disk: 24GB 단계 100GB, 48GB 단계 200GB**(2단계 원본 모델 50~70GB씩). 가상환경 /workspace/venv-vllm, 모델 /workspace/hf — Pod를 지우면 함께 없어진다 |
| Pod 템플릿 | RunPod 공식 PyTorch(SSH 내장), TCP 22 노출 |
| 서버 | `tei_compat.py` — TEI 형식 /embed(bge-m3)·/rerank(bge-reranker-v2-m3), 127.0.0.1:8082 |
| 안전장치 | 선불(자동 결제 끔)·잔액 알림 $20·유휴 30분 자동 정지(`idle_stop.sh`) |

## 쓰는 순서 (PC, MSYS2 UCRT64, 저장소 최상위)

1. RunPod 콘솔 → Pods → Deploy → 템플릿 **Runpod PyTorch**, Region **Any region**, 볼륨 없음, GPU 1개, **On-Demand**, **Container Disk 100GB(24GB 단계)·200GB(48GB 단계)** → Deploy. 계정의 SSH 키가 자동으로 들어간다.
2. Pod → **Connect** → "SSH over exposed TCP"의 `root@<IP> -p <PORT>`를 확인.
3. 설치·예열: `bash infra/gpu/runpod/gpu.sh up <IP> <PORT>` (처음 수 분 — 모델 약 5GB 받기, 이후 1분)
4. 새 창에서 터널: `bash infra/gpu/runpod/gpu.sh tunnel <IP> <PORT>` (열어 둔다)
5. 확인: `bash infra/gpu/runpod/gpu.sh check`
6. 도구가 GPU를 쓰게: `export EMBED_URL=http://host.docker.internal:8082 RERANK_URL=http://host.docker.internal:8082`
   → `cd infra/docker-compose && docker compose --profile tools run --rm -e S5_PLAN -e EMBED_URL -e RERANK_URL s5-tools sync`
7. 끝나면 **⋮ → Terminate Pod**(Stop 아님 — 멈춘 Pod도 디스크 요금이 나간다). 잊어도 30분 유휴면 스스로 멈춘다(그 뒤 Terminate).
   - 대화 AI(S9)만 쓸 때(임베딩은 PC): 3 대신 `gpu.sh llm <IP> <PORT> <모델 키>` — **유휴 자동 정지도 함께 켜진다**(2026-12-06부터).
     출력에 `⚠ 유휴 자동 정지가 Pod를 멈출 수 없음`이 보이면 자동 정지가 동작하지 않으니 끝날 때 반드시 직접 Terminate.
   - 확인: `gpu.sh log <IP> <PORT>`의 `---` 아래(idle.log) 첫 줄 "유휴 자동 정지 시작"
   - 회차를 이어 돌리는 날: `IDLE_MIN=120 bash infra/gpu/runpod/gpu.sh llm <IP> <PORT> gpt-oss-20b`(10~240분), 켜 둔 Pod는 `gpu.sh idle <IP> <PORT> 120`.
     대화 서버·검사·도구를 고친 다음 회차는 Pod를 그대로 두고 PC에서 `git pull` → `docker compose --profile chat up -d --build chat` → 평가만.
   - 볼륨 없이 띄운 Pod는 가상환경·모델이 없어 `llm` 첫 실행이 15~20분(vLLM 설치 + 모델 받기) — 정상

## 종료 점검표 (개발·검증 끝날 때 — D-1)
결과가 PC·GitHub에 있는지 → (미세조정했다면) 결과물 내려받기 → Pod 삭제 → SSH 키 회수(Credentials) → 다음 달 청구서 0 확인.

## 문제 해결
| 증상 | 원인 | 해결 |
|---|---|---|
| Pod를 켤 수 없음(재고 없음) | L40S 소진 | 같은 Ada 48GB인 RTX 6000 Ada로(설정·8비트 그대로). Ampere(A6000·A40)는 8비트 연산 미지원이라 속도 비교 제외 |
| `No space left on device`(모델 받기) | Container Disk 부족 | Pod Edit에서 Container Disk를 늘리거나, 측정 끝난 모델을 HF 캐시에서 지운다(`scan_cache_dir().delete_revisions`) |
| `gpu.sh up` 접속 거부 | Pod가 아직 뜨는 중 / TCP 22 미노출 | 1~2분 뒤 다시, 템플릿에 TCP 22 노출 확인 |
| 도구에서 `임베딩 서버 접속 실패 host.docker.internal` | 터널이 127.0.0.1에만 열림 | `GPU_BIND=0.0.0.0 bash …/gpu.sh tunnel …`(Windows 방화벽 허용 확인) |
| 30분 뒤 Pod가 멈춤 | 유휴 자동 정지(정상) | 콘솔에서 Start → `gpu.sh up` 다시(1분) |
| 회차 사이(분석·수정 40~60분)에 Pod가 멈추고, 다시 켜려니 "GPU가 더 이상 없음" | 30분 유휴 정지 뒤 다른 사용자가 GPU를 가져감(2026-12-07) | 회차를 이어 돌리는 날은 정지 시간을 늘려 Pod를 살려 둔다: 처음에 `IDLE_MIN=120 gpu.sh llm …`, 켜져 있는 Pod는 `gpu.sh idle <IP> <PORT> 120`(10~240분). 다음 회차는 `up`·`llm` 없이 PC에서 `git pull` → 대화 서버 빌드 → 평가. 하루 끝에 Terminate |
| Pod가 며칠 켜져 있음(2026-12-06 실측 3일·약 $66) | **ssh로 실행한 스크립트에는 RunPod 환경 변수(RUNPOD_POD_ID·RUNPOD_API_KEY)가 없어 `runpodctl stop pod`가 실패**(2026-12-07 확인 — 값은 컨테이너 PID 1·`/etc/rp_environment`에만). 또 `gpu.sh llm`만 쓰면 자동 정지가 켜지지 않았고, 요청이 없으면 유휴가 0분으로 셌다 | 모두 고침 — 자동 정지가 `/etc/rp_environment`→PID 1에서 값을 읽고, `llm`도 자동 정지를 켜며, 시작 시각부터 센다. `gpu.sh log`의 idle.log 첫 줄에 Pod ID가 `?`가 아닌지 확인. 경고(⚠)가 나오면 직접 Terminate |
| `gpu.sh up`·`llm`이 `Warning: Permanently added` 뒤 멈춤 | Pod 이미지에 따라 SFTP가 없어 최신 scp가 대기(2026-12-06), `scp -O`도 대기(2026-12-07) | 파일 보내기를 scp 대신 `tar --no-same-owner` + ssh로 — 예전 스크립트면 Ctrl+C 후 `git pull` |
| 평가에서 `LLM 접속 실패 … Network is unreachable` | 터널을 열기 전에 평가 시작 | 창 B 터널(`GPU_BIND=0.0.0.0`)을 먼저 열고 `llmcheck` 후 평가 — 이제 그 문항만 '환경'으로 적고 계속 |
