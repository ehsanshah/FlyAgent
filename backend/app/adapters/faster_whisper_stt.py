import os
import tempfile
import threading
from collections.abc import Callable
from typing import Any

from app.ports import SpeechTranscript


class FasterWhisperSpeechToTextAdapter:
    """Local Persian speech recognition with ephemeral audio files."""

    def __init__(
        self,
        *,
        model_name_or_path: str,
        device: str = "cpu",
        compute_type: str = "int8",
        max_duration_seconds: float = 50,
        model_factory: Callable[..., Any] | None = None,
        duration_probe: Callable[[str], float] | None = None,
    ) -> None:
        self.model_name_or_path = model_name_or_path
        self.device = device
        self.compute_type = compute_type
        self.max_duration_seconds = max_duration_seconds
        self._model_factory = model_factory
        self._duration_probe = duration_probe
        self._model: Any | None = None
        self._model_lock = threading.Lock()

    def _get_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._model_lock:
            if self._model is None:
                factory = self._model_factory
                if factory is None:
                    from faster_whisper import WhisperModel

                    factory = WhisperModel
                self._model = factory(
                    self.model_name_or_path,
                    device=self.device,
                    compute_type=self.compute_type,
                )
        return self._model

    @staticmethod
    def _probe_duration(path: str) -> float:
        import av

        with av.open(path, mode="r") as container:
            if container.duration is not None:
                return float(container.duration / av.time_base)
            audio_stream = next(
                (stream for stream in container.streams if stream.type == "audio"),
                None,
            )
            if (
                audio_stream is not None
                and audio_stream.duration is not None
                and audio_stream.time_base is not None
            ):
                return float(audio_stream.duration * audio_stream.time_base)
        return 0.0

    def transcribe(
        self, *, file_bytes: bytes, content_type: str, language: str
    ) -> SpeechTranscript:
        if not file_bytes:
            raise ValueError("فایل صوتی خالی است")
        suffixes = {
            "audio/mp4": ".m4a",
            "audio/x-m4a": ".m4a",
            "audio/mpeg": ".mp3",
            "audio/ogg": ".ogg",
            "audio/wav": ".wav",
            "audio/webm": ".webm",
            "video/webm": ".webm",
        }
        suffix = suffixes.get(content_type, ".audio")
        descriptor, path = tempfile.mkstemp(prefix="flyagent-stt-", suffix=suffix)
        try:
            with os.fdopen(descriptor, "wb") as audio_file:
                audio_file.write(file_bytes)
                audio_file.flush()
            try:
                duration = (self._duration_probe or self._probe_duration)(path)
            except Exception as exc:
                raise ValueError("فایل صوتی معتبر نیست یا قابل خواندن نیست") from exc
            if duration > self.max_duration_seconds:
                raise ValueError("مدت فایل صوتی بیشتر از حد مجاز است")
            model = self._get_model()
            segments, _ = model.transcribe(
                path,
                language="fa",
                beam_size=3,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                condition_on_previous_text=False,
            )
            text = " ".join(
                segment.text.strip() for segment in segments if segment.text.strip()
            ).strip()
            if not text:
                raise ValueError("گفتار قابل تشخیصی در فایل صوتی پیدا نشد")
            return SpeechTranscript(
                text=text,
                language="fa-IR" if language.casefold().startswith("fa") else language,
                provider="local_whisper",
            )
        finally:
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass
