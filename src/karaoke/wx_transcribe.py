"""whisperx end-to-end: vocals -> words.json (ASR + forced alignment, один процесс в .venv-wx).

Запускается отдельным python из .venv-wx:
    python wx_transcribe.py vocals.wav <lang|-> <model_size> out.json
Pyannote-VAD внутри whisperx.load_model требует torchcodec (тут сломан), поэтому
ASR берём из faster-whisper (word_timestamps), а тайминги уточняет whisperx.align.
CPU + int8, ретраи на memory-ошибках (RAM на машине дышит).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

os.environ.setdefault("MKL_NUM_THREADS", "2")
os.environ.setdefault("OMP_NUM_THREADS", "2")

import whisperx

vocals, lang, model_size, out_json = sys.argv[1:5]
lang = None if lang in ("", "-") else lang
audio = whisperx.load_audio(vocals)
total = len(audio) / 16000.0


def attempt():
    from faster_whisper import WhisperModel
    print(f"[wx] model={model_size} device=cpu lang={lang or 'auto'}", flush=True)
    asr = WhisperModel(model_size, device="cpu", compute_type="int8")
    gen, info = asr.transcribe(audio, language=lang, word_timestamps=True, vad_filter=True)
    segs = []
    last = -10
    for s in gen:
        segs.append({"text": s.text, "start": s.start, "end": s.end,
                     "words": [{"word": w.word, "start": w.start, "end": w.end,
                                "probability": w.probability} for w in (s.words or [])]})
        pct = int(s.end / total * 100) if total else 0
        if pct >= last + 5:
            print(f"[wx] ASR {pct}%", flush=True)
            last = pct
    del asr  # освободить CPU-память перед align-моделью
    print(f"[wx] aligning ({info.language}, {len(segs)} phrases)", flush=True)
    model_a, metadata = whisperx.load_align_model(language_code=info.language, device="cpu")
    result = whisperx.align(segs, model_a, metadata, audio, "cpu")
    return info.language, result


lg = result = None
for i in range(3):  # ретраи на memory-ошибках
    try:
        lg, result = attempt()
        break
    except (MemoryError, RuntimeError) as e:
        if "memory" not in str(e).lower():
            raise
        time.sleep(5)
if result is None:
    raise RuntimeError("whisperx end-to-end не удался после ретраев")

groups = [[{"w": x["word"].strip(), "s": round(x["start"], 2), "e": round(x["end"], 2)}
           for x in seg["words"]] for seg in result["segments"] if seg.get("words")]
words = [w for g in groups for w in g]
Path(out_json).write_text(json.dumps({"words": words, "groups": groups}, ensure_ascii=False),
                          encoding="utf-8")
print(f"lang={lg} words={len(words)} groups={len(groups)} device=cpu")