"""Официальные текст+тайминги из lrclib.net (бесплатный API, без ключей)."""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

from . import __version__
from .transcribe import Word

_TAG = re.compile(r"\[(ti|ar|al|au|length|offset):[^\]]*\]", re.I)
_TIME = re.compile(r"\[(\d{1,3}):(\d{2}(?:\.\d{1,3})?)\]")


def search(query: str, timeout: int = 15) -> list[dict]:
    url = "https://lrclib.net/api/search?" + urllib.parse.urlencode({"q": query})
    req = urllib.request.Request(url, headers={"User-Agent": f"KaraokeMaker/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def best_synced(title: str, artist: str = "", duration: float | None = None) -> dict | None:
    """Лучший кандидат с synced-текстом; при.duration — близкий по длине."""
    for q in (f"{artist} {title}".strip(), title):
        try:
            hits = search(q)
        except Exception:
            continue
        for h in hits:
            if not h.get("syncedLyrics"):
                continue
            if duration and h.get("duration"):
                if abs(h["duration"] - duration) > 10:
                    continue
            return h
    return None


def parse_synced(text: str) -> list[tuple[float, list[str]]]:
    """[(start, [слова]), ...] — метаданные и пустые строки отбрасываются."""
    lines = []
    for raw in text.splitlines():
        tag = _TAG.sub("", raw)
        times = list(_TIME.finditer(tag))
        if not times:
            continue
        words = tag[times[-1].end():].split()
        if not words:
            continue
        lines.append((int(times[0].group(1)) * 60 + float(times[0].group(2)), words))
    lines.sort()
    return lines


def to_words(lines: list[tuple[float, list[str]]], fallback_tail: float = 3.0) -> list[list[Word]]:
    """Line-level -> word-level: тайминги слов интерполируются по строке."""
    groups = []
    for i, (start, words) in enumerate(lines):
        end = lines[i + 1][0] if i + 1 < len(lines) else start + fallback_tail
        dur = max(0.2, end - start)
        step = dur / len(words)
        groups.append([Word(w, start + k * step, start + (k + 1) * step)
                       for k, w in enumerate(words)])
    return groups


def split_title(title: str) -> tuple[str, str]:
    """'Artist - Title' -> (artist, title)."""
    if " - " in title:
        a, _, t = title.partition(" - ")
        return a.strip(), t.strip()
    return "", title