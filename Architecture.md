---
project: KaraokeMaker
created: 2026-12-18
status: wip
type: architecture
tags: [projects, audio, ml]
---

# KaraokeMaker — архитектура

**Цель:** из аудио / видео / YouTube-ссылки → караоке-версия (минус + текст с пословной подсветкой по таймингам).

## Пайплайн

```
yt-dlp / файл → wav → [сепарация] → минус + вокал → [тайминги] → LRC/ASS → [рендер] → mp4 или плеер
```

## Модули

| # | Модуль | Инструмент | Заметки |
|---|--------|-----------|---------|
| 1 | Добыча аудио | `yt-dlp` + ffmpeg | ссылка/файл → wav 44.1k stereo |
| 2 | Минус (вырез vocals) | **BS-RoFormer / MelBand RoFormer** (SOTA, ~12.9 dB SDR) или **Demucs v4** (проще) | бэки/хоры режутся хуже; RTX 5070 Ti хватает |
| 3 | Тайминги текста | **WhisperX** (word-level timestamps) → свой LRC; готовый LRC — парсить напрямую | ошибки на chorus-повторах |
| 4 | Формат результата | A: web-плеер (howler.js + LRC + CSS) · B: FFmpeg-рендер ASS `\k` → mp4 | A — интерактив, B — для ТВ/проектора |

## Референсы (не изобретать)

- `Mihaly-Ma/karaoke-video-maker` — YouTube → видео с пословной подсветкой
- `karaoke-application` (GitHub topic) — home karaoke + DNN-сепарация
- `Subtitle Edit` — уже интегрировал WhisperX, связка обкатана
- UVR5 / Moises / LALAL.AI — проверка качества сепарации

## Стек

- Ядро: **Python** (ML-экосистема: yt-dlp, demucs/BS-RoFormer, WhisperX, ffmpeg).
- UI: web (быстрый MVP) или .NET/Blazor если хочется в родной.
- Рендер mp4: ffmpeg (ASS subtitles filter).

## Фазы MVP

1. **01 — Пайплайн-ядро:** скрипт `input → минус.wav + lyrics.lrc`, тест на 2–3 песнях (рус + англ).
2. **02 — UI:** плеер с подсветкой (web) — выбрать формат.
3. **03 — Рендер:** ffmpeg-экспорт mp4 (опционально).
4. **04 — Polish:** качество сепарации, выбор модели на трек, ручная правка таймингов.

## Риски

- Сепарация: бэки/хоры остаются в минусе →fallback на vocal-suppression.
- WhisperX путает повторы при поющих голосках → сверять с официальным LRC, если есть.
- Юридически: только личное использование.
- Time на трек: сепарация ~1–2 мин на GPU, WhisperX ~1–3 мин — приемлемо для MVP.

## Next

- [x] Фаза 01 прототип: end-to-end (Кино — «Пачка сигарет», 280s трек за 37s на GPU)
- [x] Фаза 03: `--render` → karaoke.mp4 с прожжённой подсветкой (nvenc, 47s на трек)
- [x] Официальные слова из lrclib (fallback ASR), batch, сервер для плеера
- [ ] Слушать результат в `player/index.html`, правки таймингов
- [ ] BS-RoFormer: нужен venv на Python 3.12 (audio-separator не ставится на 3.14)