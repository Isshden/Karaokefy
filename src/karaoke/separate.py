"""Разделение на вокал/минус через demucs (two-stems)."""
from __future__ import annotations

from pathlib import Path

import torch


def device() -> str:
    return "cuda" if torch.cuda.is_available() else "cpu"


def separate(src: Path, out_dir: Path, model: str = "htdemucs") -> dict[str, Path]:
    """Возвращает {'vocals': Path, 'instrumental': Path}. Минус = no_vocals."""
    import demucs.separate

    args = [
        "--two-stems=vocals",
        "-n", model,
        "-o", str(out_dir),
        "--device", device(),
        str(src),
    ]
    demucs.separate.main(args)

    voc = list(out_dir.glob(f"{model}/*/vocals.wav"))
    ins = list(out_dir.glob(f"{model}/*/no_vocals.wav"))
    if not voc or not ins:
        raise FileNotFoundError(f"demucs не создал stems в {out_dir}/{model}")
    return {"vocals": voc[0], "instrumental": ins[0]}