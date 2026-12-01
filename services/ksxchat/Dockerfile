# S9 ④ 대화 서버(ksxchat) 실행 이미지 — 저장소를 /repo로 마운트(ksxmcp·ksxkg를 함께 쓴다). MCP 서버 5개는 이 컨테이너 안에서 세션마다 뜬다.
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt
ENV PYTHONPATH=/repo/services/ksxchat:/repo/services/ksxmcp:/repo/tools/ksxkg PYTHONUNBUFFERED=1 PYTHONUTF8=1
WORKDIR /repo
EXPOSE 8090
ENTRYPOINT ["python", "-m", "ksxchat"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8090"]
