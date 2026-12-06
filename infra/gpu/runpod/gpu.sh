#!/usr/bin/env bash
# PC(MSYS2 UCRT64)에서 GPU 서버(RunPod Pod) 다루기 — Windows OpenSSH를 쓴다.
#   bash infra/gpu/runpod/gpu.sh up     <IP> <PORT>   # 서버 파일 복사 → 설치·예열(처음 수 분, 이후 1분)
#   bash infra/gpu/runpod/gpu.sh tunnel <IP> <PORT>   # PC 127.0.0.1:8082 → Pod 8082 (창을 열어 둔다, Ctrl+C로 끊음)
#   bash infra/gpu/runpod/gpu.sh check                # 터널로 /health·임베딩·재정렬 한 번씩
#   bash infra/gpu/runpod/gpu.sh log    <IP> <PORT>   # 서버·유휴 정지 로그
#   bash infra/gpu/runpod/gpu.sh llm    <IP> <PORT> <키>   # vLLM으로 LLM 올리기(키: models.tsv, S9 ④) — 터널은 8000도 연다
#   bash infra/gpu/runpod/gpu.sh llmcheck              # 터널로 /v1/models·도구 호출 한 번
# IP·PORT: RunPod 콘솔 → Pod → Connect → "SSH over exposed TCP"의 root@<IP> -p <PORT>
set -euo pipefail
OSSH=/c/Windows/System32/OpenSSH
SSH="$OSSH/ssh.exe"; SCP="$OSSH/scp.exe"   # scp -O: 구식(SCP) 방식 — SFTP가 없는 Pod에서 최신 scp가 멈췄다(2026-12-06)
[ -x "$SSH" ] || { SSH=ssh; SCP=scp; }
KEY="${RUNPOD_KEY:-${USERPROFILE:-$HOME}/.ssh/runpod_ed25519}"
HERE="$(cd "$(dirname "$0")" && pwd)"
LPORT="${GPU_LOCAL_PORT:-8082}"
BIND="${GPU_BIND:-127.0.0.1}"   # 도커 컨테이너가 host.docker.internal로 못 붙으면 GPU_BIND=0.0.0.0 (방화벽 확인)
opts=(-i "$KEY" -o StrictHostKeyChecking=accept-new -o ServerAliveInterval=30)
cmd="${1:-}"; ip="${2:-}"; port="${3:-}"
need() { [ -n "$ip" ] && [ -n "$port" ] || { echo "사용: $0 $cmd <IP> <PORT>"; exit 2; }; }
case "$cmd" in
  up)
    need
    "$SSH" "${opts[@]}" -p "$port" "root@$ip" "mkdir -p /workspace/ksx-gpu"
    "$SCP" -O "${opts[@]}" -P "$port" "$HERE/tei_compat.py" "$HERE/setup.sh" "$HERE/idle_stop.sh" "root@$ip:/workspace/ksx-gpu/"
    "$SSH" "${opts[@]}" -p "$port" "root@$ip" "bash /workspace/ksx-gpu/setup.sh"
    echo "다음: bash $0 tunnel $ip $port  (새 창에서, 열어 둔 채로)";;
  tunnel)
    need
    echo "터널 $BIND:$LPORT → Pod 8082 (Ctrl+C로 끊음). 도구는 EMBED_URL=http://host.docker.internal:$LPORT 로 붙는다"
    echo "        LLM(있으면) $BIND:${LLM_PORT:-8000} → Pod 8000 — 대화 서버는 KSX_LLM_URL=http://host.docker.internal:${LLM_PORT:-8000}/v1"
    exec "$SSH" "${opts[@]}" -N -L "$BIND:$LPORT:127.0.0.1:8082" -L "$BIND:${LLM_PORT:-8000}:127.0.0.1:8000" -p "$port" "root@$ip";;
  llm)
    need; key="${4:?모델 키 — infra/gpu/runpod/models.tsv}"
    "$SSH" "${opts[@]}" -p "$port" "root@$ip" "mkdir -p /workspace/ksx-gpu"
    "$SCP" -O "${opts[@]}" -P "$port" "$HERE/llm.sh" "$HERE/llm_activity.sh" "$HERE/idle_stop.sh" "$HERE/models.tsv" "root@$ip:/workspace/ksx-gpu/"
    "$SSH" "${opts[@]}" -p "$port" "root@$ip" "bash /workspace/ksx-gpu/llm.sh $key";;
  llmcheck)
    curl -fsS "http://127.0.0.1:${LLM_PORT:-8000}/v1/models"; echo
    curl -fsS -H 'Content-Type: application/json' "http://127.0.0.1:${LLM_PORT:-8000}/v1/chat/completions" -d '{"model":"'"$(curl -fsS http://127.0.0.1:${LLM_PORT:-8000}/v1/models | python -c "import json,sys; print(json.load(sys.stdin)['data'][0]['id'])")"'","messages":[{"role":"user","content":"What is the PPM of operation A200 in 2026-10? Use the tool."}],"tools":[{"type":"function","function":{"name":"get_kpi","description":"KPI value","parameters":{"type":"object","properties":{"kpi":{"type":"string"},"period":{"type":"string"}},"required":["kpi"]}}}],"max_tokens":1500,"reasoning_effort":"low"}' \
      | python -c "import json,sys; m=json.load(sys.stdin)['choices'][0]['message']; print('도구 호출:', [(c['function']['name'], c['function']['arguments']) for c in m.get('tool_calls') or []] or ('없음 — 내용: %r / 추론: %r' % (m.get('content'), (m.get('reasoning_content') or m.get('reasoning') or '')[:200])))";;
  check)   # 본문의 한글은 \u 표기 — Windows curl이 명령줄 한글을 UTF-8이 아닌 코드페이지로 보내 400이 났다
    curl -fsS "http://127.0.0.1:$LPORT/health"; echo
    curl -fsS -H 'Content-Type: application/json' -d '{"inputs":["\uae08\ud615\uc628\ub3c4 \uc0c1\ud55c \ucd08\uacfc"]}' "http://127.0.0.1:$LPORT/embed" \
      | python -c "import json,sys; v=json.load(sys.stdin); print('임베딩', len(v), 'x', len(v[0]))"
    curl -fsS -H 'Content-Type: application/json' -d '{"query":"\uae08\ud615\uc628\ub3c4 \uc0c1\ud55c","texts":["\uc124\ube44 \ud30c\ub77c\ubbf8\ud130 \uae08\ud615\uc628\ub3c4","\ud488\uc9c8\ube44\uc6a9"]}' "http://127.0.0.1:$LPORT/rerank"; echo;;
  log)
    need
    "$SSH" "${opts[@]}" -p "$port" "root@$ip" "tail -20 /workspace/ksx-gpu/server.log; echo ---; tail -5 /workspace/ksx-gpu/idle.log; nvidia-smi --query-gpu=name,memory.used,memory.total,utilization.gpu --format=csv";;
  *) sed -n "2,10p" "$0"; exit 2;;
esac
