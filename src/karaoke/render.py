"""ASS-караоке (posловная подсветка) и рендер mp4: видео + минус + burned subtitles."""
from __future__ import annotations

import subprocess
from pathlib import Path

from .transcribe import Word

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Karaoke,Arial,48,&H00356bff,&H00f3ede6,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,2,0,2,30,30,60,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _ass_time(t: float) -> str:
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def write_ass(groups: list[list[Word]], out: Path, title: str = "",
              gap: float = 0.4, max_words: int = 9) -> Path:
    """Word-level karaoke ASS: закраска побуквно; stable 2-line slots (top/bottom)."""
    from .lrc import _group_lines
    lines = _group_lines(groups, gap, max_words)

    def fill_text(line: list[Word]) -> str:
        text, prev_end = "", line[0].start
        for w in line:
            n = max(1, len(w.text))
            per = max(1, int((w.end - w.start) * 100) // n)
            lead = max(0, int((w.start - prev_end) * 100))
            for j, ch in enumerate(w.text):
                text += "{\\k%d}" % (lead if j == 0 else per) + ch
            text += " "
            prev_end = w.end
        return text

    events = []
    for i, line in enumerate(lines):
        text = fill_text(line)
        s = line[0].start
        s_next = lines[i + 1][0].start if i + 1 < len(lines) else None
        # верхний слот: строка i (для первой — сразу, дальше через секунду после конца предыдущей)
        t_start = s if i == 0 else s + 1
        t_end = (s_next + 1) if s_next is not None else line[-1].end + 0.3
        events.append(f"Dialogue: 0,{_ass_time(t_start)},{_ass_time(t_end)},"
                      f"Karaoke,,0,0,110,,{text}")
        # нижний слот: upcoming строка i+1 видна, пока верхняя не прокрутилась
        if i + 1 < len(lines):
            b_start = s if i == 0 else lines[i][0].start + 1
            events.append(f"Dialogue: 0,{_ass_time(b_start)},{_ass_time(s_next + 1)},"
                          f"Karaoke,,0,0,60,,{fill_text(lines[i + 1])}")
    header = ASS_HEADER.format(w=1280, h=720)
    if title:
        header += f"; {title}\n"
    out.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return out


def render(video: Path, instrumental: Path, ass: Path, out_mp4: Path) -> Path:
    """Видео из video + звук из instrumental + burned ASS. GPU (nvenc), fallback libx264."""
    ass_escaped = str(ass).replace("\\", "/").replace(":", "\\:")
    vf = f"subtitles='{ass_escaped}'"
    base = ["ffmpeg", "-y", "-i", str(video), "-i", str(instrumental),
            "-map", "0:v:0", "-map", "1:a:0", "-vf", vf, "-c:a", "aac", "-b:a", "192k"]
    gpu = base + ["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23", str(out_mp4)]
    r = subprocess.run(gpu, capture_output=True)
    if r.returncode != 0:
        r = subprocess.run(base + ["-c:v", "libx264", "-crf", "21", "-pix_fmt", "yuv420p", str(out_mp4)],
                           capture_output=True)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "ignore")[-500:])
    return out_mp4


def find_bg(out: Path) -> Path | None:
    """Фон, сохранённый из плеера (other/bg.jpg / bg.mp4 …) — для --render."""
    for b in BG_FILES:
        for d in (out / "other", out):  # other/ — новое место, корень — старые треки
            f = d / b
            if f.exists():
                return f
    return None


BG_FILES = ("bg.jpg", "bg.jpeg", "bg.png", "bg.webp", "bg.mp4", "bg.webm", "bg.mov")
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".opus"}
VIDEO_EXT = {".mp4", ".mkv", ".webm", ".mov", ".avi"}
# спокойный тёмно-синий градиент (не броский, не отвлекает)
BG_GRADIENT = "gradients=s=1280x720:r=30:c0=0x0d1117:c1=0x1b2838:c2=0x233240:duration=86400"


def _duration(path: Path) -> float:
    import json
    import subprocess
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration", "-of", "json", str(path)],
                       capture_output=True)
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except Exception:
        return 0.0


def render_audio(instrumental: Path, ass: Path, out_mp4: Path,
                 bg: Path | None = None, progress=None) -> Path:
    """Видео из audio-only источника: фон (градиент или свой bg) + минус + burned ASS."""
    ass_escaped = str(ass).replace("\\", "/").replace(":", "\\:")
    vf = f"subtitles='{ass_escaped}'"
    if bg:
        bg = Path(bg)
        loop = (["-stream_loop", "-1"] if bg.suffix.lower() in VIDEO_EXT
                else ["-loop", "1", "-framerate", "30"])
        vf = ("scale=1280:720:force_original_aspect_ratio=increase,"
              f"crop=1280:720,eq=brightness=-0.08," + vf)
        base = ["ffmpeg", "-y", *loop, "-i", str(bg), "-i", str(instrumental)]
    else:
        base = ["ffmpeg", "-y", "-f", "lavfi", "-i", BG_GRADIENT,
                "-i", str(instrumental)]
    base += ["-vf", vf, "-c:a", "aac", "-b:a", "192k", "-shortest"]
    dur = _duration(instrumental)
    best = 0.0
    encodings = [["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23"],
                 ["-c:v", "libx264", "-crf", "21", "-pix_fmt", "yuv420p"]]
    last_err = b""
    for enc in encodings:
        cmd = base + enc + ["-progress", "pipe:1", "-nostats", str(out_mp4)]
        import tempfile
        with tempfile.TemporaryFile() as errf:
            r = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf)
            for raw in r.stdout:
                if progress and dur and raw.startswith(b"out_time_ms="):
                    t = int(raw.split(b"=")[1] or 0) / 1_000_000
                    best = max(best, min(1.0, t / dur))
                    progress(best)
            rc = r.wait()
            errf.seek(0)
            last_err = errf.read()
        if rc == 0:
            if progress:
                progress(1.0)
            return out_mp4
    raise RuntimeError(last_err.decode("utf-8", "ignore")[-500:])