import argparse

import uvicorn

from .app import build
from .config import load


def main() -> None:
    ap = argparse.ArgumentParser(prog="platform_api", description="제조 AI 플랫폼 콘솔 API")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8088)
    a = ap.parse_args()
    uvicorn.run(build(load()), host=a.host, port=a.port, log_level="info")


if __name__ == "__main__":
    main()
