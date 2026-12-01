from io import BytesIO

import httpx

from app.ports import SpeechTranscript


OPENAI_TRANSCRIPTIONS_URL = "https://api.openai.com/v1/audio/transcriptions"
AUDIO_FORMATS = {
    "audio/mp4": ("voice.m4a", "mov"),
    "audio/x-m4a": ("voice.m4a", "mov"),
    "audio/mpeg": ("voice.mp3", "mp3"),
    "audio/ogg": ("voice.ogg", "ogg"),
    "audio/wav": ("voice.wav", "wav"),
    "audio/webm": ("voice.webm", "matroska"),
    "video/webm": ("voice.webm", "matroska"),
}


class OpenAISpeechToTextAdapter:
    def __init__(
        self, *, api_key: str, model: str = "gpt-transcribe", max_duration_seconds: float = 50,
        client: httpx.Client | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._max_duration_seconds = max_duration_seconds
        self._client = client

    def _validate_audio(self, audio: bytes, decoder: str) -> None:
        import av

        elapsed = 0.0
        try:
            with av.open(BytesIO(audio), format=decoder) as container:
                stream = next(iter(container.streams.audio), None)
                if stream is not None:
                    for frame in container.decode(stream):
                        elapsed += frame.samples / frame.sample_rate
                        if elapsed > self._max_duration_seconds:
                            break
        except (av.error.FFmpegError, ValueError, ZeroDivisionError):
            raise ValueError("فایل صوتی معتبر نیست یا قابل خواندن نیست") from None
        if not elapsed:
            raise ValueError("فایل صوتی معتبر نیست یا قابل خواندن نیست")
        if elapsed > self._max_duration_seconds:
            raise ValueError("مدت فایل صوتی بیشتر از حد مجاز است")

    def transcribe(self, *, file_bytes: bytes, content_type: str, language: str) -> SpeechTranscript:
        if language.casefold() not in {"fa", "fa-ir"}:
            raise ValueError("فقط تشخیص گفتار فارسی فعال است")
        if content_type not in AUDIO_FORMATS:
            raise ValueError("فرمت فایل صوتی پشتیبانی نمی‌شود")
        filename, decoder = AUDIO_FORMATS[content_type]
        self._validate_audio(file_bytes, decoder)

        language_field = "languages[]" if self._model.startswith("gpt-transcribe") else "language"
        request = {
            "headers": {"Authorization": f"Bearer {self._api_key}"},
            "data": {"model": self._model, language_field: "fa", "response_format": "json"},
            "files": {"file": (filename, file_bytes, content_type)},
        }
        try:
            if self._client is not None:
                response = self._client.post(OPENAI_TRANSCRIPTIONS_URL, **request)
            else:
                with httpx.Client(timeout=20.0) as client:
                    response = client.post(OPENAI_TRANSCRIPTIONS_URL, **request)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError):
            raise RuntimeError("OpenAI transcription request failed") from None

        if not isinstance(body, dict) or not isinstance(body.get("text"), str):
            raise RuntimeError("OpenAI transcription response was invalid")
        text = body["text"].strip()
        if not text:
            raise ValueError("گفتار قابل تشخیصی در فایل صوتی پیدا نشد")
        return SpeechTranscript(text=text, language="fa-IR", provider="openai")
