"""Сервер для плеера: корень проекта (player + out) + /tracks.json."""
from __future__ import annotations

import json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


BG_FILES = ("bg.jpg", "bg.jpeg", "bg.png", "bg.webp", "bg.mp4", "bg.webm", "bg.mov")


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
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path in ("/", "/index.html"):
                self.path = "/player/index.html"
            super().do_GET()

        def do_POST(self):
            if self.path == "/save":
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(length))
                name = Path(str(data.get("name", ""))).name  # без path traversal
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
                for b in BG_FILES[1:]:  # убираем старые варианты фона
                    old = out / b
                    if old.exists() and old.name != f"bg{ext}":
                        old.unlink()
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
    out_dir = out_dir.resolve()
    print(f"Сервер: http://127.0.0.1:{port} (tracks: {len(tracks(out_dir))})")
    ThreadingHTTPServer(("127.0.0.1", port), make_handler(root, out_dir)).serve_forever()