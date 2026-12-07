"""모델 팩토리 + 오디오 입력 헬퍼

- 음성 분석: Gemini (오디오 네이티브 입력)
- 품질 검수 / 초안 보완: 텍스트 모델 (gpt-6-luna)
모두 init_chat_model 로 만들어서 .env 값만 바꾸면 제공자·모델을 교체할 수 있습니다.
"""

import base64
import mimetypes
from functools import lru_cache
from pathlib import Path

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

from shared.core.config import settings

# mimetypes 가 모르는 확장자 보완 (Windows 레지스트리에 따라 비어 있는 경우가 있음)
_AUDIO_MIME = {
    ".mp3": "audio/mp3",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".webm": "audio/webm",
}


@lru_cache
def get_audio_llm() -> BaseChatModel:
    return init_chat_model(model=settings.audio_llm_model, model_provider=settings.audio_llm_provider)


@lru_cache
def get_text_llm() -> BaseChatModel:
    kwargs = {}
    if settings.text_llm_provider == "openai":
        # gpt-6-luna 는 temperature 지정 불가 → reasoning_effort 로 조절
        kwargs["reasoning_effort"] = settings.text_llm_reasoning_effort
    return init_chat_model(model=settings.text_llm_model, model_provider=settings.text_llm_provider, **kwargs)


def build_audio_block(audio_path: str | Path) -> dict:
    """오디오 파일 → LangChain 표준 오디오 content block

    사용 예)
        HumanMessage(content=[
            {"type": "text", "text": "이 음성을 분석해 주세요."},
            build_audio_block("data/audio/sample.mp3"),
        ])
    """
    path = Path(audio_path)
    mime_type = _AUDIO_MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "audio/mpeg"
    return {
        "type": "audio",
        "base64": base64.b64encode(path.read_bytes()).decode("utf-8"),
        "mime_type": mime_type,
    }
