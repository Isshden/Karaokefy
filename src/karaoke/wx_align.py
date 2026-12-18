"""whisperx forced alignment: vocals + words.json -> уточнённые тайминги (плоский список).

Запускается отдельным python из .venv-wx:
    python wx_align.py vocals.wav words.json out.json
Порядок важен: модель детекции инициализируется ДО импорта whisperx (torch),
иначе его MKL ломает mkl_malloc в ctranslate2. Язык — по первым 60 c вокала.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("MKL_NUM_THREADS", "2")  # при нехватке RAM не раздуваем арены
os.environ.setdefault("OMP_NUM_THREADS", "2")

vocals, words_json, out_json = sys.argv[1:4]
words = json.loads(Path(words_json).read_text(encoding="utf-8"))

import numpy as np

import ctranslate2

raw = subprocess.run(
    ["ffmpeg", "-v", "error", "-i", str(vocals), "-f", "s16le", "-ac", "1",
     "-ar", "16000", "-"], capture_output=True, check=True).stdout
audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0

from faster_whisper import WhisperModel


def attempt(dev: str):
    """Детекция языка + выравнивание; whisperx (torch) импортируется после модели."""
    det = WhisperModel("large-v3", device=dev,
                       compute_type="float16" if dev == "cuda" else "int8")
    _, info = det.transcribe(audio[:16000 * 60], language=None)
    import whisperx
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
    if dev0 != "cuda":
        raise
    lang, result = attempt("cpu")

flat = [{"w": x["word"].strip(), "s": round(x["start"], 2), "e": round(x["end"], 2)}
        for seg in result["segments"] for x in seg["words"]]
Path(out_json).write_text(json.dumps(flat, ensure_ascii=False), encoding="utf-8")
print(f"lang={lang} aligned={len(flat)} device={dev0}")