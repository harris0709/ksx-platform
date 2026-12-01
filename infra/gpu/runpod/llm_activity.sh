#!/usr/bin/env bash
# LLM 요청이 있으면 last_request를 갱신 — 유휴 자동 정지(idle_stop.sh)가 LLM 사용 중에 Pod를 멈추지 않게.
LAST=${LAST_FILE:-/workspace/ksx-gpu/last_request}
prev=""
while sleep 30; do
  m=$(curl -fsS http://127.0.0.1:8000/metrics 2>/dev/null | grep -E '^vllm:(request_success_total|num_requests_running)' | awk '{s+=$NF} END {print s}')
  if [ -n "$m" ] && [ "$m" != "$prev" ]; then touch "$LAST"; prev=$m; fi
done
