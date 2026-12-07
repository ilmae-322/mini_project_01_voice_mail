"""API 요청/응답 DTO"""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ProcessRequest(BaseModel):
    audio_path: str = Field(min_length=1, description="음성 파일 경로 (프로젝트 루트 기준 상대경로 또는 절대경로)",
                            examples=["data/audio/sample.mp3"])
    thread_id: str = Field(min_length=1, max_length=100, pattern=r"^[\w.-]+$",
                           description="실행 이력을 구분하는 스레드 ID (영문·한글·숫자·_·-·. 만 허용, URL 경로에 쓰이므로 / 불가)",
                           examples=["mail-001"])


class ProcessResponse(BaseModel):
    thread_id: str
    recipient_name: str | None = None
    recipient_email: str | None = None
    contact_status: str | None = None
    subject: str | None = None
    body: str | None = None
    quality_score: int | None = None
    iteration_count: int = 0
    status: str | None = None


class HistoryStep(BaseModel):
    step: int | None = Field(description="체크포인트 단계 번호 (-1: 입력)")
    next: list[str] = Field(description="이 시점 다음에 실행될 노드")
    quality_score: int | None = None
    iteration_count: int | None = None
    created_at: datetime | None = None


class HistoryResponse(BaseModel):
    thread_id: str
    final_state: dict[str, Any] = Field(description="최종 상태 (완성된 메일, 갱신된 주소록 등)")
    steps: list[HistoryStep] = Field(description="실행 이력 (오래된 순)")
