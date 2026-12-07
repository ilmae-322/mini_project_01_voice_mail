"""3단계 전역 예외 처리기

1) 비즈니스 예외(SharedException)      → 예외가 가진 상태코드
2) 요청 검증 실패(RequestValidationError) → 422 + 필드별 에러 맵
3) 처리되지 않은 시스템 오류(Exception)  → 500
모두 APIResponse.fail 형식으로 응답합니다.
"""

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from shared.core.exceptions import SharedException
from shared.core.logger import get_logger
from shared.core.schemas import APIResponse

logger = get_logger(__name__)


def _to_response(status_code: int, body: APIResponse) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


def register_exception_handlers(app: FastAPI) -> None:
    # 1) 비즈니스 예외
    @app.exception_handler(SharedException)
    async def shared_exception_handler(request: Request, exc: SharedException):
        log = logger.error if exc.status_code >= 500 else logger.warning
        log("비즈니스 예외 [%s] %s (%s %s)", exc.error_code, exc.message, request.method, request.url.path)
        return _to_response(
            exc.status_code,
            APIResponse.fail(message=exc.message, code=exc.error_code, errors=exc.errors),
        )

    # 2) 요청 검증 실패 → 필드별 에러 맵으로 정제
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        errors_map: dict[str, list[str]] = {}
        for err in exc.errors():
            # loc 예: ("body", "question") → "question", ("query", "k") → "query.k"
            loc = [str(item) for item in err.get("loc", ()) if item != "body"]
            field = ".".join(loc) or "non_field_errors"
            errors_map.setdefault(field, []).append(err.get("msg", "invalid value"))

        logger.warning("요청 검증 실패 (%s %s): %s", request.method, request.url.path, errors_map)
        return _to_response(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            APIResponse.fail(
                message="요청 입력값 검증에 실패했습니다.",
                code="REQUEST_VALIDATION_ERROR",
                errors=errors_map,
            ),
        )

    # (개발용) 아직 구현하지 않은 함수(NotImplementedError) → 501
    @app.exception_handler(NotImplementedError)
    async def not_implemented_handler(request: Request, exc: NotImplementedError):
        logger.warning("미구현 기능 호출 (%s %s): %s", request.method, request.url.path, exc)
        return _to_response(
            status.HTTP_501_NOT_IMPLEMENTED,
            APIResponse.fail(message=str(exc) or "아직 구현되지 않은 기능입니다.", code="NOT_IMPLEMENTED"),
        )

    # 3) 처리되지 않은 시스템 오류
    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("처리되지 않은 시스템 오류 (%s %s): %s", request.method, request.url.path, exc)
        return _to_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            APIResponse.fail(
                message="서버 내부 오류가 발생했습니다. 관리자에게 문의해주세요.",
                code="INTERNAL_SERVER_ERROR",
            ),
        )
