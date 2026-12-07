"""커스텀 예외 계층 (SharedException 계열) — HTTP 변환은 exception_handlers.py 에서 일괄 처리"""

from typing import Any

from fastapi import status


class SharedException(Exception):
    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        error_code: str = "BAD_REQUEST",
        errors: Any | None = None,
    ):
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.errors = errors
        super().__init__(message)


class BadRequestException(SharedException):
    def __init__(self, message: str = "잘못된 요청입니다.", error_code: str = "BAD_REQUEST"):
        super().__init__(message, status.HTTP_400_BAD_REQUEST, error_code)


class NotFoundException(SharedException):
    def __init__(self, message: str = "리소스를 찾을 수 없습니다.", error_code: str = "NOT_FOUND"):
        super().__init__(message, status.HTTP_404_NOT_FOUND, error_code)


class ExternalServiceException(SharedException):
    """Gemini / OpenAI 등 외부 모델 호출 실패"""

    def __init__(self, message: str = "외부 서비스 호출에 실패했습니다.", error_code: str = "EXTERNAL_SERVICE_ERROR"):
        super().__init__(message, status.HTTP_502_BAD_GATEWAY, error_code)
