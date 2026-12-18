#!/usr/bin/env bash
# GPU 서버(RunPod Pod)에서 실행 — gpu.sh llm이 PC에서 복사해 부른다. vLLM(OpenAI 호환, 127.0.0.1:8000)으로 LLM 하나를 띄운다.
#   bash llm.sh <키>     키는 models.tsv(같은 폴더). 다른 모델이 떠 있으면 내리고 바꾼다.
#   가상환경 /workspace/venv-vllm(처음 1회 설치 수 분), 모델 /workspace/hf(볼륨 — 다음엔 내려받지 않음)
set -euo pipefail
W=/workspace/ksx-gpu; export HF_HOME=/workspace/hf
key="${1:?모델 키(models.tsv)}"
line=$(awk -F'\t' -v k="$key" '$1==k' "$W/models.tsv")
[ -n "$line" ] || { echo "[llm] models.tsv에 $key 없음:"; grep -v '^#' "$W/models.tsv" | cut -f1; exit 2; }
hf=$(echo "$line" | cut -f2); args=$(echo "$line" | cut -f3)
# 측정 환경 고정(원칙 F5, 결정 #76): vLLM 버전을 고정한다 — 전에는 "vllm>=0.27.1"이라 새 Pod마다 그날의 최신이 깔려
# 같은 코드·같은 문항에서 결과가 바뀌었다(2026-12-15 Q-SC04-06: 프롬프트·사전 동일, 08:32까지 4/4 → 09:10부터 0/4).
# 설치·내려받기 동안 유휴 자동 정지가 Pod를 멈추지 않게(결정 #81, 2026-12-16): gpu.sh up이 켠 유휴 정지(기본 30분)는
# 임베딩 요청만 세어, 네트워크 볼륨에서 30분 넘게 걸린 vLLM 설치 도중 Pod를 멈췄다("closed by remote host").
# 이 스크립트가 도는 동안 1분마다 last_request를 갱신한다(스크립트가 끝나면 함께 끝남 — 이후는 llm_activity·idle_stop이 맡음).
( while kill -0 $$ 2>/dev/null; do touch "$W/last_request"; sleep 60; done ) >/dev/null 2>&1 &
VLLM_VERSION=${VLLM_VERSION:-0.35.0}
# 가상환경 위치(결정 #81): /workspace가 네트워크 저장소(RunPod network volume, mfs)면 작은 파일 수만 개를 쓰는 pip 설치가 매우 느리다
# → VLLM_VENV=/root/venv-vllm(컨테이너 로컬 디스크 — Pod를 멈추면 지워져 다음에 다시 설치)로 바꿀 수 있다. 모델(HF_HOME)은 볼륨 그대로.
V=${VLLM_VENV:-/workspace/venv-vllm}
have=$([ -x $V/bin/python ] && $V/bin/python -c "import vllm; print(vllm.__version__)" 2>/dev/null || echo none)
if [ "$have" != "$VLLM_VERSION" ]; then
  echo "[llm] vLLM $VLLM_VERSION 설치(현재: $have — 5~10분)"
  [ -x $V/bin/python ] || python3 -m venv $V
  $V/bin/pip install -q -U pip
  $V/bin/pip install -q "vllm==$VLLM_VERSION"
fi
# FlashInfer는 KV 8비트 등 일부 조합의 커널을 처음 쓸 때 JIT로 빌드한다 — ninja가 PATH에 있어야 한다
# (⑥ 2026-12-10 RTX 6000 Ada·vLLM 0.35.0 qwen3.8-27b: "No such file or directory: 'ninja'"로 KV 캐시 초기화 실패)
[ -x $V/bin/ninja ] || $V/bin/pip install -q ninja
export PATH="$V/bin:$PATH"
$V/bin/python -c "import vllm, torch; print('[llm] vllm', vllm.__version__, 'torch', torch.__version__, torch.cuda.get_device_name(0))"
pkill -f "vllm serve" 2>/dev/null || true; sleep 3
# 디스크 확인(결정 #81, 2026-12-16): /workspace가 컨테이너 디스크 50GB뿐이라 gpt-oss-120b(약 65GB)를 36GB까지 받고
# "Engine core initialization failed"로만 멈췄다 — 받기 전에 모델 크기(models.tsv 4열, GB)와 남은 공간을 대조해 바로 알린다.
# set -euo pipefail: 아직 받지 않은 모델 폴더의 du 실패가 스크립트를 소리 없이 끝냈다(2026-12-16 16:21) — 각 값은 실패해도 0
need=$(echo "$line" | cut -f4 || true); need=${need:-0}
have_gb=$(df -BG --output=avail /workspace 2>/dev/null | tail -1 | tr -dc 0-9 || true); have_gb=${have_gb:-0}
got_gb=$( (du -s -BG "$HF_HOME/hub/models--${hf//\//--}" 2>/dev/null || true) | cut -f1 | tr -dc 0-9 || true); got_gb=${got_gb:-0}
if [ "$need" -gt 0 ] && [ $((have_gb + got_gb)) -lt $((need + 5)) ]; then
  echo "[llm] ⚠ 디스크 부족: $hf 약 ${need}GB 필요, /workspace 남은 ${have_gb}GB(받은 것 ${got_gb}GB) — Pod 볼륨 디스크를 늘린 뒤 다시(Edit Pod → Volume Disk, 마운트 /workspace)"
  df -h /workspace | tail -1; exit 3
fi
# 앞부분 캐시(결정 #78-4): 같은 조건 회차끼리 답이 같아지는지 끄고 켜서 본다 — PREFIX_CACHE=0이면 끈다(기본 켬)
if [ "${PREFIX_CACHE:-1}" = "0" ]; then PC=--no-enable-prefix-caching; else PC=--enable-prefix-caching; fi
MEM=${GPU_MEM:-0.80}      # 같은 GPU의 임베딩·재정렬(tei_compat, 약 3GB)을 위해 20% 남긴다
# 문맥 32k(④ 실측 2026-12-01: 16k에서 문서 검색 5회로 초과). 큰 모델·작은 GPU에서 KV가 모자라면 MAX_LEN=16384로
echo "[llm] $key = $hf  ($args) · 앞부분 캐시 $([ "$PC" = --enable-prefix-caching ] && echo 켬 || echo 끔)"
nohup env HF_HOME="$HF_HOME" $V/bin/vllm serve "$hf" --served-model-name "$key" --host 127.0.0.1 --port 8000 \
  --max-model-len "${MAX_LEN:-32768}" --gpu-memory-utilization "$MEM" --enable-auto-tool-choice $PC \
  --max-num-seqs "${MAX_SEQS:-16}" $args > "$W/llm.log" 2>&1 &
# 유휴 자동 정지와 함께: LLM 요청이 있으면 last_request를 갱신한다(임베딩 요청만 보던 것을 보완)
pkill -f "^bash .*/llm_activity[.]sh" 2>/dev/null || true   # 실행 형태로만 — 명령줄에 파일 이름이 든 ssh 셸 자신을 끄지 않게(2026-12-07)
nohup bash "$W/llm_activity.sh" >/dev/null 2>&1 &
# 유휴 자동 정지는 LLM만 올려도 반드시 켠다 — 전에는 gpu.sh up(임베딩)에서만 켜져, 임베딩을 PC로 옮긴 뒤
# llm만 올린 Pod가 3일 동안 켜져 있었다(2026-12-06). 정지 수단(runpodctl·Pod ID)이 없으면 크게 알린다.
pkill -f "^bash .*/idle_stop[.]sh" 2>/dev/null || true
nohup env IDLE_MIN="${IDLE_MIN:-30}" LAST_FILE="$W/last_request" bash "$W/idle_stop.sh" > "$W/idle.log" 2>&1 &
# RunPod 환경 변수(RUNPOD_POD_ID·RUNPOD_API_KEY 등)는 컨테이너(PID 1)에만 있고 ssh로 실행한 세션에는 없다 —
# 그래서 runpodctl stop pod가 Pod ID·키 없이 실패해 Pod가 3일 켜져 있었다(2026-12-07 실측). /etc/rp_environment → PID 1 순으로 읽는다.
rp_env() {
  if [ -z "${RUNPOD_POD_ID:-}" ] && [ -r /etc/rp_environment ]; then set -a; . /etc/rp_environment; set +a; fi
  if [ -z "${RUNPOD_POD_ID:-}" ] && [ -r /proc/1/environ ]; then
    { while IFS= read -r -d '' kv; do case "$kv" in RUNPOD_*=*) export "$kv" ;; esac; done < /proc/1/environ; } 2>/dev/null
  fi
}
rp_env                                  # 아래 판정이 자동 정지와 같은 환경을 본다
if command -v runpodctl >/dev/null && [ -n "${RUNPOD_POD_ID:-}" ]; then
  echo "[llm] 유휴 자동 정지 켜짐: ${IDLE_MIN:-30}분 무요청이면 Pod 정지(Pod $RUNPOD_POD_ID) — 끝나면 콘솔에서 Terminate"
else
  echo "[llm] ⚠ 유휴 자동 정지가 Pod를 멈출 수 없음(runpodctl 또는 RUNPOD_POD_ID 없음) — 끝나면 반드시 콘솔에서 Terminate"
fi
echo "[llm] 올리는 중(처음은 모델 받기 — 크기에 따라 5~20분) — 진행: tail -f $W/llm.log"
for i in $(seq 1 240); do
  if curl -fsS http://127.0.0.1:8000/v1/models >/dev/null 2>&1; then echo "[llm] 준비됨: $(curl -fsS http://127.0.0.1:8000/v1/models | head -c 200)"; nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv,noheader; exit 0; fi
  if ! pgrep -f "vllm serve" >/dev/null; then echo "[llm] vLLM이 멈춤:"; tail -30 "$W/llm.log"; exit 1; fi
  sleep 10
done
echo "[llm] 40분 안에 준비되지 않음:"; tail -30 "$W/llm.log"; exit 1
