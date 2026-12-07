"""Step 1. State 스키마

- VoiceMailState : 그래프 전체가 공유하는 상태 (TypedDict) → 체크포인터가 노드마다 스냅샷 저장
- AudioExtraction / Critique : LLM 구조화 출력(with_structured_output)용 Pydantic 스키마
"""

from operator import add
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field


# ── LLM 구조화 출력 스키마 ─────────────────────────────────────────
class AudioExtraction(BaseModel):
    """1. 오디오 분석 노드 출력"""

    transcript: str = Field(description="음성 전사 원문 (들리는 그대로)")
    recipient_name: str = Field(description="메일 수신자 이름 (예: 정승진)")
    mentioned_email: str | None = Field(default=None, description="음성에서 직접 언급된 이메일 주소. 없으면 null")
    deadline: str | None = Field(default=None, description="언급된 마감 기한 (예: 12월 5일 금요일 오후 6시). 없으면 null")
    subject: str = Field(description="비즈니스 메일 제목")
    body: str = Field(description="비즈니스 메일 본문 초안")


class Critique(BaseModel):
    """3. 품질 검수 노드 출력"""

    polite: bool = Field(description="공손한 비즈니스 어조인가")
    has_deadline: bool = Field(description="원문의 마감 기한이 본문에 명시되어 있는가 (원문에 기한이 없으면 true)")
    concise: bool = Field(description="요청이 간결하고 명확한가")
    score: int = Field(ge=1, le=5, description="종합 품질 점수 1~5")
    feedback: str = Field(description="점수가 4점 미만이면 구체적인 개선 지시, 통과면 짧은 총평")


class EmailDraft(BaseModel):
    """4. 초안 보완 노드 출력"""

    subject: str = Field(description="수정된 메일 제목")
    body: str = Field(description="수정된 메일 본문")


# ── 그래프 상태 ──────────────────────────────────────────────────
class VoiceMailState(TypedDict, total=False):
    # 입력
    audio_path: str

    # 1. 오디오 분석 & 엔티티 추출
    transcript: str
    recipient_name: str
    mentioned_email: str | None
    deadline: str | None
    subject: str
    body: str

    # 2. 주소록 동기화
    recipient_email: str | None
    contact_status: Literal["matched", "registered", "updated"]
    contacts: dict[str, str]  # 갱신된 주소록 스냅샷 (history 조회용)

    # 3~4. 품질 검수 루프
    quality_score: int
    feedback: str
    iteration_count: int
    critique_history: Annotated[list[dict], add]  # 리듀서(add): 반환한 리스트가 기존 값 뒤에 누적됨

    # 5. 발송
    status: str
    sent_at: str
