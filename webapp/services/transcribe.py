"""Voice walk-through: speech to text for a unit walk (2026-10-20, owner request).

The contractor walks a unit and talks; the recording becomes plain text, and that text goes into the same
request drafter as a pasted turn request (request_draft.py), so every drafting rule still holds: rate-card
packs only, evidence under each line, nothing added until the contractor ticks it.

Speech to text runs on the server with faster-whisper (open source, MIT license), installed only with the
`voice` extra. Without it, or under TESTING, voice is off and the page says so. The audio file is written to
a temporary file, transcribed, and deleted at once; only the text the contractor confirms is ever kept.
"""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass, field

#: Largest recording accepted (a few minutes of phone audio).
MAX_AUDIO_BYTES = 12 * 1024 * 1024
#: Words the model was less sure of than this become checks on the "What I heard" page.
UNSURE_BELOW = 0.5
#: Audio types phones and browsers record.
AUDIO_TYPES = ("audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/wav", "audio/x-wav", "audio/aac",
               "audio/x-m4a", "audio/m4a", "video/webm")


class TranscribeError(ValueError):
    pass


@dataclass
class Transcript:
    text: str
    unsure: list[str] = field(default_factory=list)
    seconds: float | None = None


class WhisperTranscriber:
    """faster-whisper on the server's CPU (int8). The model downloads once on first use."""

    def __init__(self, model_size: str = "small") -> None:
        self.model_size = model_size
        self._model = None

    def _load(self):
        if self._model is None:
            from faster_whisper import WhisperModel
            self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
        return self._model

    def transcribe(self, path: str) -> Transcript:
        try:
            segments, info = self._load().transcribe(path, language="en", word_timestamps=True, vad_filter=True)
            words, unsure = [], []
            for seg in segments:
                for w in seg.words or []:
                    words.append(w.word)
                    if w.probability is not None and w.probability < UNSURE_BELOW:
                        unsure.append(w.word.strip(" .,!?"))
        except Exception:
            raise TranscribeError("The recording could not be written down. Try again, or type the work.") from None
        text = " ".join("".join(words).split())
        if not text:
            raise TranscribeError("No speech was heard in the recording. Try again closer to the phone.")
        return Transcript(text=text, unsure=[u for u in dict.fromkeys(unsure) if u][:12],
                          seconds=getattr(info, "duration", None))


def available() -> bool:
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return False
    return True


def transcriber_for(app):
    """A test double if one is installed, else Whisper when the voice extra is installed, else None."""
    fake = app.extensions.get("transcriber")
    if fake is not None:
        return fake
    if app.config.get("TESTING") or not app.config.get("VOICE_ENABLED") or not available():
        return None
    t = app.extensions.get("_whisper")
    if t is None:
        t = app.extensions["_whisper"] = WhisperTranscriber(app.config.get("WHISPER_MODEL") or "small")
    return t


def transcribe_upload(transcriber, upload) -> Transcript:
    """Write the upload to a temporary file, transcribe it, and delete the file whatever happens."""
    mimetype = (upload.mimetype or "").split(";")[0].strip().lower()
    if mimetype not in AUDIO_TYPES:
        raise TranscribeError("That file is not a recording. Record again, or type the work.")
    fd, path = tempfile.mkstemp(prefix="walk-", suffix=".audio")
    try:
        with os.fdopen(fd, "wb") as fh:
            upload.save(fh)
        if os.path.getsize(path) == 0:
            raise TranscribeError("The recording was empty. Record again.")
        return transcriber.transcribe(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def with_unit(text: str, unit: str) -> str:
    """Put the unit the contractor picked in front of the text, unless they already said it."""
    unit = " ".join((unit or "").split())[:24]
    if not unit or re.search(r"(?<![\w-])" + re.escape(unit) + r"(?![\w-])", text, re.IGNORECASE):
        return text
    return f"Unit {unit}: {text}"
