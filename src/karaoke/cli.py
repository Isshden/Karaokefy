"""CLI: source -> минус + вокал + LRC с таймингами.

Использование:
    python -m karaoke <ссылка_или_файл> [--out DIR] [--lang ru] [--render]
    python -m karaoke --batch tracks.txt [--out DIR]
    python -m karaoke --serve out [--port 8765]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from . import download, separate, transcribe, lrc, lyrics_source, state

# HF-кэш моделей (whisper/whisperx) по-дефолту в проект — на C: может не быть
# места; юзерский HF_HOME важнее дефолта.
import os
os.environ.setdefault("HF_HOME", str(Path(__file__).resolve().parents[2] / "models" / "hf"))


def _slug(name: str) -> str:
    return re.sub(r"[^\w\- ]", "", name or "track").strip().replace(" ", "_")[:60]


def _move(src: Path, dst: Path) -> None:
    """replace с ретраями: файл может быть кратковременно открыт (стрим плеера)."""
    for i in range(4):
        try:
            src.replace(dst)
            return
        except PermissionError:
            time.sleep(2)
    src.replace(dst)


def _wx_align(out: Path, lyrics_dir: Path, groups, words, meta) -> None:
    """whisperx forced alignment в отдельном venv; при сбое — тайминги ASR."""
    vpy = Path(__file__).resolve().parents[2] / ".venv-wx" / "Scripts" / "python.exe"
    if not vpy.exists():
        return
    import os
    import subprocess
    env = dict(os.environ)  # HF_HOME уже выставлен на уровне cli (кэш в проекте)
    tmp = lyrics_dir / "words_aligned.json"
    r = subprocess.run([str(vpy), str(Path(__file__).with_name("wx_align.py")),
                        str(out / "vocals.wav"), str(lyrics_dir / "words.json"),
                        str(tmp)], capture_output=True, text=True, env=env)
    if r.returncode != 0:
        print(f"      -> whisperx failed: {(r.stderr or '').strip()[-150:]}")
        return
    try:
        al = json.loads(tmp.read_text(encoding="utf-8"))
        norm = lambda s: s.lower().strip(".,!?\"' ")
        pairs, i, j = [], 0, 0
        while i < len(words) and j < len(al):
            if norm(al[j]["w"]) == norm(words[i].text):
                pairs.append((i, j))
                i += 1
                j += 1
            else:
                i += 1  # слово потерялось у whisperx — остаётся тайминг ASR
        if len(pairs) < 0.8 * len(words):
            print(f"      -> whisperx: совпало {len(pairs)}/{len(words)}, тайминги ASR")
            return
        for i, j in pairs:
            words[i].start, words[i].end = al[j]["s"], al[j]["e"]
        meta["lyrics_source"] = f"{meta.get('lyrics_source', 'asr')}+whisperx"
        print(f"      -> whisperx forced alignment ({len(pairs)}/{len(words)} слов)")
    finally:
        tmp.unlink(missing_ok=True)


def _wx_or_asr(out: Path, lyrics_dir: Path, args, meta, t0) -> list:
    """whisperx end-to-end (ASR+align в .venv-wx); при отсутствии/сбое — faster-whisper ASR."""
    import os
    import subprocess
    vpy = Path(__file__).resolve().parents[2] / ".venv-wx" / "Scripts" / "python.exe"
    if vpy.exists() and not args.no_wx:
        env = dict(os.environ)
        tmp = lyrics_dir / "wx_e2e.json"
        # стримим вывод сабпроцесса в лог живьём (иначе 5 мин тишины)
        proc = subprocess.Popen([str(vpy), str(Path(__file__).with_name("wx_transcribe.py")),
                                 str(out / "vocals.wav"), args.lang or "-", args.whisper, str(tmp)],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, env=env)
        for ln in proc.stdout:
            print(ln.rstrip())
        rc = proc.wait()
        if rc == 0:
            data = json.loads(tmp.read_text(encoding="utf-8"))
            tmp.unlink(missing_ok=True)
            meta["lyrics_source"] = "whisperx"
            meta["_wx_e2e"] = True
            print(f"      -> whisperx end-to-end ({len(data['words'])} слов, {time.time() - t0:.0f}s)")
            return [[transcribe.Word(w["w"], w["s"], w["e"]) for w in g] for g in data["groups"]]
        print(f"      -> whisperx e2e failed (code {rc}); fallback ASR")
    groups = transcribe.transcribe(out / "vocals.wav", lang=args.lang,
                                   model_size=args.whisper,
                                   progress=lambda f: state.GEN.update(progress=f))
    meta["lyrics_source"] = "asr"
    print(f"      -> ASR ({time.time() - t0:.0f}s)")
    return groups


def process(source: str, args) -> None:
    t0 = time.time()
    state.GEN.update(stage=1, progress=0.0, t0=t0)
    work = Path(args.out)
    print(f"[1/4] Скачивание: {source}")
    wav, meta = download.download(source, work / "_src", cookies=args.cookies)
    title = meta.get("title") or "track"
    out = work / _slug(title)
    out.mkdir(parents=True, exist_ok=True)
    lyrics_dir = out / "lyrics"
    other_dir = out / "other"
    lyrics_dir.mkdir(exist_ok=True)
    other_dir.mkdir(exist_ok=True)
    print(f"      -> {title} ({time.time() - t0:.0f}s)")

    print(f"[2/4] Разделение ({args.model}, device={separate.device()})")
    state.GEN.update(stage=2, progress=0.0)
    stems = separate.separate(wav, out, model=args.model)
    for name, path in (("instrumental.wav", stems["instrumental"]),
                       ("vocals.wav", stems["vocals"])):
        _move(path, out / name)
    if args.pitch or args.tempo != 1.0:
        from . import transpose
        transpose.transpose_stems(out, args.pitch, args.tempo)
        print(f"      -> pitch {args.pitch:+} полутонов, tempo {args.tempo}")
    print(f"      -> instrumental + vocals ({time.time() - t0:.0f}s)")

    print("[3/4] Слова")
    state.GEN.update(stage=3, progress=0.0)
    official = None
    if not args.asr_lyrics:
        artist, t = lyrics_source.split_title(title)
        official = lyrics_source.best_synced(t, artist, meta.get("duration"))
    if official:
        off_groups = lyrics_source.to_words(
            lyrics_source.parse_synced(official["syncedLyrics"]))
        if args.no_align:
            groups, meta["lyrics_source"] = off_groups, f"lrclib:{official['id']}"
            print(f"      -> официальные ({time.time() - t0:.0f}s)")
        else:
            asr_groups = transcribe.transcribe(
                out / "vocals.wav", lang=args.lang, model_size=args.whisper,
                progress=lambda f: state.GEN.update(progress=f))
            asr_words = [w for g in asr_groups for w in g]
            aligned = lyrics_source.align(off_groups, asr_words, args.gap, 9)
            if aligned is None:
                groups, meta["lyrics_source"] = asr_groups, "asr"
                print(f"      -> lrclib не совпал, чистый ASR ({time.time() - t0:.0f}s)")
            else:
                groups, meta["lyrics_source"] = aligned, f"lrclib:{official['id']}+align"
                print(f"      -> официальные + выравнивание ({time.time() - t0:.0f}s)")
    else:
        groups = _wx_or_asr(out, lyrics_dir, args, meta, t0)
    words = [w for g in groups for w in g]
    (lyrics_dir / "words.json").write_text(
        json.dumps([{"w": w.text, "s": round(w.start, 2), "e": round(w.end, 2)}
                    for w in words], ensure_ascii=False), encoding="utf-8")
    if not args.no_wx and not meta.get("_wx_e2e"):
        _wx_align(out, lyrics_dir, groups, words, meta)

    print("[4/4] LRC")
    state.GEN.update(stage=4, progress=0.0)
    lrc.write_lrc(groups, lyrics_dir / "lyrics.lrc", title=title, gap=args.gap)
    lrc.write_plain_lrc(groups, lyrics_dir / "lyrics_plain.lrc", gap=args.gap)
    (lyrics_dir / "lyrics.txt").write_text(
        " ".join(w.text for w in words) + "\n", encoding="utf-8")
    (other_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                         encoding="utf-8")

    if args.render:
        from . import render
        print("[5/5] mp4-рендер (видео + минус + ASS)")
        style = {}
        sp = other_dir / "style.json"
        if sp.is_file():
            style = json.loads(sp.read_text(encoding="utf-8"))
        ass = render.write_ass(groups, lyrics_dir / "lyrics.ass", title=title,
                               gap=args.gap, style=style)
        src = Path(source)
        if download.is_url(source):
            video = download.download_video(source, work / "_src", args.cookies)
            mp4 = render.render(video, out / "instrumental.wav", ass, out / "karaoke.mp4")
        elif src.suffix.lower() in render.AUDIO_EXT:
            bg = Path(args.bg) if args.bg else render.find_bg(out)
            mp4 = render.render_audio(out / "instrumental.wav", ass, out / "karaoke.mp4",
                                      bg=bg)
        else:
            mp4 = render.render(src, out / "instrumental.wav", ass, out / "karaoke.mp4")
        print(f"      -> {mp4} ({time.time() - t0:.0f}s)")

    print(f"Готово за {time.time() - t0:.0f}s -> {out}")
    state.GEN.update(progress=1.0)


def _sources(args) -> list[str]:
    if args.batch:
        lines = Path(args.batch).read_text(encoding="utf-8").splitlines()
        return [ln.strip() for ln in lines if ln.strip() and not ln.startswith("#")]
    return [args.source] if args.source else []


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Karaokefy: минус + таймированные слова")
    p.add_argument("source", nargs="?", help="YouTube-ссылка, ytsearch1:запрос или локальный файл")
    p.add_argument("--batch", help="Файл со списком источников (по строке)")
    p.add_argument("--out", default="out", help="Каталог результата")
    p.add_argument("--lang", default=None, help="Язык вокала (ru/en/...), иначе авто")
    p.add_argument("--model", default="htdemucs", help="Demucs-модель")
    p.add_argument("--whisper", default="large-v3", help="Размер Whisper-модели")
    p.add_argument("--gap", type=float, default=0.4, help="Пауза для разбиения на строки, c")
    p.add_argument("--cookies", default=None,
                   help="Браузер (edge/chrome/firefox), «firefox:путь_к_профилю» или cookies.txt")
    p.add_argument("--asr-lyrics", action="store_true",
                   help="Force ASR-текст вместо официальных слов из lrclib")
    p.add_argument("--no-align", action="store_true",
                   help="Не выравнивать официальные слова по ASR-таймингам")
    p.add_argument("--no-wx", action="store_true",
                   help="Пропустить whisperx-выравнивание (тайминги ASR)")
    p.add_argument("--pitch", type=float, default=0.0,
                   help="Сдвиг тональности минуса в полутонах")
    p.add_argument("--tempo", type=float, default=1.0,
                   help="Темп минуса (0.5-2.0), pitch-preserving")
    p.add_argument("--bg", default=None,
                   help="Фон для audio-only mp4: картинка или видео (по умолчанию градиент)")
    p.add_argument("--render", action="store_true",
                   help="Дополнительно отрендерить karaoke.mp4 (видео + минус + ASS)")
    p.add_argument("--serve", metavar="DIR", help="Запустить сервер для плеера (каталог out)")
    p.add_argument("--port", type=int, default=8765)
    args = p.parse_args(argv)

    if args.serve:
        from .serve import serve
        serve(Path(args.serve), args.port)
        return 0

    sources = _sources(args)
    if not sources:
        p.error("нужен source, --batch или --serve")
    for i, src in enumerate(sources, 1):
        print(f"\n=== [{i}/{len(sources)}] {src}")
        try:
            process(src, args)
        except Exception as e:
            print(f"  ОШИБКА: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())