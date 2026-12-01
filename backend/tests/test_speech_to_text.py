import os
from types import SimpleNamespace

from sqlalchemy import select

from app.adapters.faster_whisper_stt import FasterWhisperSpeechToTextAdapter
from app.dependencies import get_speech_to_text_provider
from app.main import app
from app.models import Message
from app.ports import SpeechTranscript
from app.database import SessionLocal


class FakeSpeechToText:
    def __init__(self) -> None:
        self.calls: list[tuple[bytes, str, str]] = []

    def transcribe(
        self, *, file_bytes: bytes, content_type: str, language: str
    ) -> SpeechTranscript:
        self.calls.append((file_bytes, content_type, language))
        return SpeechTranscript(
            text="پرواز مشهد برای فردا",
            language="fa-IR",
            provider="test_local_whisper",
        )


def test_authenticated_persian_audio_is_transcribed_without_persistence(
    client, auth_headers
):
    provider = FakeSpeechToText()
    app.dependency_overrides[get_speech_to_text_provider] = lambda: provider
    unique_audio = b"ephemeral-persian-voice-bytes"
    try:
        response = client.post(
            "/api/v1/speech/transcribe",
            headers=auth_headers,
            data={"language": "fa-IR"},
            files={"file": ("voice.webm", unique_audio, "audio/webm")},
        )
    finally:
        app.dependency_overrides.pop(get_speech_to_text_provider, None)

    assert response.status_code == 200
    assert response.json() == {
        "text": "پرواز مشهد برای فردا",
        "language": "fa-IR",
        "provider": "test_local_whisper",
        "stored": False,
    }
    assert provider.calls == [(unique_audio, "audio/webm", "fa-IR")]
    with SessionLocal() as db:
        messages = db.scalars(select(Message.content)).all()
        assert all(unique_audio.decode() not in message for message in messages)


def test_speech_endpoint_requires_authentication(client):
    response = client.post(
        "/api/v1/speech/transcribe",
        data={"language": "fa-IR"},
        files={"file": ("voice.m4a", b"audio", "audio/mp4")},
    )
    assert response.status_code == 401


def test_speech_endpoint_rejects_unsupported_media(client, auth_headers):
    response = client.post(
        "/api/v1/speech/transcribe",
        headers=auth_headers,
        data={"language": "fa-IR"},
        files={"file": ("voice.txt", b"not-audio", "text/plain")},
    )
    assert response.status_code == 415


def test_speech_endpoint_rejects_oversized_audio(
    client, auth_headers, monkeypatch
):
    monkeypatch.setattr("app.main.settings.speech_max_upload_bytes", 8)
    response = client.post(
        "/api/v1/speech/transcribe",
        headers=auth_headers,
        data={"language": "fa-IR"},
        files={"file": ("voice.webm", b"123456789", "audio/webm")},
    )
    assert response.status_code == 413


def test_local_whisper_adapter_deletes_temporary_audio():
    observed_path = ""

    class FakeModel:
        def transcribe(self, path, **kwargs):
            nonlocal observed_path
            observed_path = path
            assert os.path.exists(path)
            assert kwargs["language"] == "fa"
            return iter([SimpleNamespace(text="  سلام دنیا  ")]), SimpleNamespace()

    adapter = FasterWhisperSpeechToTextAdapter(
        model_name_or_path="unused",
        model_factory=lambda *args, **kwargs: FakeModel(),
        duration_probe=lambda path: 1.0,
    )
    result = adapter.transcribe(
        file_bytes=b"voice-data",
        content_type="audio/mp4",
        language="fa-IR",
    )

    assert result.text == "سلام دنیا"
    assert result.language == "fa-IR"
    assert observed_path
    assert not os.path.exists(observed_path)


def test_local_whisper_adapter_deletes_temporary_audio_on_failure():
    observed_path = ""

    class FailingModel:
        def transcribe(self, path, **kwargs):
            nonlocal observed_path
            observed_path = path
            assert os.path.exists(path)
            raise RuntimeError("decoder failed")

    adapter = FasterWhisperSpeechToTextAdapter(
        model_name_or_path="unused",
        model_factory=lambda *args, **kwargs: FailingModel(),
        duration_probe=lambda path: 1.0,
    )
    try:
        adapter.transcribe(
            file_bytes=b"voice-data",
            content_type="audio/webm",
            language="fa-IR",
        )
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected decoder failure")

    assert observed_path
    assert not os.path.exists(observed_path)


def test_local_whisper_adapter_rejects_long_audio_and_deletes_temporary_file():
    observed_path = ""

    def long_audio(path: str) -> float:
        nonlocal observed_path
        observed_path = path
        assert os.path.exists(path)
        return 51.0

    adapter = FasterWhisperSpeechToTextAdapter(
        model_name_or_path="unused",
        max_duration_seconds=50,
        duration_probe=long_audio,
    )
    try:
        adapter.transcribe(
            file_bytes=b"voice-data",
            content_type="audio/webm",
            language="fa-IR",
        )
    except ValueError as exc:
        assert "مدت" in str(exc)
    else:
        raise AssertionError("expected duration rejection")

    assert observed_path
    assert not os.path.exists(observed_path)
