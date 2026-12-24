# 제조 AI 플랫폼 콘솔(화면 + API) — 빌드 문맥은 저장소 루트(compose: context ../.., dockerfile services/platform/Dockerfile)
#   1단계: React 화면 빌드(web/dist)  2단계: Python API가 화면과 /api를 함께 내보냄(포트 8088)
FROM node:22-slim AS web
WORKDIR /web
COPY services/platform/web/package.json services/platform/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY services/platform/web/ ./
RUN npm run build

FROM python:3.12-slim
COPY services/platform/api/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
WORKDIR /app
# 토큰 검증은 대화 서버와 같은 코드(ksxchat.auth)를 쓴다 — 같은 realm·같은 기본 거부 규칙
COPY services/ksxchat/ksxchat/__init__.py services/ksxchat/ksxchat/auth.py ./ksxchat/
COPY services/platform/api/platform_api ./platform_api
COPY --from=web /web/dist ./web/dist
ENV PLATFORM_WEB=/app/web/dist PYTHONUNBUFFERED=1 PYTHONUTF8=1
RUN useradd -r -u 10001 app && mkdir -p /data && chown app /data      # 대화 기록(볼륨 platform-data)
ENV PLATFORM_DATA=/data/platform.db
USER app
EXPOSE 8088
HEALTHCHECK --interval=15s --timeout=3s --retries=5 CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8088/api/health',timeout=2)"
ENTRYPOINT ["python", "-m", "platform_api"]
