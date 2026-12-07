"""표준 응답 DTO

모든 API는 성공/실패와 관계없이 APIResponse[T] 형태로 응답합니다.
"""

from datetime import datetime, timezone
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class APIResponse(BaseModel, Generic[T]):
    success: bool = Field(description="처리 성공/실패 여부")
    code: str = Field(description="비즈니스 식별 코드 (성공 시 OK, 실패 시 에러 코드)")
    message: str = Field(description="처리 결과 설명")
    data: T | None = Field(default=None, description="성공 시 응답 데이터")
    errors: dict[str, list[str]] | list[str] | Any | None = Field(
        default=None, description="실패 시 세부 오류 내용"
    )
    responded_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="응답 시각(UTC)",
    )

    @classmethod
    def ok(
        cls,
        data: T | None = None,
        message: str = "요청이 성공적으로 처리되었습니다.",
        code: str = "OK",
    ) -> "APIResponse[T]":
        return cls(success=True, code=code, message=message, data=data, errors=None)

    @classmethod
    def fail(
        cls,
        message: str,
        code: str = "BAD_REQUEST",
        errors: dict[str, list[str]] | list[str] | Any | None = None,
    ) -> "APIResponse[None]":
        return cls(success=False, code=code, message=message, data=None, errors=errors)
