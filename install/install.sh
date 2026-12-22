#!/usr/bin/env bash
# 제조 AI 플랫폼 설치(설계안 5절, 결정 #123·#124 — 단일 서버 docker compose, 설치 1개 = 기업 1개)
#
#   bash install/install.sh               사전 점검 → 비밀값(.env) → 빌드 → 기동 → 점검
#   bash install/install.sh --check       사전 점검만(아무것도 바꾸지 않음)
#   bash install/install.sh --verify      설치 후 점검만(서비스 상태·콘솔 응답)
#   옵션 --enterprise "<표시 이름>"        콘솔에 보일 기업 이름(.env KSX_ENTERPRISE, 처음 설치할 때만 씀)
#
# API 키(ANTHROPIC_API_KEY 등)는 이 스크립트가 다루지 않는다. 필요할 때 .env 에 직접(클립보드로) 넣는다 — 화면·로그에 내지 않음.
# 데모 데이터 적재(S3~S9 전체 실행)는 P3 worker 이후 이 스크립트의 --demo 로 붙인다.
set -uo pipefail
export MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL="*"   # Windows(Git Bash·MSYS2) 경로 변환 방지
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DC="$ROOT/infra/docker-compose"
MODE=install ENTERPRISE=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --check) MODE=check ;;
    --verify) MODE=verify ;;
    --enterprise) ENTERPRISE="${2:-}"; shift ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) echo "알 수 없는 옵션: $1"; exit 2 ;;
  esac
  shift
done

# 기본으로 뜨는 서비스(프로필 없는 것). 임베딩(ai)·대화(chat)·도구(tools)·원천 시뮬레이터(sim)는 필요할 때 따로 켠다.
CORE=(postgres kafka airflow-init airflow-webserver airflow-scheduler fuseki ontop qdrant keycloak opa platform)
PORTS=(5432 29092 8080 3030 8081 6333 8180 9000 8181 8088)
NEED_MEM_GB=12 NEED_DISK_GB=20

ok=0 warn=0 fail=0
pass() { printf '  [OK]   %s\n' "$1"; ok=$((ok+1)); }
note() { printf '  [주의] %s\n' "$1"; warn=$((warn+1)); }
bad()  { printf '  [실패] %s\n' "$1"; fail=$((fail+1)); }

port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

precheck() {
  echo "1) 사전 점검"
  if command -v docker >/dev/null 2>&1; then pass "docker $(docker version --format '{{.Client.Version}}' 2>/dev/null | head -1)"; else bad "docker 없음 — Docker Desktop(또는 Docker Engine) 설치"; fi
  if docker info >/dev/null 2>&1; then pass "docker 엔진 실행 중"; else bad "docker 엔진이 응답하지 않음 — Docker Desktop을 켜 주세요"; fi
  local cv; cv=$(docker compose version --short 2>/dev/null)
  if [[ -n "$cv" ]]; then pass "docker compose $cv"; else bad "docker compose(v2) 없음"; fi
  local mem; mem=$(docker info --format '{{.MemTotal}}' 2>/dev/null | tr -cd '0-9')
  mem=$(( ${mem:-0} / 1024 / 1024 / 1024 ))
  if (( mem >= NEED_MEM_GB )); then pass "docker 메모리 ${mem}GB"; else note "docker 메모리 ${mem}GB — ${NEED_MEM_GB}GB 이상 권장(Docker Desktop › Resources)"; fi
  local disk; disk=$(df -Pk "$ROOT" 2>/dev/null | awk 'NR==2{print int($4/1024/1024)}')
  if (( ${disk:-0} >= NEED_DISK_GB )); then pass "디스크 여유 ${disk}GB"; else note "디스크 여유 ${disk:-?}GB — ${NEED_DISK_GB}GB 이상 권장"; fi
  local running; running=$(cd "$DC" && docker compose ps --services --status running 2>/dev/null | tr '\n' ' ')
  local busy=()
  for p in "${PORTS[@]}"; do port_busy "$p" && busy+=("$p"); done
  if (( ${#busy[@]} == 0 )); then pass "포트 비어 있음(${PORTS[*]})"
  elif [[ -n "$running" ]]; then note "포트 사용 중(${busy[*]}) — 이미 실행 중인 플랫폼이면 정상(실행 중: ${running})"
  else bad "포트 사용 중(${busy[*]}) — 다른 프로그램을 끄거나 docker-compose.yml 의 포트를 바꿔 주세요"; fi
}

secrets() {
  echo "2) 비밀값(.env)"
  if [[ -f "$DC/.env" ]]; then
    bash "$ROOT/infra/scripts/gen-secrets.sh" --add-missing | sed 's/^/  /'
    pass ".env 유지(새 키만 추가)"
  else
    bash "$ROOT/infra/scripts/gen-secrets.sh" | sed 's/^/  /' && pass ".env 생성(무작위 비밀번호)" || { bad ".env 생성 실패"; return; }
  fi
  if [[ -n "$ENTERPRISE" ]]; then
    if grep -q '^KSX_ENTERPRISE=$' "$DC/.env"; then
      local tmp; tmp=$(mktemp)
      awk -v v="$ENTERPRISE" '/^KSX_ENTERPRISE=$/{print "KSX_ENTERPRISE=" v; next}{print}' "$DC/.env" > "$tmp" && cat "$tmp" > "$DC/.env"; rm -f "$tmp"
      pass "기업 표시 이름: $ENTERPRISE"
    else
      note "KSX_ENTERPRISE 가 이미 있어 바꾸지 않음(.env 에서 직접 고치세요)"
    fi
  fi
}

up() {
  echo "3) 빌드·기동(처음에는 이미지 받기로 10분 이상 걸릴 수 있음)"
  (cd "$DC" && docker compose up -d --build "${CORE[@]}") || { bad "docker compose up 실패 — 위 메시지를 확인"; return; }
  pass "서비스 기동 요청"
}

wait_healthy() {
  echo "4) 상태 기다리기(최대 5분)"
  local svc st deadline=$((SECONDS + 300))
  for svc in postgres keycloak platform; do
    while :; do
      st=$(cd "$DC" && docker compose ps --format '{{.Health}}' "$svc" 2>/dev/null)
      [[ "$st" == "healthy" ]] && { pass "$svc healthy"; break; }
      (( SECONDS > deadline )) && { bad "$svc ${st:-not running}"; break; }
      sleep 5
    done
  done
}

verify() {
  echo "5) 점검"
  bash "$ROOT/infra/scripts/healthcheck.sh" | sed 's/^/  /'
  if curl -fsS http://localhost:8088/api/health >/dev/null 2>&1; then pass "콘솔 API :8088"; else bad "콘솔 API :8088 응답 없음"; fi
  if curl -fsS http://localhost:8088/ | grep -q '<div id="root">'; then pass "콘솔 화면 :8088"; else bad "콘솔 화면 :8088"; fi
}

case "$MODE" in
  check) precheck ;;
  verify) verify ;;
  install)
    precheck
    if (( fail > 0 )); then echo; echo "사전 점검 실패 ${fail}건 — 고친 뒤 다시 실행하세요."; exit 1; fi
    secrets; up; wait_healthy; verify ;;
esac

echo
echo "결과: OK ${ok} · 주의 ${warn} · 실패 ${fail}"
if [[ "$MODE" == install && $fail -eq 0 ]]; then
  echo "콘솔: http://localhost:8088  (개발 사용자 dev-onto 등 · 비밀번호는 .env 의 KSX_DEV_USER_PASSWORD)"
fi
(( fail == 0 ))
