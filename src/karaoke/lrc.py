"""Генерация LRC из word-level таймингов."""
from __future__ import annotations

from pathlib import Path

from .transcribe import Word


def _stamp(t: float) -> str:
    m, s = divmod(max(0.0, t), 60)
    return f"[{int(m):02d}:{s:05.2f}]"


def _group_lines(groups: list[list[Word]], gap: float = 0.4,
                 max_words: int = 9) -> list[list[Word]]:
    """Строка = segment-ам Whisper (фразы), длинные режем по паузе/лимиту."""
    lines: list[list[Word]] = []
    for group in groups:
        cur: list[Word] = []
        for w in group:
            if cur and (w.start - cur[-1].end > gap or len(cur) >= max_words):
                lines.append(cur)
                cur = []
            cur.append(w)
        if cur:
            lines.append(cur)
    return lines


def write_lrc(groups: list[list[Word]], out: Path, title: str = "",
              gap: float = 0.4) -> Path:
    """Word-level LRC: у каждого слова свой тег — классическое караоке-подсвечивание."""
    lines = _group_lines(groups, gap)
    content = []
    if title:
        content.append(f"[ti:{title}]")
    content.append("[00:00.00]KaraokeMaker")
    for line in lines:
        parts = [_stamp(w.start) + w.text for w in line]
        content.append(" ".join(parts))
    out.write_text("\n".join(content) + "\n", encoding="utf-8")
    return out


def write_plain_lrc(groups: list[list[Word]], out: Path, gap: float = 0.4) -> Path:
    """Line-level LRC: один тег на строку."""
    lines = _group_lines(groups, gap)
    content = [_stamp(line[0].start) + " ".join(w.text for w in line) for line in lines]
    out.write_text("\n".join(content) + "\n", encoding="utf-8")
    return out