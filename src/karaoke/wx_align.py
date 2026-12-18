"""whisperx forced alignment: vocals + words.json -> уточнённые тайминги (плоский список).

Запускается отдельным python из .venv-wx:
    python wx_align.py vocals.wav words.json out.json
CPU-режим: на Windows GPU-путь требует cublas, которого нет (его подтягивает
torch в процесс, но его MKL ломает инициализацию ctranslate2). CPU + small-детекция
влезает даже в tight RAM; ретраи на memory-ошибках.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("MKL_NUM_THREADS", "2")  # при нехватке RAM не раздуваем арены
os.environ.setdefault("OMP_NUM_THREADS", "2")

import whisperx

vocals, words_json, out_json = sys.argv[1:4]
words = json.loads(Path(words_json).read_text(encoding="utf-8"))
audio = whisperx.load_audio(vocals)


def attempt():
    from faster_whisper import WhisperModel
    det = WhisperModel("small", device="cpu", compute_type="int8")
    _, info = det.transcribe(audio[:16000 * 60], language=None)
    del det  # освободить CPU-память перед аллайн-моделью
    model_a, metadata = whisperx.load_align_model(language_code=info.language,
                                                  device="cpu")
    result = whisperx.align(
        [{"text": w["w"], "start": w["s"], "end": w["e"]} for w in words],
        model_a, metadata, audio, "cpu")
    return info.language, result


lang = result = None
for i in range(3):  # RAM на машине дышит: ретраи на memory-ошибках
    try:
        lang, result = attempt()
        break
    except (MemoryError, RuntimeError) as e:
        if "memory" not in str(e).lower():
            raise
        time.sleep(5)
if result is None:
    raise RuntimeError("alignment не удался после ретраев")

flat = [{"w": x["word"].strip(), "s": round(x["start"], 2), "e": round(x["end"], 2)}
        for seg in result["segments"] for x in seg["words"]]
Path(out_json).write_text(json.dumps(flat, ensure_ascii=False), encoding="utf-8")
print(f"lang={lang} aligned={len(flat)} device=cpu")