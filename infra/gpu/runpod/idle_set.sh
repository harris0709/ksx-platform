#!/usr/bin/env bash
# 켜져 있는 Pod의 유휴 자동 정지 시간을 바꾼다(설치·LLM은 그대로) — gpu.sh idle <IP> <PORT> <분>.
# 회차를 이어서 돌리는 날, 분석·수정(40~60분) 사이에 Pod가 멈춰 GPU를 잃지 않게(2026-12-07).
# 이 파일 이름은 idle_stop과 달라야 한다 — 아래 pkill이 이 스크립트(ssh 셸)를 끄지 않게.
set -euo pipefail
W=/workspace/ksx-gpu
MIN="${1:?분}"
pkill -f "^bash .*/idle_stop[.]sh" 2>/dev/null || true
nohup env IDLE_MIN="$MIN" LAST_FILE="$W/last_request" bash "$W/idle_stop.sh" > "$W/idle.log" 2>&1 &
sleep 1
head -1 "$W/idle.log"
