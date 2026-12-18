"""Pitch/tempo сдвиг stems через rubberband (pitch-preserving)."""
from __future__ import annotations

import subprocess
from pathlib import Path


def _ratio(semitones: float) -> float:
    return 2 ** (semitones / 12)


def transpose_stem(src: Path, dst: Path, pitch: float, tempo: float) -> None:
    opts = []
    if tempo and tempo != 1.0:
        opts.append(f"tempo={tempo}")
    if pitch:
        opts.append(f"pitch={_ratio(pitch)}")
    if not opts:
        dst.write_bytes(src.read_bytes())
        return
    cmd = ["ffmpeg", "-y", "-i", str(src), "-af", "rubberband=" + ":".join(opts),
           "-ar", "44100", "-ac", "2", str(dst)]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.decode("utf-8", "ignore")[-400:])


def transpose_stems(out: Path, pitch: float, tempo: float) -> None:
    for name in ("instrumental.wav", "vocals.wav"):
        f = out / name
        if f.exists():
            transpose_stem(f, f.with_suffix(".tmp.wav"), pitch, tempo)
            f.with_suffix(".tmp.wav").replace(f)