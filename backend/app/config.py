from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    database_url: str = "sqlite:///./flyagent.db"
    session_ttl_hours: int = 24
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-5-5"
    ocr_provider: str = "simulated"
    ocr_tesseract_languages: str = "fas+eng"
    ocr_timeout_seconds: float = 20
    speech_to_text_provider: str = "faster_whisper"
    openai_api_key: SecretStr | None = None
    openai_transcription_model: str = "gpt-transcribe"
    speech_to_text_model: str = "/models/faster-whisper-small"
    speech_to_text_device: str = "cpu"
    speech_to_text_compute_type: str = "int8"
    speech_max_upload_bytes: int = 8 * 1024 * 1024
    speech_max_duration_seconds: float = 50
    frontend_origin: str = "http://localhost:5173"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def is_development(self) -> bool:
        return self.app_env.lower() == "development"


@lru_cache
def get_settings() -> Settings:
    return Settings()
