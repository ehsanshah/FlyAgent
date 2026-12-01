from email import policy
from email.parser import BytesParser
from io import BytesIO
import wave

import httpx
import pytest
from pydantic import SecretStr

from app.adapters.faster_whisper_stt import FasterWhisperSpeechToTextAdapter
from app.adapters.openai_stt import OPENAI_TRANSCRIPTIONS_URL, OpenAISpeechToTextAdapter
from app.config import get_settings
from app.dependencies import get_speech_to_text_provider
from app.main import app


def wav_audio() -> bytes:
    output = BytesIO()
    with wave.open(output, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(8_000)
        file.writeframes(b"\0\0" * 8_000)
    return output.getvalue()


def test_openai_transcription_posts_persian_audio_after_disclosure(client, auth_headers, monkeypatch):
    audio = wav_audio()
    requests = []

    def handler(request):
        requests.append(request)
        assert str(request.url) == OPENAI_TRANSCRIPTIONS_URL
        assert request.headers["authorization"] == "Bearer test-openai-key"
        multipart = BytesParser(policy=policy.default).parsebytes(
            f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode() + request.read()
        )
        parts = {part.get_param("name", header="content-disposition"): part for part in multipart.iter_parts()}
        assert set(parts) == {"file", "model", "languages[]", "response_format"}
        assert parts["model"].get_content() == "gpt-transcribe"
        assert parts["languages[]"].get_content() == "fa"
        assert parts["file"].get_filename() == "voice.wav"
        assert parts["file"].get_payload(decode=True) == audio
        return httpx.Response(200, json={"text": " پرواز مشهد برای فردا "})

    monkeypatch.setattr("app.main.settings.speech_to_text_provider", "openai")
    with httpx.Client(transport=httpx.MockTransport(handler)) as model_client:
        adapter = OpenAISpeechToTextAdapter(api_key="test-openai-key", client=model_client)
        app.dependency_overrides[get_speech_to_text_provider] = lambda: adapter
        try:
            started = client.post("/api/v1/chat/conversations", headers=auth_headers).raise_for_status().json()
            assert started["speech_provider"] == "openai"
            files = {"file": ("upload.wav", audio, "audio/wav")}
            stale = client.post("/api/v1/speech/transcribe", headers=auth_headers, files=files)
            assert stale.status_code == 409
            assert not requests
            result = client.post("/api/v1/speech/transcribe", headers=auth_headers, files=files,
                                 data={"acknowledged_provider": "openai"}).raise_for_status().json()
        finally:
            app.dependency_overrides.pop(get_speech_to_text_provider, None)
    assert len(requests) == 1
    assert result == {"text": "پرواز مشهد برای فردا", "language": "fa-IR", "provider": "openai", "stored": False}


def test_invalid_or_long_audio_is_rejected_before_openai():
    def handler(request):
        raise AssertionError("invalid audio must stay local")

    with httpx.Client(transport=httpx.MockTransport(handler)) as model_client:
        adapter = OpenAISpeechToTextAdapter(api_key="test-key", client=model_client, max_duration_seconds=0.5)
        with pytest.raises(ValueError, match="مدت فایل"):
            adapter.transcribe(file_bytes=wav_audio(), content_type="audio/wav", language="fa-IR")
        with pytest.raises(ValueError, match="فایل صوتی معتبر نیست"):
            adapter.transcribe(file_bytes=b"invalid audio", content_type="audio/webm", language="fa-IR")


def test_openai_api_error_is_sanitized(client, auth_headers, monkeypatch):
    monkeypatch.setattr("app.main.settings.speech_to_text_provider", "openai")
    transport = httpx.MockTransport(lambda _: httpx.Response(401, json={"error": "secret-provider-detail"}))
    with httpx.Client(transport=transport) as model_client:
        adapter = OpenAISpeechToTextAdapter(api_key="test-key", client=model_client)
        app.dependency_overrides[get_speech_to_text_provider] = lambda: adapter
        try:
            response = client.post("/api/v1/speech/transcribe", headers=auth_headers,
                                   files={"file": ("voice.wav", wav_audio(), "audio/wav")},
                                   data={"acknowledged_provider": "openai"})
        finally:
            app.dependency_overrides.pop(get_speech_to_text_provider, None)
    assert response.status_code == 503
    assert "secret-provider-detail" not in response.text


def test_only_explicit_provider_setting_uses_openai(client, auth_headers, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("test-openai-key"))
    monkeypatch.setattr(settings, "speech_to_text_provider", "faster_whisper")
    get_speech_to_text_provider.cache_clear()
    try:
        assert isinstance(get_speech_to_text_provider(), FasterWhisperSpeechToTextAdapter)
        monkeypatch.setattr(settings, "speech_to_text_provider", "openai")
        get_speech_to_text_provider.cache_clear()
        assert isinstance(get_speech_to_text_provider(), OpenAISpeechToTextAdapter)
        monkeypatch.setattr(settings, "openai_api_key", None)
        get_speech_to_text_provider.cache_clear()
        response = client.post("/api/v1/speech/transcribe", headers=auth_headers,
                               files={"file": ("voice.wav", wav_audio(), "audio/wav")},
                               data={"acknowledged_provider": "openai"})
        assert response.status_code == 503
    finally:
        get_speech_to_text_provider.cache_clear()
