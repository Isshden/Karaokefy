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
    req = urllib.request.Request(url, headers={"User-Agent": f"Karaokefy/{__version__}"})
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


def align(official: list[list[Word]], asr_words: list[Word],
          gap: float = 0.4, max_words: int = 9) -> list[list[Word]] | None:
    """Выравниваем официальные слова по таймингам ASR (fuzzy-сопоставление).
    None — совпадение слабое (lrclib вернул чужой/translit текст): вызывающий
    откатывается на чистый ASR."""
    import difflib

    off = [w for g in official for w in g]
    if not off or not asr_words:
        return official
    sm = difflib.SequenceMatcher(
        a=[_norm(w.text) for w in off], b=[_norm(w.text) for w in asr_words])
    starts: list[float | None] = [None] * len(off)
    ends: list[float | None] = [None] * len(off)
    matched = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            matched += i2 - i1
            for k in range(i2 - i1):
                starts[i1 + k] = asr_words[j1 + k].start
                ends[i1 + k] = asr_words[j1 + k].end
    if matched / len(off) < 0.5:
        return None
    # forward-fill: неотмеченные слова — сразу после последнего отметленного
    prev_s = prev_e = starts[0] if starts[0] is not None else 0.0
    for i in range(len(off)):
        if starts[i] is not None:
            prev_s, prev_e = starts[i], ends[i]
        else:
            starts[i] = prev_e + 0.05
            ends[i] = starts[i] + 0.2
            prev_s, prev_e = starts[i], ends[i]
    flat = [Word(w.text, starts[i], ends[i]) for i, w in enumerate(off)]
    from .lrc import _group_lines
    return _group_lines([flat], gap, max_words)


def _norm(w: str) -> str:
    import re
    return re.sub(r"[^а-яa-z0-9]", "", w.lower())