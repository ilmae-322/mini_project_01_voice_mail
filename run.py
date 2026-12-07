"""서버 실행 스크립트:  uv run python run.py

Windows 에서는 psycopg 비동기 연결(AsyncPostgresSaver)이 기본 ProactorEventLoop 에서 동작하지 않으므로
SelectorEventLoop 로 uvicorn 을 띄웁니다. (`uv run uvicorn ...` 으로 직접 실행하면 DB 연결 시 오류가 날 수 있습니다)
"""

import asyncio
import os
import sys

from pathlib import Path

import uvicorn

# `--app-dir src` 와 같은 효과: src/ 를 import 경로에 추가
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8000"))  # 다른 서버와 겹치면  PORT=8010 uv run python run.py
    config = uvicorn.Config("main:app", host="127.0.0.1", port=port)
    server = uvicorn.Server(config)
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    asyncio.run(server.serve(), loop_factory=loop_factory)
