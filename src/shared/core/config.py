"""전역 설정 모듈 (.env → Settings)"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# 프로젝트 루트 (mini_project_01_voice_mail/)
BASE_DIR = Path(__file__).resolve().parents[3]

# init_chat_model 은 GOOGLE_API_KEY / OPENAI_API_KEY 를 os.environ 에서 읽으므로 명시적으로 로드
load_dotenv(BASE_DIR / ".env")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Voice Mail Agent"
    log_mode: Literal["debug", "info"] = Field(default="info", alias="LOGGING_MODE")

    # --- 음성 분석 모델 (오디오 입력) ---
    audio_llm_provider: str = "google_genai"
    audio_llm_model: str = "gemini-3.5-flash"

    # --- 품질 검수 / 초안 보완 모델 (텍스트) ---
    text_llm_provider: str = "openai"
    text_llm_model: str = "gpt-6-luna"
    text_llm_reasoning_effort: Literal["minimal", "low", "medium", "high"] = "low"

    # --- 상태 저장 (체크포인터) ---
    checkpointer_backend: Literal["postgres", "memory"] = "postgres"
    database_url: str = "postgresql://postgres:postgres@localhost:5432/postgres"
    db_connect_timeout: int = 5  # 초. DB가 꺼져 있을 때 무한 대기 방지

    # --- 데이터 ---
    data_dir: Path = BASE_DIR / "data"
    default_email_domain: str = "company.com"

    @property
    def contacts_path(self) -> Path:
        return self.data_dir / "contacts.json"

    @property
    def audio_dir(self) -> Path:
        return self.data_dir / "audio"

    @property
    def checkpointer_conn_string(self) -> str:
        sep = "&" if "?" in self.database_url else "?"
        return f"{self.database_url}{sep}connect_timeout={self.db_connect_timeout}"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
