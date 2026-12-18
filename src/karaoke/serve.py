"""РЎРµСЂРІРµСЂ РґР»СЏ РїР»РµРµСЂР°: РєРѕСЂРµРЅСЊ РїСЂРѕРµРєС‚Р° (player + out) + /tracks.json + /generate."""
from __future__ import annotations

import contextlib
import json
import threading
import types
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import cli


BG_FILES = ("bg.jpg", "bg.jpeg", "bg.png", "bg.webp", "bg.mp4", "bg.webm", "bg.mov")

GEN = {"state": "idle", "source": "", "log": [], "error": "", "track": ""}


class _Cap:
    """РџРµСЂРµС…РІР°С‚ stdout РїР°Р№РїР»Р°Р№РЅР° -> Р¶РёРІРѕР№ С…РІРѕСЃС‚ Р»РѕРіР° РІ GEN."""

    def write(self, s):
        for ln in s.splitlines():
            if ln.strip():
                GEN["log"] = (GEN["log"] + [ln])[-30:]
        return len(s)

    def flush(self):
        pass


def _default_cookies():
    """Cookies Р±СЂР°СѓР·РµСЂР° РїРѕ-РґРµС„РѕР»С‚Сѓ (РїСЂРѕС„РёР»СЊ Zen, РµСЃР»Рё РµСЃС‚СЊ) вЂ” РґР»СЏ Р±РѕС‚-С‡РµРєР° YouTube."""
    profiles = Path.home() / "AppData" / "Roaming" / "Zen" / "Profiles"
    for d in profiles.glob("*"):
        return f"firefox:{d}"
    return None


def _generate(source: str, opts) -> None:
    GEN.update(state="running", source=source, log=[], error="", track="")
    try:
        with contextlib.redirect_stdout(_Cap()):
            cli.process(source, opts)
        tail = GEN["log"][-1] if GEN["log"] else ""
        if "-> " in tail:
            GEN["track"] = Path(tail.split("-> ")[-1].strip()).name
        GEN["state"] = "done"
    except Exception as e:
        GEN["error"] = str(e)
        GEN["state"] = "error"


def tracks(out_dir: Path) -> list[dict]:
    out = []
    for d in sorted(out_dir.iterdir()):
        if d.is_dir() and (d / "instrumental.wav").exists() and (d / "lyrics.lrc").exists():
            entry = {"name": d.name,
                     "audio": f"{d.name}/instrumental.wav",
                     "lrc": f"{d.name}/lyrics.lrc"}
            if (d / "vocals.wav").exists():
                entry["vocals"] = f"{d.name}/vocals.wav"
            bg = next((f"{d.name}/{b}" for b in BG_FILES if (d / b).exists()), None)
            if bg:
                entry["bg"] = bg
            out.append(entry)
    return out


def make_handler(root: Path, out_dir: Path):
    class Handler(SimpleHTTPRequestHandler):
        directory = str(root)

        def do_GET(self):
            if self.path == "/tracks.json":
                body = json.dumps(tracks(out_dir), ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.end_headers()
                self.wfile.write(body)
                return
            if self.path == "/status":
                body = json.dumps(GEN, ensure_ascii=False).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.end_headers()
                self.wfile.write(body)
                return
            if self.path in ("/", "/index.html"):
                self.path = "/player/index.html"
            super().do_GET()

        def do_POST(self):
            if self.path == "/generate":
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length))
                source = str(data.get("source", "")).strip()
                if not source:
                    self.send_error(400, "source required")
                    return
                if GEN["state"] == "running":
                    self.send_error(409, "busy")
                    return
                opts = types.SimpleNamespace(
                    out=str(out_dir), lang=data.get("lang") or None,
                    model="htdemucs", whisper="large-v3", gap=0.4,
                    cookies=data.get("cookies") or _default_cookies(),
                    asr_lyrics=bool(data.get("asr_lyrics", False)), no_align=False,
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
                name = Path(str(data.get("name", ""))).name  # Р±РµР· path traversal
                out = out_dir / name
                if not out.is_dir():
                    self.send_error(404, "track not found")
                    return
                from .lrc import _stamp
                word_lines, plain_lines = [], []
                for line in data.get("lines", []):
                    if not line:
                        continue
                    word_lines.append(" ".join(
                        _stamp(w["t"]) + w["w"] for w in line))
                    plain_lines.append(_stamp(line[0]["t"]) + " " +
                                       " ".join(w["w"] for w in line))
                (out / "lyrics.lrc").write_text("\n".join(word_lines) + "\n",
                                                encoding="utf-8")
                (out / "lyrics_plain.lrc").write_text("\n".join(plain_lines) + "\n",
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
                out = out_dir / name
                if not out.is_dir():
                    self.send_error(404, "track not found")
                    return
                (out / "record.webm").write_bytes(base64.b64decode(data["data"]))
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
                ext = str(data.get("ext", ".jpg")).lower()
                if ext not in (".jpg", ".jpeg", ".png", ".webp", ".mp4", ".webm", ".mov"):
                    self.send_error(400, "bad ext")
                    return
                out = out_dir / name
                if not out.is_dir():
                    self.send_error(404, "track not found")
                    return
                (out / f"bg{ext}").write_bytes(base64.b64decode(data["data"]))
                for b in BG_FILES[1:]:  # СѓР±РёСЂР°РµРј СЃС‚Р°СЂС‹Рµ РІР°СЂРёР°РЅС‚С‹ С„РѕРЅР°
                    old = out / b
                    if old.exists() and old.name != f"bg{ext}":
                        old.unlink()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok": true}')
                return
            self.send_error(404)

        def end_headers(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            super().end_headers()

        def do_OPTIONS(self):
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):  # С‚РёС€РёРЅР°
            pass

    return Handler


def serve(out_dir: Path, port: int) -> None:
    root = Path(__file__).resolve().parents[2]
    out_dir = out_dir.resolve()
    print(f"РЎРµСЂРІРµСЂ: http://127.0.0.1:{port} (tracks: {len(tracks(out_dir))})")
    ThreadingHTTPServer(("127.0.0.1", port), make_handler(root, out_dir)).serve_forever()
