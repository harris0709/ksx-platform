# S9 ③ MCP 도구 서버(ksxmcp) 실행 이미지 — 저장소를 /repo로 마운트해 그대로 실행(ksxkg 공통 모듈을 함께 쓴다)
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client \
 && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir "mcp>=1.9,<3" "jsonschema>=4.20" "PyYAML==6.0.2" "openpyxl==3.1.5"
ENV PYTHONPATH=/repo/services/ksxmcp:/repo/tools/ksxkg PYTHONUNBUFFERED=1 PYTHONUTF8=1
WORKDIR /repo
ENTRYPOINT ["python", "-m", "ksxmcp"]
