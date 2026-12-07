"""Step 4. REST API 엔드포인트"""

from fastapi import APIRouter, Path, Request
from langgraph.graph.state import CompiledStateGraph

from shared.core.schemas import APIResponse
from voice_mail import service
from voice_mail.schemas import HistoryResponse, ProcessRequest, ProcessResponse

router = APIRouter(prefix="/v1/voice-mail", tags=["voice-mail"])


def _graph(request: Request) -> CompiledStateGraph:
    return request.app.state.graph  # lifespan 에서 체크포인터와 함께 컴파일된 그래프


@router.post("/process", response_model=APIResponse[ProcessResponse])
async def process_voice_mail(req: ProcessRequest, request: Request):
    result = await service.process(_graph(request), req)
    return APIResponse.ok(result, message="음성 메일 파이프라인 실행이 완료되었습니다.")


@router.get("/{thread_id}/history", response_model=APIResponse[HistoryResponse])
async def get_voice_mail_history(request: Request, thread_id: str = Path(min_length=1, max_length=100)):
    result = await service.get_history(_graph(request), thread_id)
    return APIResponse.ok(result, message="실행 이력 조회에 성공했습니다.")
