# STT 평가 세트 — IMPIX (설계안 12.1, 결정 #130)

엔진·모델·설정을 **우리 질문**으로 비교해 기본값을 정한다. 합격 기준: CER ≤ 5% · 코드 정확도 ≥ 95% · 지연 p50 ≤ 0.8초 · p95 ≤ 1.5초.

## 녹음 방법

- 문장: `sentences.yaml` 100개(코드 포함 40개). 문장 그대로 평소 말투로 읽는다(코드는 현장에서 부르는 방식대로 — 예: "디씨엠 공이").
- 화자 3명 이상 × 환경 2가지(사무실·현장 소음).
- 파일: `audio/<화자-환경>/<id>.wav` (예: `audio/s1-office/q001.wav`, `audio/s2-floor/q061.webm`). 16kHz 이상, 모노.
- 녹음은 기업 데이터다(G1) — 이 폴더에만 두고, 화자 동의를 받는다. 저장소에 올릴지(용량·동의)는 기업과 정한다.

## 측정

```
docker compose --profile stt up -d stt
PYTHONPATH=services/stt python -m ksxstt eval --set mapping/impix/stt_eval --url http://localhost:8095 --out docs/STT_평가_cpu-turbo.md
```

클라우드 GPU는 `--url`을 그쪽 주소로, `--key`(또는 `KSX_STT_KEY`)를 함께. 결과 보고서는 `docs/`에 둔다.
