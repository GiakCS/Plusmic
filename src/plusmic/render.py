"""Orchestrazione del render completo (step A -> G) e file di supporto."""

from __future__ import annotations

import json
import random
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from . import audio, video
from .config import ProjectConfig
from .ffmpeg import Runner, probe, probe_duration


@dataclass(frozen=True)
class Chapter:
    start: float
    title: str


def format_timestamp(seconds: float, force_hours: bool = False) -> str:
    """Formato capitoli YouTube: 0:00, 12:34, 1:02:03."""
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h or force_hours:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def track_title(path: Path) -> str:
    """'01_rainy_cafe-lofi.mp3' -> 'Rainy Cafe Lofi'."""
    stem = path.stem
    head, _, rest = stem.partition("_")
    if head.isdigit() and rest:  # toglie il prefisso numerico di ordinamento
        stem = rest
    return " ".join(w.capitalize() for w in stem.replace("-", " ").replace("_", " ").split())


def build_chapters(titles: list[str], plan: audio.CyclePlan, duration: float) -> list[Chapter]:
    """Timeline di tutte le tracce su tutta la durata (il ciclo si ripete)."""
    chapters: list[Chapter] = []
    offset = 0.0
    while offset < duration:
        for title, start in zip(titles, plan.starts):
            t = offset + start
            if t >= duration:
                break
            chapters.append(Chapter(t, title))
        offset += plan.length
    return chapters


def write_tracklist(chapters: list[Chapter], duration: float, out: Path) -> None:
    force_h = duration >= 3600
    lines = [f"{format_timestamp(c.start, force_h)} {c.title}" for c in chapters]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def order_tracks(cfg: ProjectConfig) -> list[Path]:
    tracks = list(cfg.audio.tracks)
    if cfg.audio.shuffle:
        random.Random(cfg.audio.seed).shuffle(tracks)
    return tracks


def render(cfg: ProjectConfig, *, dry_run: bool = False, keep_work: bool = False, quiet: bool = False) -> Path:
    """Esegue la pipeline completa e restituisce il percorso del video finale."""
    out_dir = cfg.output_dir
    work = out_dir / "work"
    work.mkdir(parents=True, exist_ok=True)
    runner = Runner(dry_run=dry_run, log_file=out_dir / "commands.log", quiet=quiet)
    t0 = time.monotonic()

    def say(msg: str) -> None:
        if not quiet:
            print(msg)

    # --- Analisi input --------------------------------------------------------
    tracks = order_tracks(cfg)
    durations = [probe_duration(t) for t in tracks]
    plan = audio.plan_cycle(durations, cfg.audio.crossfade)
    loops = cfg.duration / plan.length
    say(f"Tracce: {len(tracks)} | ciclo playlist: {plan.length / 60:.1f} min | "
        f"durata video: {cfg.duration / 3600:.2f} h | ripetizioni ciclo: {loops:.1f}")

    clip_duration = probe_duration(cfg.video.background) if cfg.video.is_clip else None

    # --- Audio ----------------------------------------------------------------
    cycle_raw = work / "cycle_raw.flac"
    cycle_norm = work / "cycle_norm.flac"
    final_audio = work / "audio.m4a"
    audio.render_cycle(runner, tracks, plan, cfg.audio, cycle_raw)
    measured = audio.measure_loudness(runner, cycle_raw, cfg.audio)
    say(f"Loudness misurata: {measured['input_i']} LUFS, true peak {measured['input_tp']} dBTP "
        f"-> target {cfg.audio.loudness_lufs} LUFS")
    audio.normalize_cycle(runner, cycle_raw, measured, cfg.audio, cycle_norm)
    audio.render_final_audio(runner, cycle_norm, cfg.duration, cfg.audio, final_audio)

    # --- Video ----------------------------------------------------------------
    segment = work / "segment.mp4"
    video.render_segment(runner, cfg.video, segment, clip_duration)

    # --- Mux (step F) ---------------------------------------------------------
    final = out_dir / f"{cfg.name}.mp4"
    runner.run(
        [
            "-stream_loop", "-1", "-i", str(segment),   # video ripetuto all'infinito...
            "-i", str(final_audio),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c", "copy",                               # ...senza ricodificare nulla
            "-t", f"{cfg.duration:.3f}",                # ...tagliato alla durata esatta
            "-movflags", "+faststart",                  # indice all'inizio: streaming immediato
            str(final),
        ],
        step="F. mux finale (copy, nessuna ricodifica)",
    )

    thumb = out_dir / "thumbnail.jpg"
    video.render_thumbnail(runner, cfg.video, thumb)

    # --- File di supporto per la pubblicazione ------------------------------------
    titles = [track_title(t) for t in tracks]
    chapters = build_chapters(titles, plan, cfg.duration)
    write_tracklist(chapters, cfg.duration, out_dir / "tracklist.txt")

    manifest = {
        "name": cfg.name,
        "title": cfg.title,
        "duration_seconds": cfg.duration,
        "cycle_seconds": plan.length,
        "tracks": [{"file": str(t), "title": ti, "seconds": d, "cycle_start": s}
                   for t, ti, d, s in zip(tracks, titles, durations, plan.starts)],
        "loudness_measured": measured,
        "loudness_target_lufs": cfg.audio.loudness_lufs,
        "video": {"background": str(cfg.video.background), "resolution": list(cfg.video.resolution),
                  "fps": cfg.video.fps, "is_clip": cfg.video.is_clip},
        "metadata": cfg.extra,
        "dry_run": dry_run,
    }
    if not dry_run:
        manifest["output"] = {"file": str(final), "bytes": final.stat().st_size,
                              "probe": probe(final)["format"]}
    (out_dir / "render.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

    if not keep_work and not dry_run:
        shutil.rmtree(work, ignore_errors=True)

    say(f"\n✔ Fatto in {time.monotonic() - t0:.0f}s -> {final}")
    say(f"  tracklist: {out_dir / 'tracklist.txt'} | comandi: {out_dir / 'commands.log'}")
    return final
