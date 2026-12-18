"""Состояние генерации: stage (1-4), progress внутри stage, лог — для UI."""
from __future__ import annotations

GEN = {"state": "idle", "source": "", "log": [], "error": "", "track": "",
       "stage": 0, "progress": 0.0, "t0": 0.0}

STAGES = ["Скачивание", "Разделение", "Слова", "LRC", "Видео"]
W = [0.15, 0.40, 0.30, 0.05, 0.10]  # вес стадии в общем прогрессе


def overall() -> float:
    st = GEN["stage"]
    if st <= 0:
        return 0.0
    if st > len(W):
        return 1.0
    return min(1.0, sum(W[:st - 1]) + W[st - 1] * GEN["progress"])