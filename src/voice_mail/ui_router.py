"""Jinja2 화면 라우터 (서버 사이드 렌더링)

  GET  /                         실행 폼 + 최근 실행 목록
  POST /ui/process               폼 제출 → 파이프라인 실행 → 결과 페이지로 리다이렉트 (PRG 패턴)
  GET  /ui/lookup?thread_id=     이력 조회 폼 → 결과 페이지로 리다이렉트
  GET  /ui/threads/{thread_id}   결과 페이지 (메일 미리보기 · 검수 이력 · 실행 경로 · 주소록)
  GET  /ui/audio/{filename}      data/audio 의 원본 음성 재생용
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from shared.core.config import BASE_DIR, settings
from shared.core.exceptions import NotFoundException, SharedException
from shared.core.logger import get_logger
from voice_mail import service
from voice_mail.edges import MAX_ITERATIONS, PASS_SCORE
from voice_mail.schemas import HistoryStep, ProcessRequest

logger = get_logger(__name__)
router = APIRouter(include_in_schema=False)

KST = timezone(timedelta(hours=9))
AUDIO_EXTS = {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac", ".webm"}

NODE_LABELS = {
    "process_audio": "오디오 분석",
    "sync_contacts": "주소록 동기화",
    "critique_draft": "품질 검수",
    "refine_draft": "초안 보완",
    "send_email": "메일 발송",
}
CONTACT_STATUS_LABELS = {"matched": "기존 연락처", "updated": "이메일 갱신", "registered": "신규 등록"}
CHECK_LABELS = {"polite": "공손한 어조", "has_deadline": "마감 명시", "concise": "간결한 요청"}


# ── Jinja2 설정 ─────────────────────────────────────────────────
def _to_kst(value) -> str:
    """datetime 또는 ISO 문자열 → 'YYYY-MM-DD HH:MM:SS' (한국 시간)"""
    if not value:
        return "-"
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(KST).strftime("%Y-%m-%d %H:%M:%S")


templates = Jinja2Templates(directory=Path(__file__).resolve().parents[1] / "templates")
templates.env.filters["kst"] = _to_kst
templates.env.globals.update(
    app_name=settings.app_name,
    NODE_LABELS=NODE_LABELS,
    CONTACT_STATUS_LABELS=CONTACT_STATUS_LABELS,
    CHECK_LABELS=CHECK_LABELS,
    PASS_SCORE=PASS_SCORE,
    MAX_ITERATIONS=MAX_ITERATIONS,
)


# ── 헬퍼 ──────────────────────────────────────────────────────
def _audio_files() -> list[str]:
    """data/audio 안의 음성 파일 → 'data/audio/xxx.wav' 형태 목록"""
    if not settings.audio_dir.exists():
        return []
    return sorted(
        p.relative_to(BASE_DIR).as_posix()
        for p in settings.audio_dir.iterdir()
        if p.is_file() and p.suffix.lower() in AUDIO_EXTS
    )


def _default_thread_id() -> str:
    return f"mail-{datetime.now(KST):%Y%m%d-%H%M%S}"


async def _recent_threads(request: Request, limit: int = 8) -> list[dict]:
    """체크포인터에서 최근 실행 스레드 목록 조회

    alist 는 커서를 여는 동안 연결 잠금을 잡고 있으므로 break 하지 않고 limit 까지 끝까지 읽습니다.
    """
    threads: dict[str, dict] = {}
    try:
        async for cp in request.app.state.graph.checkpointer.alist(None, limit=200):
            thread_id = cp.config["configurable"]["thread_id"]
            ts = cp.checkpoint.get("ts", "")
            if thread_id in threads and threads[thread_id]["ts"] >= ts:
                continue
            values = cp.checkpoint.get("channel_values", {}) or {}
            threads[thread_id] = {
                "thread_id": thread_id,
                "ts": ts,
                "recipient_name": values.get("recipient_name"),
                "subject": values.get("subject"),
                "status": values.get("status"),
            }
    except Exception as exc:  # 목록은 부가 기능이므로 실패해도 화면은 띄움
        logger.warning("최근 실행 목록 조회 실패: %s", exc)
        return []
    return sorted(threads.values(), key=lambda t: t["ts"], reverse=True)[:limit]


def _executed_nodes(steps: list[HistoryStep]) -> list[dict]:
    """체크포인트 k 의 next 노드가 실행된 결과가 체크포인트 k+1 → (노드, 실행 후 점수/회차) 목록"""
    executed = []
    for current, after in zip(steps, steps[1:]):
        if current.next and current.next[0] in NODE_LABELS:
            executed.append({
                "node": current.next[0],
                "quality_score": after.quality_score,
                "iteration_count": after.iteration_count,
                "created_at": after.created_at,
            })
    return executed


def _audio_url(audio_path: str | None) -> str | None:
    """data/audio 안의 파일일 때만 재생 URL 제공 (그 외 경로는 노출하지 않음)"""
    if not audio_path:
        return None
    path = Path(audio_path).resolve()
    if path.parent == settings.audio_dir.resolve() and path.is_file():
        return f"/ui/audio/{quote(path.name)}"
    return None


def _status_kind(status: str | None) -> str:
    """발송 상태 → 뱃지 색 (ok / warn / danger / muted)"""
    if not status:
        return "muted"
    if "보류" in status:
        return "danger"
    if "미달" in status:
        return "warn"
    return "ok"


templates.env.filters["status_kind"] = _status_kind


async def _render_index(request: Request, error: str | None = None, form: dict | None = None, status_code: int = 200):
    audio_files = _audio_files()
    context = {
        "audio_files": audio_files,
        "recent": await _recent_threads(request),
        "error": error,
        "form": form or {"audio_path": audio_files[0] if audio_files else "", "thread_id": _default_thread_id()},
    }
    return templates.TemplateResponse(request, "index.html", context, status_code=status_code)


# ── 라우트 ────────────────────────────────────────────────────
@router.get("/")
async def index(request: Request):
    return await _render_index(request)


@router.post("/ui/process")
async def ui_process(request: Request, audio_path: str = Form(""), thread_id: str = Form("")):
    form = {"audio_path": audio_path, "thread_id": thread_id}
    try:
        req = ProcessRequest(audio_path=audio_path.strip(), thread_id=thread_id.strip())
        await service.process(request.app.state.graph, req)
    except ValidationError as exc:
        fields = ", ".join(str(err["loc"][0]) for err in exc.errors())
        return await _render_index(request, f"입력값을 확인해 주세요: {fields}", form, 422)
    except SharedException as exc:
        return await _render_index(request, exc.message, form, exc.status_code)
    except Exception:
        logger.exception("화면 실행 중 처리되지 않은 오류")
        return await _render_index(request, "서버 내부 오류가 발생했습니다. 서버 로그를 확인해 주세요.", form, 500)

    return RedirectResponse(f"/ui/threads/{quote(req.thread_id)}", status_code=303)


@router.get("/ui/lookup")
async def ui_lookup(thread_id: str = ""):
    if not thread_id.strip():
        return RedirectResponse("/", status_code=303)
    return RedirectResponse(f"/ui/threads/{quote(thread_id.strip())}", status_code=303)


@router.get("/ui/threads/{thread_id}")
async def ui_thread(request: Request, thread_id: str):
    try:
        history = await service.get_history(request.app.state.graph, thread_id)
    except NotFoundException as exc:
        return await _render_index(request, exc.message, status_code=404)

    state = history.final_state
    context = {
        "thread_id": thread_id,
        "state": state,
        "status_kind": _status_kind(state.get("status")),
        "critiques": state.get("critique_history", []),
        "executed": _executed_nodes(history.steps),
        "contacts": state.get("contacts", {}),
        "audio_url": _audio_url(state.get("audio_path")),
        "audio_name": Path(state.get("audio_path", "")).name,
    }
    return templates.TemplateResponse(request, "result.html", context)


@router.get("/ui/audio/{filename}")
async def ui_audio(filename: str):
    path = (settings.audio_dir / filename).resolve()
    # data/audio 바깥 경로(../ 등) 접근 차단
    if path.parent != settings.audio_dir.resolve() or not path.is_file() or path.suffix.lower() not in AUDIO_EXTS:
        raise NotFoundException("음성 파일을 찾을 수 없습니다.", "AUDIO_NOT_FOUND")
    return FileResponse(path)
