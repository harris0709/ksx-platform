#!/usr/bin/env bash
# 유휴 자동 정지(D-1 안전장치) — 마지막 요청 뒤 IDLE_MIN분(기본 30) 동안 요청이 없으면 Pod를 멈춘다.
#   멈춤(stop)은 GPU 과금을 끊고 /workspace(네트워크 볼륨)는 남긴다. 실패하면 로그만 남기고 잔액 알림($20)에 맡긴다.
# RunPod 환경 변수(RUNPOD_POD_ID·RUNPOD_API_KEY 등)는 컨테이너(PID 1)에만 있고 ssh로 실행한 세션에는 없다 —
# 그래서 runpodctl stop pod가 Pod ID·키 없이 실패해 Pod가 3일 켜져 있었다(2026-12-07 실측). /etc/rp_environment → PID 1 순으로 읽는다.
rp_env() {
  if [ -z "${RUNPOD_POD_ID:-}" ] && [ -r /etc/rp_environment ]; then set -a; . /etc/rp_environment; set +a; fi
  if [ -z "${RUNPOD_POD_ID:-}" ] && [ -r /proc/1/environ ]; then
    { while IFS= read -r -d '' kv; do case "$kv" in RUNPOD_*=*) export "$kv" ;; esac; done < /proc/1/environ; } 2>/dev/null
  fi
}
rp_env
IDLE_MIN=${IDLE_MIN:-30}
LAST=${LAST_FILE:-/workspace/ksx-gpu/last_request}
# 시작 시각부터 센다 — 요청이 한 번도 없으면 기록 파일이 없어 유휴가 늘 0분이었다(2026-12-06: Pod 3일 켜짐의 한 원인)
touch "$LAST"
echo "$(date -Is) 유휴 자동 정지 시작 — ${IDLE_MIN}분 무요청이면 정지(Pod ${RUNPOD_POD_ID:-?}, runpodctl $(command -v runpodctl >/dev/null && echo 있음 || echo 없음))"
while true; do
  sleep 60
  now=$(date +%s); [ -f "$LAST" ] || touch "$LAST"; last=$(stat -c %Y "$LAST")
  idle=$(( (now - last) / 60 ))
  if [ "$idle" -ge "$IDLE_MIN" ]; then
    echo "$(date -Is) 유휴 ${idle}분 — Pod 정지 요청(${RUNPOD_POD_ID:-?})"
    if command -v runpodctl >/dev/null && [ -n "${RUNPOD_POD_ID:-}" ] && runpodctl stop pod "$RUNPOD_POD_ID"; then exit 0; fi
    echo "$(date -Is) 정지 실패 — runpodctl·RUNPOD_POD_ID 확인 필요. 콘솔에서 직접 멈추세요"; sleep 600
  fi
done
