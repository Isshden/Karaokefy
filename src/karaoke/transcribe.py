"""Транскрипция вокала с word-level таймингами (faster-whisper)."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class Word:
    text: str
    start: float
    end: float


def transcribe(vocals: Path, lang: str | None = None,
               model_size: str = "large-v3", progress=None) -> list[list[Word]]:
    """Возвращает группы слов (по segment-ам = фразам). lang=None -> авто.
    progress(frac 0..1) — вызывается по мере обработки вокала."""
    from faster_whisper import WhisperModel
    from .separate import device

    dev = device() if device() == "cuda" else "cpu"
    try:
        model = WhisperModel(model_size, device=dev,
                             compute_type="float16" if dev == "cuda" else "int8")
    except Exception:
        model = WhisperModel(model_size, device="cpu", compute_type="int8")

    total = 0.0
    try:
        import wave
        with wave.open(str(vocals)) as w:
            total = w.getnframes() / w.getframerate()
    except Exception:
        pass

    segments, _info = model.transcribe(
        str(vocals), language=lang, word_timestamps=True, vad_filter=True,
    )
    groups: list[list[Word]] = []
    for seg in segments:
        words = [Word(w.word.strip(), w.start, w.end) for w in seg.words or []]
        if words:
            groups.append(words)
        if progress and total:
            progress(min(1.0, seg.end / total))
    return groups