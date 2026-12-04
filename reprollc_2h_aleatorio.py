#!/usr/bin/env python3
"""Crea y reproduce una cola aleatoria de vídeos recomprimidos, limitada a 2 horas."""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import json
import os
import random
import subprocess
from pathlib import Path


SOURCE = Path("/media/livin/ssdBeebox/VIDEOSLLC_RECOMPRIMIDOS")
OUTPUT_DIR = Path.home() / ".local" / "share" / "reprollc" / "playlists"
PLAYLIST = OUTPUT_DIR / "Recomprimidos_aleatorio_2_horas.m3u"
INDEX = OUTPUT_DIR / "Recomprimidos_aleatorio_2_horas_indice.txt"
METADATA = OUTPUT_DIR / "Recomprimidos_aleatorio_2_horas_indice.json"
DURATION_CACHE = OUTPUT_DIR / "Recomprimidos_duraciones.json"
LOG = Path.home() / ".local" / "state" / "reprollc" / "mpv-2h-aleatorio.log"
LIMIT_SECONDS = 2 * 60 * 60
VIDEO_EXTS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".mts", ".m2ts", ".3gp"}


def duration(path: Path) -> tuple[Path, float]:
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nk=1:nw=1", str(path)],
            text=True, capture_output=True, timeout=20, check=True,
        )
        return path, float(result.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return path, 0.0


def format_time(seconds: float) -> str:
    value = int(round(seconds))
    hours, remainder = divmod(value, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def load_duration_cache() -> dict[str, dict]:
    try:
        data = json.loads(DURATION_CACHE.read_text(encoding="utf-8"))
        return data.get("files", {}) if data.get("source") == str(SOURCE) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def indexed_durations(videos: list[Path]) -> list[tuple[Path, float]]:
    """Reutiliza duraciones y analiza solamente archivos nuevos o modificados."""
    cache = load_duration_cache()
    measured: dict[str, dict] = {}
    pending: list[Path] = []
    for path in videos:
        key = str(path)
        try:
            stat = path.stat()
        except OSError:
            continue
        row = cache.get(key)
        if row and row.get("size") == stat.st_size and row.get("mtime_ns") == stat.st_mtime_ns:
            measured[key] = row
        else:
            pending.append(path)

    if pending:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(12, (os.cpu_count() or 4) * 2)) as pool:
            results = list(pool.map(duration, pending))
        for path, seconds in results:
            try:
                stat = path.stat()
            except OSError:
                continue
            measured[str(path)] = {"size": stat.st_size, "mtime_ns": stat.st_mtime_ns, "duration": seconds}

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    temporary = DURATION_CACHE.with_suffix(".tmp")
    temporary.write_text(json.dumps({
        "source": str(SOURCE), "updated": dt.datetime.now().astimezone().isoformat(),
        "files": measured,
    }, ensure_ascii=False), encoding="utf-8")
    temporary.replace(DURATION_CACHE)
    return [(path, float(measured.get(str(path), {}).get("duration", 0.0))) for path in videos]


def main(index_only: bool = False) -> int:
    if not SOURCE.is_dir():
        subprocess.run(["zenity", "--error", "--title=ReproLLC", f"--text=No está montada la unidad:\n{SOURCE}"])
        return 2

    videos = [path for path in SOURCE.rglob("*") if path.is_file() and path.suffix.lower() in VIDEO_EXTS]
    measured = indexed_durations(videos)
    if index_only:
        print(json.dumps({"indexed": len(measured), "cache": str(DURATION_CACHE)}, ensure_ascii=False))
        return 0
    random.SystemRandom().shuffle(videos)
    durations = {str(path): seconds for path, seconds in measured}
    measured = [(path, durations.get(str(path), 0.0)) for path in videos]

    queue: list[tuple[Path, float]] = []
    total = 0.0
    for path, seconds in measured:
        if seconds <= 0 or seconds > LIMIT_SECONDS:
            continue
        if total + seconds <= LIMIT_SECONDS:
            queue.append((path, seconds))
            total += seconds

    if not queue:
        subprocess.run(["zenity", "--error", "--title=ReproLLC", "--text=No se encontraron vídeos reproducibles."])
        return 3

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    PLAYLIST.write_text("#EXTM3U\n" + "".join(f"#EXTINF:{seconds:.3f},{path.name}\n{path}\n" for path, seconds in queue), encoding="utf-8")
    now = dt.datetime.now().astimezone()
    lines = [
        "REPROLLC · COLA ALEATORIA DE RECOMPRIMIDOS · MÁXIMO 2 HORAS",
        f"Creada: {now:%Y-%m-%d %H:%M:%S %Z}",
        f"Origen: {SOURCE}",
        f"Vídeos disponibles: {len(videos)}",
        f"Vídeos en cola: {len(queue)}",
        f"Duración total: {format_time(total)}",
        "",
    ]
    lines.extend(f"{number:04d}  {format_time(seconds)}  {path}" for number, (path, seconds) in enumerate(queue, 1))
    INDEX.write_text("\n".join(lines) + "\n", encoding="utf-8")
    METADATA.write_text(json.dumps({
        "created": now.isoformat(), "source": str(SOURCE), "available": len(videos),
        "queued": len(queue), "duration_seconds": total,
        "playlist": str(PLAYLIST), "items": [{"path": str(path), "duration": seconds} for path, seconds in queue],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    LOG.parent.mkdir(parents=True, exist_ok=True)
    log = LOG.open("w", encoding="utf-8")
    subprocess.Popen([
        "mpv", f"--playlist={PLAYLIST}", "--fullscreen", "--hwdec=auto-safe", "--vo=gpu",
        "--profile=fast", "--scale=bilinear", "--dscale=bilinear", "--cscale=bilinear",
        "--interpolation=no", "--deband=no", "--correct-downscaling=no", "--sigmoid-upscaling=no",
        "--video-unscaled=no", "--autofit-larger=1920x1080", "--framedrop=decoder",
        "--video-sync=audio", "--osc=no", "--keep-open=no", "--force-window=yes",
        "--title=ReproLLC 2 horas aleatorio — ${filename}",
    ], stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    print(json.dumps({"available": len(videos), "queued": len(queue), "duration": format_time(total), "index": str(INDEX), "playlist": str(PLAYLIST)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--index-only", action="store_true")
    args = parser.parse_args()
    raise SystemExit(main(index_only=args.index_only))
