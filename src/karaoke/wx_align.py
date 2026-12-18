"""whisperx forced alignment: vocals + words.json -> уточнённые тайминги (плоский список).

Запускается отдельным python из .venv-wx:
    python wx_align.py vocals.wav words.json out.json
Язык определяется по первыми 60 c вокала (faster-whisper).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import whisperx

vocals, words_json, out_json = sys.argv[1:4]
words = json.loads(Path(words_json).read_text(encoding="utf-8"))

import ctranslate2
device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"

audio = whisperx.load_audio(vocals)

from faster_whisper import WhisperModel
det = WhisperModel("large-v3", device=device,
                   compute_type="float16" if device == "cuda" else "int8")
_, info = det.transcribe(audio[:16000 * 60], language=None)
lang = info.language

model_a, metadata = whisperx.load_align_model(language_code=lang, device=device)
result = whisperx.align(
    [{"text": w["w"], "start": w["s"], "end": w["e"]} for w in words],
    model_a, audio, metadata, device)

flat = [{"w": x["word"].strip(), "s": round(x["start"], 2), "e": round(x["end"], 2)}
        for seg in result["segments"] for x in seg["words"]]
Path(out_json).write_text(json.dumps(flat, ensure_ascii=False), encoding="utf-8")
print(f"lang={lang} aligned={len(flat)} device={device}")