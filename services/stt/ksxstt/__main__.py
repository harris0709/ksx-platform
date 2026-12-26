"""python -m ksxstt serve [--host 0.0.0.0 --port 8000] | eval --set … --url …"""
from __future__ import annotations

import argparse
import os
import sys


def main() -> int:
    p = argparse.ArgumentParser(prog="ksxstt", description="음성 입력(STT) 서비스 — 설계안 12절")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default="0.0.0.0")
    s.add_argument("--port", type=int, default=8000)
    e = sub.add_parser("eval", help="평가 세트로 CER·코드 정확도·지연 측정")
    e.add_argument("--set", required=True, help="mapping/<기업>/stt_eval")
    e.add_argument("--url", default="http://localhost:8095")
    e.add_argument("--key", default=os.environ.get("KSX_STT_KEY", ""))
    e.add_argument("--out", default="")
    a = p.parse_args()
    if a.cmd == "eval":
        from .evaluate import main as ev

        return ev(a)
    import uvicorn

    from .engine import Settings, make
    from .server import build

    st = Settings.from_env()
    eng = make(st)
    if hasattr(eng, "warmup"):
        eng.warmup()
    print(f"ksxstt: {eng.name} · {eng.model} · {eng.device} · 용어 {len(st.terms)}개", flush=True)
    uvicorn.run(build(engine=eng), host=a.host, port=a.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
