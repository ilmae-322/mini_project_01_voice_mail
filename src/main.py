"""FastAPI 앱 진입점

실행:  uv run python run.py   (Windows 이벤트 루프 문제 때문에 run.py 사용)
문서:  http://127.0.0.1:8000/docs      화면: http://127.0.0.1:8000/
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from shared.core.config import settings
from shared.core.exception_handlers import register_exception_handlers
from shared.core.logger import get_logger
from shared.core.schemas import APIResponse
from voice_mail.graph import build_graph
from voice_mail.router import router as voice_mail_router
from voice_mail.ui_router import router as ui_router

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Step 4-1. 비동기 체크포인터 바인딩: AsyncPostgresSaver 초기화 → setup() → 그래프 컴파일"""
    if settings.checkpointer_backend == "memory":
        logger.warning("CHECKPOINTER_BACKEND=memory → 서버를 끄면 실행 이력이 사라집니다.")
        app.state.graph = build_graph(InMemorySaver())
        yield
        return

    async with AsyncPostgresSaver.from_conn_string(settings.checkpointer_conn_string) as checkpointer:
        await checkpointer.setup()  # checkpoints / checkpoint_blobs / checkpoint_writes 테이블 생성 (이미 있으면 통과)
        logger.info("AsyncPostgresSaver 준비 완료")
        app.state.graph = build_graph(checkpointer)
        yield
    logger.info("AsyncPostgresSaver 연결 종료")


app = FastAPI(title=settings.app_name, lifespan=lifespan)
register_exception_handlers(app)
app.include_router(voice_mail_router)  # REST API (JSON)
app.include_router(ui_router)          # Jinja2 화면 (HTML)


@app.get("/v1/system/health", response_model=APIResponse[dict], tags=["system"])
async def health():
    return APIResponse.ok({"checkpointer": settings.checkpointer_backend})
