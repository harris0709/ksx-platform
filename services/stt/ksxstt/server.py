"""stt 서비스 HTTP — 콘솔(플랫폼) API만 부른다. 화면이 직접 부르지 않는다.

  GET  /health       {status, engine, model, device, terms}
  POST /transcribe   본문 = 음성(webm·ogg·wav 등 아무 형식) → {text, audio_s, ms, engine, model, device}

  KSX_STT_KEY  있으면 요청 머리글 x-stt-key가 같아야 한다(클라우드 GPU처럼 밖에 열 때 필수). 키는 .env에만.
"""
from __future__ import annotations

import hmac
import os

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from .engine import AudioError, Settings, make

MAX_BYTES = 4 * 1024 * 1024    # 60초 opus는 1MB 안팎 — 넉넉히


def build(engine=None, key: str | None = None) -> Starlette:
    s = Settings.from_env()
    eng = engine or make(s)
    key = os.environ.get("KSX_STT_KEY", "") if key is None else key

    def authorized(request: Request) -> bool:
        return not key or hmac.compare_digest(request.headers.get("x-stt-key", ""), key)

    async def health(_: Request) -> Response:
        return JSONResponse({"status": "ok", "engine": eng.name, "model": eng.model, "device": eng.device, "terms": len(getattr(eng, "s", s).terms)})

    async def transcribe(request: Request) -> Response:
        if not authorized(request):
            return JSONResponse({"error": "키가 맞지 않습니다"}, status_code=401)
        body = await request.body()
        if len(body) > MAX_BYTES:
            return JSONResponse({"error": "음성이 너무 큽니다"}, status_code=413)
        try:
            return JSONResponse(await run_in_threadpool(eng.transcribe, body))
        except AudioError as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    return Starlette(routes=[Route("/health", health), Route("/transcribe", transcribe, methods=["POST"])])
