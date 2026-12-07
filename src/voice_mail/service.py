"""파이프라인 실행 / 이력 조회 서비스"""

from pathlib import Path

from langgraph.graph.state import CompiledStateGraph

from shared.core.config import BASE_DIR
from shared.core.exceptions import NotFoundException
from shared.core.logger import get_logger
from voice_mail.schemas import HistoryResponse, HistoryStep, ProcessRequest, ProcessResponse

logger = get_logger(__name__)

# 상태 중 이력 응답에서 빼고 싶은 큰 필드 (없으면 비워 두기)
_HIDDEN_FIELDS: set[str] = set()


def _resolve_audio_path(audio_path: str) -> Path:
    path = Path(audio_path)
    if not path.is_absolute():
        path = BASE_DIR / path
    if not path.is_file():
        raise NotFoundException(f"음성 파일을 찾을 수 없습니다: {audio_path}", "AUDIO_NOT_FOUND")
    return path


def _config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


async def process(graph: CompiledStateGraph, req: ProcessRequest) -> ProcessResponse:
    """POST /process — 파이프라인 전체를 한 번에 비동기 실행 (ainvoke)"""
    audio_path = _resolve_audio_path(req.audio_path)
    logger.info("[process] thread=%s audio=%s", req.thread_id, audio_path)

    final = await graph.ainvoke({"audio_path": str(audio_path)}, config=_config(req.thread_id))
    return ProcessResponse(thread_id=req.thread_id, **{k: final.get(k) for k in ProcessResponse.model_fields
                                                       if k != "thread_id" and final.get(k) is not None})


async def get_history(graph: CompiledStateGraph, thread_id: str) -> HistoryResponse:
    """GET /{thread_id}/history — 체크포인터(PostgreSQL)에 저장된 최종 상태 + 단계별 이력"""
    snapshot = await graph.aget_state(_config(thread_id))
    if not snapshot.values:
        raise NotFoundException(f"실행 이력이 없는 thread_id 입니다: {thread_id}", "THREAD_NOT_FOUND")

    steps = [
        HistoryStep(
            step=s.metadata.get("step") if s.metadata else None,
            next=list(s.next),
            quality_score=s.values.get("quality_score"),
            iteration_count=s.values.get("iteration_count"),
            created_at=s.created_at,
        )
        async for s in graph.aget_state_history(_config(thread_id))
    ]
    steps.reverse()  # aget_state_history 는 최신순 → 오래된 순으로

    final_state = {k: v for k, v in snapshot.values.items() if k not in _HIDDEN_FIELDS}
    return HistoryResponse(thread_id=thread_id, final_state=final_state, steps=steps)
