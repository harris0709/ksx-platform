# ksxstt — 음성 입력(STT) 서비스

설계안 12절, 결정 #129·#130·#138. 콘솔(플랫폼) API `/api/stt`만 이 서비스를 부른다.

- `python -m ksxstt serve` — `GET /health`, `POST /transcribe`(본문 = 음성) → `{text, audio_s, ms, engine, model, device}`
- `python -m ksxstt eval --set mapping/<기업>/stt_eval --url …` — CER·코드 정확도·지연
- 설정: `ksxstt/engine.py` 머리말(KSX_STT_ENGINE·MODEL·DEVICE·COMPUTE·BEAM·TERMS·MAX_S), `KSX_STT_KEY`
- 이미지: CPU `docker build -t ksx/stt:0.1 services/stt`, GPU `--build-arg GPU=1`

음성은 저장하지 않는다. 기업 용어는 `mapping/<기업>/`에만(G1).
