# KaraokeMaker

Из YouTube-ссылки / аудио / видео → **минус** (вокал вырезан AI-сепарацией) + **текст с пословной подсветкой по таймингам** (web-плеер или готовый mp4).

## Быстрый старт (Windows)

1. Установи Python 3.10+ ([python.org](https://www.python.org/downloads/), галочка «Add to PATH»).
2. Двойной клик по **`install.bat`** — ставит всё нужное (torch с GPU-детектом, demucs, whisper, yt-dlp, ffmpeg).
3. Двойной клик по **`run.bat`** — проверяет зависимости (если чего-то нет — сам запускает установщик), поднимает сервер и открывает плеер в браузере.

В плеере: «Из сервера» → выбрать трек → Play._words подсвечиваются, клик по слову = перемотка.

## Правка трека

В плеере есть панель правки: слова редактируются прямо в инпутах,
`offset` сдвигает тайминги, `скорость` растягивает таймлайн и меняет playbackRate минуса.
«Превью» — пересчёт подсветки, «Сохранить» — сервер перезаписывает `lyrics.lrc` / `lyrics_plain.lrc` трека.

Ещё в плеере:
- **подпевка** — toggle guide-vocal (vocals.wav синхронно с минусом);
- **● Запись** — микрофон + минус → `record.webm` в папке трека.

## Генерация трека

```powershell
python -m karaoke "https://www.youtube.com/watch?v=..." --lang ru   # минус + LRC
python -m karaoke ... --render                                       # + karaoke.mp4
python -m karaoke --batch tracks.txt                                 # очередь
```

Локальный файл, ytsearch-поиск, cookies браузера (если YouTube просит вход) — см. аргументы `--help`.

## Слова

Приоритет: официальные synced-тексты из **lrclib.net** (бесплатный API),
выровненные по таймингам ASR (fuzzy-сопоставление) — точные word-тайминги.
Fallback: чистый ASR (faster-whisper). `--asr-lyrics` / `--no-align` — ручное управление.

## Тональность и темп

`--pitch 2 --tempo 0.9` — сдвиг минуса (и вокала) в полутонах/темпе через
rubberband (pitch-preserving). Удобно, когда трек не в твоей тональности.

## Результат (`out/<трек>/`)

| Файл | Что |
|------|-----|
| `instrumental.wav` | минус (вокал вырезан demucs) |
| `vocals.wav` | изолированный вокал (для проверки) |
| `lyrics.lrc` | word-level тайминги (подсветка слов) |
| `lyrics_plain.lrc` | line-level |
| `karaoke.mp4` | (с `--render`) видео + минус + прожжённая подсветка |

Audio-only источник (mp3/wav/flac…) → тот же mp4, но фон тёмный (видео не нужно).

## Пайплайн

`yt-dlp → wav → demucs (two-stems, GPU/CPU) → lrclib / faster-whisper → LRC/ASS → плеер / mp4`

- Сепарация: demucs `htdemucs` (~20s/трек на GPU); `--model htdemucs_ft` — чище минус.
- Подсветка в mp4: ASS `\k`-теги, энкод h264_nvenc (fallback libx264).

## Планы

- BS-RoFormer для сложных миксов (нужен venv на Python 3.12)
- Ручная правка таймингов, официальный LRC с выравниванием по вокалу

## License

MIT