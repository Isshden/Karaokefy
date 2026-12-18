"""Скачивание источника: YouTube-ссылка или локальный файл -> wav 44.1k stereo."""
from __future__ import annotations

import subprocess
from pathlib import Path

import yt_dlp

TARGET_SR = 44100


def is_url(source: str) -> bool:
    return source.startswith(("http://", "https://")) or source.startswith("ytsearch")


def _yt_opts(outtmpl: str, cookies: str | None, fmt: str) -> dict:
    opts = {
        "format": fmt,
        "outtmpl": outtmpl,
        "quiet": True,
        "noplaylist": True,
        "js_runtimes": {"node": {}},
        "remote_components": ["ejs:github"],
    }
    if cookies:
        if cookies.endswith(".txt"):
            opts["cookiefile"] = cookies
        elif ":" in cookies:
            browser, _, profile = cookies.partition(":")
            opts["cookiesfrombrowser"] = (browser, profile)
        else:
            opts["cookiesfrombrowser"] = (cookies,)
    return opts


def download(source: str, out_dir: Path, cookies: str | None = None) -> tuple[Path, dict]:
    """Возвращает (путь к wav, метаданные)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if is_url(source):
        return _download_youtube(source, out_dir, cookies)
    return _convert_local(source, out_dir)


def _download_youtube(source: str, out_dir: Path, cookies: str | None) -> tuple[Path, dict]:
    opts = _yt_opts(str(out_dir / "source.%(ext)s"), cookies, "bestaudio/best")
    opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "wav"}]
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(source, download=True)
    if "entries" in info:  # ytsearch
        info = info["entries"][0]
    wav = out_dir / "source.wav"
    if not wav.exists():
        raise FileNotFoundError(f"Не дождлись wav: {wav}")
    return wav, {"title": info.get("title"), "uploader": info.get("uploader"),
                 "duration": info.get("duration"), "url": info.get("webpage_url")}


def download_video(source: str, out_dir: Path, cookies: str | None) -> Path:
    """Видео для mp4-рендера: bestvideo+bestaudio -> mp4."""
    out_dir.mkdir(parents=True, exist_ok=True)
    opts = _yt_opts(str(out_dir / "video.%(ext)s"), cookies, "bv*+ba/b")
    opts["merge_output_format"] = "mp4"
    with yt_dlp.YoutubeDL(opts) as ydl:
        ydl.extract_info(source, download=True)
    return out_dir / "video.mp4"


def _convert_local(source: str, out_dir: Path) -> tuple[Path, dict]:
    src = Path(source)
    if not src.exists():
        raise FileNotFoundError(src)
    wav = out_dir / "source.wav"
    cmd = ["ffmpeg", "-y", "-i", str(src), "-ar", str(TARGET_SR), "-ac", "2",
           "-vn", str(wav)]
    subprocess.run(cmd, check=True, capture_output=True)
    return wav, {"title": src.stem, "duration": None, "url": str(src)}