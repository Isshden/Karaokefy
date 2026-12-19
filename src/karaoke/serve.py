"""Сервер для плеера: корень проекта (player + out) + /tracks.json + /generate."""
from __future__ import annotations

import contextlib
import json
import re
import threading
import types
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import cli, state

BG_FILES = ("bg.jpg", "bg.jpeg", "bg.png", "bg.webp", "bg.mp4", "bg.webm", "bg.mov")


class _Cap:
    """Перехват stdout пайплайна: лог + процент скачивания yt-dlp."""

    def write(self, s):
        for ln in s.splitlines():
            if ln.strip():
                state.GEN["log"] = (state.GEN["log"] + [ln])[-30:]
            if "[download]" in ln:
                m = re.findall(r"(\d+(?:\.\d+)?)%", ln)
                if m:
                    state.GEN["progress"] = float(m[-1]) / 100
            if "[wx]" in ln:
                m = re.findall(r"(\d+)%", ln)
                if m:
                    state.GEN["progress"] = int(m[-1]) / 100
        return len(s)

    def flush(self):
        pass


class _Pct:
    """Перехват stderr: tqdm demucs даёт '%' — берём последний."""

    def write(self, s):
        m = re.findall(r"(\d+)%", s)
        if m:
            state.GEN["progress"] = int(m[-1]) / 100
        return len(s)

    def flush(self):
        pass


def _default_cookies():
    """Cookies по-дефолту: любой установленный браузер.
    Firefox/Zen → путь к профилю, где реально лежит cookies.sqlite (yt-dlp
    резолвит путь, а не имя — имя директории не работает); Edge/Chrome/Brave
    → default-профиль (plain-имя → 1-tuple, profile=None)."""
    home = Path.home()
    for base in (home / "AppData" / "Roaming" / "Mozilla" / "Firefox" / "Profiles",
                 home / "AppData" / "Roaming" / "Zen" / "Profiles"):
        if not base.is_dir():
            continue
        for d in sorted(base.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if (d / "cookies.sqlite").exists():
                return f"firefox:{d}"
    bases = {"edge": ("Local", "Microsoft", "Edge", "User Data"),
             "chrome": ("Local", "Google", "Chrome", "User Data"),
             "brave": ("Local", "BraveSoftware", "Brave-Browser", "User Data")}
    for name, parts in bases.items():
        if (home / "AppData" / parts[0] / parts[1] / parts[2] / parts[3]).is_dir():
            return name
    return None


def _generate(source: str, opts) -> None:
    state.GEN.update(state="running", source=source, log=[], error="", track="",
                     stage=0, progress=0.0)
    try:
        with contextlib.redirect_stdout(_Cap()), contextlib.redirect_stderr(_Pct()):
            cli.process(source, opts)
        tail = state.GEN["log"][-1] if state.GEN["log"] else ""
        if "-> " in tail:
            state.GEN["track"] = Path(tail.split("-> ")[-1].strip()).name
        state.GEN["state"] = "done"
    except Exception as e:
        state.GEN["error"] = str(e)
        state.GEN["state"] = "error"


def _render_track(out: Path, lines) -> None:
    """Рендер karaoke.mp4 по сохранённым таймингам + фон (вызывается из /save)."""
    from . import render as R
    from .transcribe import Word
    try:
        state.GEN.update(state="running", track=out.name, error="", log=[], progress=0.0)
        groups = [[Word(w["w"], w["t"],
                        w["e"] if w.get("e") is not None else w["t"] + 0.4)
                   for w in line] for line in lines if line]
        bg = R.find_bg(out)
        R.render_frames(out / "instrumental.wav", groups, out / "karaoke.mp4",
                        bg=bg, progress=lambda f, ph=None: state.GEN.update(
                        progress=f, rphase=ph))
        state.GEN.update(state="done", progress=1.0)
    except Exception as e:
        state.GEN.update(state="error", error=str(e))


def tracks(out_dir: Path) -> list[dict]:
    out = []
    for d in sorted(out_dir.iterdir()):
        if d.is_dir() and (d / "instrumental.wav").exists() \
                and (d / "lyrics" / "lyrics.lrc").exists():
            entry = {"name": d.name,
                     "audio": f"{d.name}/instrumental.wav",
                     "lrc": f"{d.name}/lyrics/lyrics.lrc"}
            if (d / "vocals.wav").exists():
                entry["vocals"] = f"{d.name}/vocals.wav"
            bg = next((f"{d.name}/other/{b}" for b in BG_FILES
                       if (d / "other" / b).exists()), None)
            if bg:
                entry["bg"] = bg
                mj = d / "other" / "bg.json"
                if mj.exists():
                    try:
                        m = json.loads(mj.read_text(encoding="utf-8"))
                        if m.get("rule"):
                            entry["bg_rule"] = m["rule"]
                        if m.get("rect"):
                            entry["bg_rect"] = m["rect"]
                    except Exception:
                        pass
            out.append(entry)
    return out


def make_handler(root: Path, cfg: dict):
    class Handler(SimpleHTTPRequestHandler):
        directory = str(root)

        def end_headers(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            super().end_headers()

        def do_OPTIONS(self):
            self.send_response(204)
            self.end_headers()

        def do_GET(self):
            if self.path == "/tracks.json":
                body = json.dumps(tracks(cfg["out"]), ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/status":
                body = json.dumps({**state.GEN, "overall": state.overall()},
                                  ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.startswith("/download?"):
                from urllib.parse import parse_qs, quote
                name = Path(parse_qs(self.path.split("?", 1)[1])
                            .get("name", [""])[0]).name
                out = cfg["out"] / name
                if not out.is_dir():
                    self.send_error(404, "track not found")
                    return
                import io, zipfile
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                    for f in sorted(out.rglob("*")):
                        if f.is_file():
                            z.write(f, f.relative_to(out).as_posix())
                data = buf.getvalue()
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition",
                                 "attachment; filename*=UTF-8''" + quote(name + ".zip"))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if self.path.startswith("/style"):
                from urllib.parse import urlparse, parse_qs
                name = Path(parse_qs(urlparse(self.path).query).get("t", [""])[0]).name
                out = cfg["out"] / name
                sp = out / "other" / "style.json"
                data = sp.read_bytes() if sp.is_file() else b"{}"
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if self.path.startswith("/files/"):
                from urllib.parse import unquote
                rel = unquote(self.path[len("/files/"):])
                target = (cfg["out"] / rel).resolve()
                if not target.is_relative_to(cfg["out"].resolve()) or not target.is_file():
                    self.send_error(404)
                    return
                size = target.stat().st_size
                rng = self.headers.get("Range")
                start, end, partial = 0, size - 1, False
                if rng and rng.startswith("bytes="):
                    partial = True
                    a, _, b = rng[6:].partition("-")
                    start = int(a) if a else 0
                    end = min(int(b), size - 1) if b else size - 1
                self.send_response(206 if partial else 200)
                self.send_header("Content-Type", self.guess_type(str(target)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Accept-Ranges", "bytes")
                if partial:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length", str(end - start + 1))
                self.end_headers()
                with open(target, "rb") as f:  # хендл закрывается сразу: файл не блокируется
                    f.seek(start)
                    left = end - start + 1
                    while left > 0:
                        chunk = f.read(min(65536, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
                return
            if self.path.split("?")[0] in ("/", "/index.html"):
                html = (root / "player" / "index.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return
            super().do_GET()

        def do_POST(self):
            if self.path == "/generate":
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length))
                source = str(data.get("source", "")).strip()
                if not source:
                    self.send_error(400, "source required")
                    return
                if state.GEN["state"] == "running":
                    self.send_error(409, "busy")
                    return
                opts = types.SimpleNamespace(
                    out=str(cfg["out"]), lang=data.get("lang") or None,
                    model="htdemucs", whisper="large-v3", gap=0.4,
                    cookies=data.get("cookies") or _default_cookies(),
                    asr_lyrics=bool(data.get("asr_lyrics", False)), no_align=False,
                    no_wx=False,
                    pitch=float(data.get("pitch", 0) or 0),
                    tempo=float(data.get("tempo", 1) or 1),
                    bg=None, render=False)
                threading.Thread(target=_generate, args=(source, opts),
                                 daemon=True).start()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok": true}')
                return
            if self.path == "/save":
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length))
                name = Path(str(data.get("name", ""))).name  # без path traversal
                out = cfg["out"] / name
                if not out.is_dir():
                    self.send_error(404, "track not found")
                    return
                from .lrc import _stamp
                word_lines, plain_lines = [], []
                for line in data.get("lines", []):
                    if not line:
                        continue
                    word_lines.append(" ".join(
                        _stamp(w["t"]) + (_stamp(w["e"]) if w.get("e") is not None else "")
                        + w["w"] for w in line))
                    plain_lines.append(_stamp(line[0]["t"]) + " " +
                                       " ".join(w["w"] for w in line))
                threading.Thread(target=_render_track, args=(out, data.get("lines", [])),
                                 daemon=True).start()
                lyrics_dir = out / "lyrics"
                lyrics_dir.mkdir(exist_ok=True)
                (lyrics_dir / "lyrics.lrc").write_text("\n".join(word_lines) + "\n",
                                                encoding="utf-8")
                (lyrics_dir / "lyrics_plain.lrc").write_text("\n".join(plain_lines) + "\n",
                                                     encoding="utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok": true}')
                return
            if self.path == "/record":
                import base64
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length))
                name = Path(str(data.get("name", ""))).name
                out = cfg["out"] / name
                if not out.is_dir():
                    self.send_error(404, "track not found")
                    return
                other = out / "other"
                other.mkdir(exist_ok=True)
                (other / "record.webm").write_bytes(base64.b64decode(data["data"]))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok": true}')
                return
            if self.path == "/style":
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length))
                name = Path(str(data.get("name", ""))).name
                out = cfg["out"] / name
                if not out.is_dir():
                    self.send_error(404, "track not found")
                    return
                other = out / "other"
                other.mkdir(exist_ok=True)
                (other / "style.json").write_text(json.dumps(
                    {"color": str(data.get("color", "#e6edf3")),
                     "active": str(data.get("active", "#ff6b35")),
                     "font": str(data.get("font", ""))}, ensure_ascii=False),
                    encoding="utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok": true}')
                return
            if self.path == "/bg":
                import base64
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length))
                name = Path(str(data.get("name", ""))).name
                out = cfg["out"] / name
                if not out.is_dir():
                    self.send_error(404, "track not found")
                    return
                other = out / "other"
                other.mkdir(exist_ok=True)
                if data.get("data"):
                    ext = str(data.get("ext", ".jpg")).lower()
                    if ext not in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm", ".mov"):
                        self.send_error(400, "bad ext")
                        return
                    (other / f"bg{ext}").write_bytes(base64.b64decode(data["data"]))
                    for b in BG_FILES[1:]:  # убираем старые варианты фона
                        old = other / b
                        if old.exists() and old.name != f"bg{ext}":
                            old.unlink()
                if data.get("rule") or data.get("rect"):
                    (other / "bg.json").write_text(json.dumps(
                        {"rule": data.get("rule", "fit"), "rect": data.get("rect")},
                        ensure_ascii=False), encoding="utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok": true}')
                return
            self.send_error(404)

        def log_message(self, *a):  # тишина
            pass

    return Handler


def serve(out_dir: Path, port: int) -> None:
    root = Path(__file__).resolve().parents[2]
    cfg = {"out": out_dir.resolve()}
    print(f"Сервер: http://127.0.0.1:{port} (tracks: {len(tracks(cfg['out']))})")
    ThreadingHTTPServer(("127.0.0.1", port), make_handler(root, cfg)).serve_forever()