"""ASS-караоке (posловная подсветка) и рендер mp4: видео + минус + burned subtitles."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .transcribe import Word

FONT_FILES = {  # UI-имя -> файлы Windows (первый найденный)
    "arial": ["arialbd.ttf", "arial.ttf"],
    "segoe ui": ["segoeui.ttf"],
    "georgia": ["georgiab.ttf", "georgia.ttf"],
    "verdana": ["verdana.ttf"],
    "trebuchet ms": ["trebucbd.ttf", "trebuc.ttf"],
    "courier new": ["courbd.ttf", "cour.ttf"],
    "times new roman": ["timesbd.ttf", "times.ttf"],
    "impact": ["impact.ttf"],
}


def _hex(h: str) -> tuple:
    h = (h or "").lstrip("#")
    if len(h) != 6:
        return (230, 237, 243, 255)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4)) + (255,)

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Karaoke,{font},48,{wa},{wb},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,2,0,2,30,30,140,1
Style: Up,{font},48,{wb},{wb},&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,2,0,2,30,30,70,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _ass_color(rgb: tuple) -> str:
    r, g, b, a = rgb
    return f"&H{a:02X}{b:02X}{g:02X}{r:02X}"


def _ass_time(t: float) -> str:
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def write_ass(groups: list[list[Word]], out: Path, title: str = "",
              gap: float = 0.4, max_words: int = 9, style: dict | None = None) -> Path:
    """Word-level karaoke ASS: закраска побуквно; stable 2-line slots (top/bottom)."""
    style = style or {}
    font = style.get("font") or "Arial"
    wa = _ass_color(_hex(style.get("active", "#ff6b35")))
    wb = _ass_color(_hex(style.get("color", "#e6edf3")))
    from .lrc import _group_lines
    lines = _group_lines(groups, gap, max_words)

    def fill_text(line: list[Word], offset_cs: int = 0) -> str:
        text, prev_end = "", line[0].start
        for w in line:
            n = max(1, len(w.text))
            per = max(1, int((w.end - w.start) * 100) // n)
            lead = max(0, int((w.start - prev_end) * 100)) + (offset_cs if w is line[0] else 0)
            for j, ch in enumerate(w.text):
                text += "{\\k%d}" % (lead if j == 0 else per) + ch
            text += " "
            prev_end = w.end
        return text

    events = []
    for i, line in enumerate(lines):
        s = line[0].start
        s_next = lines[i + 1][0].start if i + 1 < len(lines) else None
        # верхний слот: поющая строка, ровно на своём вокале
        t_end = s_next if s_next is not None else line[-1].end + 0.3
        events.append(f"Dialogue: 0,{_ass_time(s)},{_ass_time(t_end)},"
                      f"Karaoke,,0,0,140,,{fill_text(line)}")
        # нижний слот: следующая строка белым (style Up), до своего начала
        if s_next is not None:
            plain = " ".join(w.text for w in lines[i + 1])
            events.append(f"Dialogue: 0,{_ass_time(s)},{_ass_time(s_next)},"
                          f"Up,,0,0,70,,{plain}")
    header = ASS_HEADER.format(w=1280, h=720, font=font, wa=wa, wb=wb)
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


def _font(size: int, font: str | None = None):
    from PIL import ImageFont
    cands = list(FONT_FILES.get((font or "").lower(), []))
    cands += ["arialbd.ttf", "arial.ttf", "DejaVuSans.ttf"]
    for name in cands:
        for d in ("C:/Windows/Fonts/", ""):
            p = d + name
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default(size)


def render_frames(instrumental: Path, lines, out_mp4: Path,
                  bg: Path | None = None, fps: int = 30, progress=None,
                  size: tuple[int, int] | None = None) -> Path:
    """Видео с текстом как в превью: непрерывная волна закраски по каждому слову.

    Кадры текста — PNG-sequence поверх фона; закраска = точный CSS-градиент превью."""
    import shutil
    import subprocess
    from PIL import Image, ImageDraw

    dur = _duration(instrumental)
    n_frames = max(1, int(dur * fps))
    tmp = out_mp4.parent / "_frames"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    W, H = size or (1920, 1080)  # универсальная 16:9 — плеер сам масштабит под монитор
    W -= W % 2
    H -= H % 2
    ZONE = round(H * 200 / 720)
    Y_TOP = round(ZONE * 40 / 200)
    Y_BOT = round(ZONE * 110 / 200)
    fbase = max(16, round(48 * H / 720))
    style = {}
    sp = out_mp4.parent / "other" / "style.json"
    if sp.exists():
        try:
            style = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            pass
    font = _font(fbase, style.get("font"))
    overlay_y = H - ZONE - round(H * 40 / 720)
    margin = round(W * 60 / 1280)
    WHITE = _hex(style.get("color", "#e6edf3"))
    ORANGE = _hex(style.get("active", "#ff6b35"))

    def draw_line(d, line, y, t):
        """Белый текст на img; оранжевая волна — отдельным слоем через маску."""
        layer = Image.new("RGBA", (W, ZONE), (0, 0, 0, 0))
        mask = Image.new("L", (W, ZONE), 0)
        ld, md = ImageDraw.Draw(layer), ImageDraw.Draw(mask)
        widths = [font.getlength(w.text) for w in line]
        total = sum(widths) + 12 * (len(line) - 1)
        if total > W - margin:  # длинная строка: шрифт уменьшается, чтобы влезть в кадр
            fnt = _font(max(24, int(fbase * (W - margin) / total)), style.get("font"))
            widths = [fnt.getlength(w.text) for w in line]
            total = sum(widths) + 12 * (len(line) - 1)
        else:
            fnt = font
        x = (W - total) / 2
        for w, wd in zip(line, widths):
            d.text((x, y), w.text, font=fnt, fill=WHITE)
            f = min(1.0, max(0.0, (t - w.start) / max(0.05, w.end - w.start)))
            if f > 0.0:
                ld.text((x, y), w.text, font=fnt, fill=ORANGE)
                md.rectangle((0, 0, min(W, max(0, int(x + wd * f))), ZONE), fill=255)
            x += wd + 12
        img.paste(layer, (0, 0), mask)

    for i in range(n_frames):
        t = i / fps
        idx = 0
        for j, line in enumerate(lines):
            if line[0].start <= t:
                idx = j
        img = Image.new("RGBA", (W, ZONE), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        draw_line(d, lines[idx], Y_TOP, t)
        if idx + 1 < len(lines):
            draw_line(d, lines[idx + 1], Y_BOT, -1)  # upcoming: только белый
        img.save(tmp / f"{i:05d}.png", compress_level=1)
        if progress:
            progress(0.85 * (i + 1) / n_frames, "frames")

    if bg:
        bg = Path(bg)
        loop = (["-stream_loop", "-1"] if bg.suffix.lower() in VIDEO_EXT
                else ["-loop", "1", "-framerate", str(fps)])
        bgargs = [*loop, "-i", str(bg)]
        if bg.suffix.lower() in VIDEO_EXT:
            vf_extra = (f"scale={W}:{H}:force_original_aspect_ratio=increase,"
                        f"crop={W}:{H},eq=brightness=-0.08,")
        else:
            import json
            rule, rect = "fit", None
            mj = bg.parent / "bg.json"
            if mj.exists():
                try:
                    m = json.loads(mj.read_text(encoding="utf-8"))
                    rule = m.get("rule") or "fit"
                    rect = m.get("rect")
                except Exception:
                    pass
            vf = ""
            if rect:
                x, y, w, h = rect
                vf = f"crop=iw*{w}:ih*{h}:round(iw*{x}):round(ih*{y}),"
            if rule == "stretch":
                vf += f"scale={W}:{H},"
            elif rule == "cover":
                vf += (f"scale={W}:{H}:force_original_aspect_ratio=increase,"
                       f"crop={W}:{H},")
            else:
                vf += (f"scale={W}:{H}:force_original_aspect_ratio=decrease,"
                       f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,color=0x0d1117,")
            vf_extra = vf + "eq=brightness=-0.08,"
    else:
        bgargs = ["-f", "lavfi", "-i", BG_GRADIENT]
        vf_extra = ""
    encodings = [["-c:v", "h264_nvenc", "-preset", "p4", "-cq", "23"],
                 ["-c:v", "libx264", "-crf", "21", "-pix_fmt", "yuv420p"]]
    last_err = b""
    for enc in encodings:
        cmd = (["ffmpeg", "-y", *bgargs, "-i", str(instrumental),
                "-framerate", str(fps), "-i", str(tmp / "%05d.png"),
                "-filter_complex",
                f"[0:v]{vf_extra}overlay=0:{overlay_y}:format=auto[v]",
                "-map", "[v]", "-map", "1:a", "-c:a", "aac", "-b:a", "192k",
                "-shortest"] + enc + ["-progress", "pipe:1", "-nostats", str(out_mp4)])
        import tempfile
        dur = _duration(instrumental)
        best = 0.0
        with tempfile.TemporaryFile() as errf:
            r = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errf)
            for raw in r.stdout:
                if progress and dur and raw.startswith(b"out_time_ms="):
                    t = _ms(raw) / 1_000_000
                    best = max(best, min(1.0, t / dur))
                    progress(0.85 + 0.15 * best, "encode")
            rc = r.wait()
            errf.seek(0)
            last_err = errf.read()
        if rc == 0:
            shutil.rmtree(tmp, ignore_errors=True)
            if progress:
                progress(1.0, "done")
            return out_mp4
    shutil.rmtree(tmp, ignore_errors=True)
    raise RuntimeError(last_err.decode("utf-8", "ignore")[-500:])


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


def _ms(raw: bytes) -> int:
    """out_time_ms из ffmpeg-прогресса: в начале кодирования там N/A."""
    v = raw.split(b"=")[1].strip()
    return int(v) if v.isdigit() else 0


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
                    t = _ms(raw) / 1_000_000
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