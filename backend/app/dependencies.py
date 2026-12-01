from functools import lru_cache

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from app.adapters.agents import ClaudeAgentAdapter, DeterministicAgentAdapter
from app.adapters.faster_whisper_stt import FasterWhisperSpeechToTextAdapter
from app.adapters.openai_stt import OpenAISpeechToTextAdapter
from app.adapters.simulators import SimulatedOCRAdapter, SimulatedPaymentAdapter
from app.adapters.sqlite_inventory import SQLiteInventoryAdapter
from app.adapters.tesseract_ocr import TesseractOCRAdapter
from app.config import get_settings
from app.database import get_db
from app.ports import (
    AgentPort,
    InventoryAdminPort,
    InventoryPort,
    OCRPort,
    PaymentPort,
    SpeechToTextPort,
)


def get_agent_provider() -> AgentPort:
    settings = get_settings()
    api_key = (settings.anthropic_api_key or "").strip()
    if api_key:
        return ClaudeAgentAdapter(api_key=api_key, model=settings.anthropic_model)
    return DeterministicAgentAdapter()


def get_inventory(db: Session = Depends(get_db)) -> InventoryPort:
    return SQLiteInventoryAdapter(db)


def get_inventory_admin(db: Session = Depends(get_db)) -> InventoryAdminPort:
    return SQLiteInventoryAdapter(db)


def get_payment_provider() -> PaymentPort:
    return SimulatedPaymentAdapter()


def get_ocr_provider() -> OCRPort:
    settings = get_settings()
    if settings.ocr_provider.casefold() == "tesseract":
        return TesseractOCRAdapter(
            languages=settings.ocr_tesseract_languages,
            timeout_seconds=settings.ocr_timeout_seconds,
        )
    return SimulatedOCRAdapter()


@lru_cache
def get_speech_to_text_provider() -> SpeechToTextPort:
    settings = get_settings()
    provider = settings.speech_to_text_provider.strip().casefold()
    if provider == "openai":
        key = settings.openai_api_key.get_secret_value().strip() if settings.openai_api_key else ""
        if not key:
            raise HTTPException(status_code=503, detail="سرویس تبدیل گفتار به متن هنوز پیکربندی نشده است")
        return OpenAISpeechToTextAdapter(
            api_key=key, model=settings.openai_transcription_model,
            max_duration_seconds=settings.speech_max_duration_seconds,
        )
    if provider != "faster_whisper":
        raise HTTPException(status_code=503, detail="سرویس تبدیل گفتار به متن هنوز پیکربندی نشده است")
    return FasterWhisperSpeechToTextAdapter(
        model_name_or_path=settings.speech_to_text_model,
        device=settings.speech_to_text_device,
        compute_type=settings.speech_to_text_compute_type,
        max_duration_seconds=settings.speech_max_duration_seconds,
    )
