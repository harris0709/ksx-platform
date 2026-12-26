# 음성 입력(STT) 서비스 — Whisper(faster-whisper). 설계안 12절, 결정 #129·#130.
#   CPU(설치 서버, 기본 대체):  docker build -t ksx/stt:0.1 services/stt
#   GPU(클라우드 GPU, 기본 엔진): docker build --build-arg GPU=1 -t ksx/stt:0.1-gpu services/stt
# 모델은 처음 뜰 때 받아 /models(볼륨)에 둔다. 음성은 저장하지 않는다.
FROM python:3.12-slim
ARG GPU=0
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && if [ "$GPU" = "1" ]; then pip install --no-cache-dir nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"; fi
ENV LD_LIBRARY_PATH=/usr/local/lib/python3.12/site-packages/nvidia/cublas/lib:/usr/local/lib/python3.12/site-packages/nvidia/cudnn/lib \
    HF_HOME=/models PYTHONUNBUFFERED=1 PYTHONUTF8=1
COPY ksxstt /app/ksxstt
WORKDIR /app
RUN useradd -m -u 10001 app && mkdir -p /models && chown app /models
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=600s CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=4)"
ENTRYPOINT ["python", "-m", "ksxstt"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
