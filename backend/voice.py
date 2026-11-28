"""Offline speech-to-text via faster-whisper (CPU int8, lazy-loaded)."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Optional

_model = None
_import_error: Optional[str] = None


def whisper_available() -> bool:
    try:
        import faster_whisper  # noqa: F401

        return True
    except Exception as exc:  # noqa: BLE001
        global _import_error
        _import_error = str(exc)
        return False


def install_hint() -> str:
    return "pip install faster-whisper"


def _get_model():
    """Lazy-load Whisper small once on first voice request."""
    global _model, _import_error
    if _model is not None:
        return _model
    try:
        from faster_whisper import WhisperModel
    except Exception as exc:  # noqa: BLE001
        _import_error = str(exc)
        raise RuntimeError(
            f"faster-whisper unavailable ({exc}). Install with: {install_hint()}"
        ) from exc

    _model = WhisperModel("small", device="cpu", compute_type="int8")
    return _model


def transcribe_audio_bytes(data: bytes, suffix: str = ".webm") -> str:
    """Transcribe uploaded audio bytes locally. Returns trimmed transcript text."""
    if not data:
        raise ValueError("Empty audio upload")

    model = _get_model()
    suf = suffix if suffix.startswith(".") else f".{suffix}"
    with tempfile.NamedTemporaryFile(suffix=suf, delete=False) as tmp:
        tmp.write(data)
        path = Path(tmp.name)

    try:
        # Force Latin/English orthography for Roman Urdu + English spend talk
        # (avoids Devanagari / other scripts on ambiguous audio).
        segments, _info = model.transcribe(
            str(path),
            language="en",
            initial_prompt=(
                "Roman Urdu and English PKR expenses: Foodpanda, Bykea, Careem, "
                "petrol, chai, sabzi, grocery, electricity bill, mobile package, "
                "udhaar, EasyPaisa, JazzCash."
            ),
            beam_size=5,
            vad_filter=True,
        )
        parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        return " ".join(parts).strip()
    finally:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def transcribe_audio(data: bytes, suffix: str = ".webm") -> str:
    """Alias for transcribe_audio_bytes (Voice-to-Ledger pipeline)."""
    return transcribe_audio_bytes(data, suffix=suffix)
