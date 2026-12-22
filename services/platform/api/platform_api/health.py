"""서비스 상태 — menu.yaml services 목록을 동시에 점검한다(관리 › 시스템, 개요 화면). 주소·키는 화면에 내지 않는다."""
from __future__ import annotations

import os
import socket
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone


def _probe(s: dict, timeout: float) -> dict:
    t0 = time.perf_counter()
    ok, detail = False, ""
    try:
        if s.get("kind") == "tcp":
            with socket.create_connection((s["host"], int(s["port"])), timeout=timeout):
                ok = True
        else:
            req = urllib.request.Request(s["url"])
            if s.get("header") and s.get("header_env"):
                req.add_header(s["header"], os.environ.get(s["header_env"], ""))
            with urllib.request.urlopen(req, timeout=timeout) as r:
                ok = 200 <= r.status < 300
                detail = f"HTTP {r.status}"
    except Exception as e:  # 연결 실패·시간 초과·HTTP 오류 모두 '정상 아님'
        detail = type(e).__name__ if not str(e) else str(e)[:120]
    ms = round((time.perf_counter() - t0) * 1000)
    return {"id": s["id"], "label": s.get("label", s["id"]), "group": s.get("group", ""), "ok": ok,
            "optional": bool(s.get("optional")), "ms": ms if ok else None, "detail": "정상" if ok else (detail or "응답 없음")}


def check(services: list[dict], timeout: float = 3.0, probe=_probe) -> dict:
    with ThreadPoolExecutor(max_workers=max(1, min(16, len(services)))) as ex:
        out = list(ex.map(lambda s: probe(s, timeout), services))
    return {"checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "services": out}
