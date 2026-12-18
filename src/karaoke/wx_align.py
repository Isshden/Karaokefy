"""whisperx forced alignment: vocals + words.json -> уточнённые тайминги (плоский список).

Запускается отдельным python из .venv-wx:
    python wx_align.py vocals.wav words.json out.json
Язык определяется по первыми 60 c вокала (faster-whisper).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("MKL_NUM_THREADS", "2")  # при нехватке RAM не раздуваем арены
os.environ.setdefault("OMP_NUM_THREADS", "2")

import whisperx

vocals, words_json, out_json = sys.argv[1:4]
words = json.loads(Path(words_json).read_text(encoding="utf-8"))

import ctranslate2

audio = whisperx.load_audio(vocals)

from faster_whisper import WhisperModel


def attempt(dev):
    """Полный проход на device; cuda может не иметь cublas-библиотек."""
    det = WhisperModel("large-v3", device=dev,
                       compute_type="float16" if dev == "cuda" else "int8")
    _, info = det.transcribe(audio[:16000 * 60], language=None)
    model_a, metadata = whisperx.load_align_model(language_code=info.language,
                                                  device=dev)
    result = whisperx.align(
        [{"text": w["w"], "start": w["s"], "end": w["e"]} for w in words],
        model_a, audio, metadata, dev)
    return info.language, result


dev0 = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
try:
    lang, result = attempt(dev0)
except Exception:
    lang, result = attempt("cpu")

flat = [{"w": x["word"].strip(), "s": round(x["start"], 2), "e": round(x["end"], 2)}
        for seg in result["segments"] for x in seg["words"]]
Path(out_json).write_text(json.dumps(flat, ensure_ascii=False), encoding="utf-8")
print(f"lang={lang} aligned={len(flat)} device={dev0}")