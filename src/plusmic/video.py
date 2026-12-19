"""Costruzione del video: un segmento breve codificato una volta e poi ripetuto.

Per un'immagine statica si codifica un segmento di 60s; per una clip si
codifica la clip (resa seamless con un crossfade fine->inizio). Nel mux
finale il segmento viene ripetuto con `-stream_loop -1 -c:v copy`: zero
ricodifica, quindi 10 ore di video costano quanto 60 secondi.
"""

from __future__ import annotations

from pathlib import Path

from .config import VideoConfig
from .ffmpeg import Runner


def scale_crop(width: int, height: int) -> str:
    """Riempie il frame senza bande nere: scala per eccesso e ritaglia al centro."""
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1"
    )


def x264_args(cfg: VideoConfig, still: bool) -> list[str]:
    """Parametri H.264 consigliati per YouTube (yuv420p, GOP di 2s per i clip)."""
    gop = cfg.fps * (10 if still else 2)
    args = ["-c:v", "libx264", "-preset", cfg.preset, "-crf", str(cfg.crf),
            "-pix_fmt", "yuv420p", "-g", str(gop), "-r", str(cfg.fps)]
    if still:
        args[2:2] = ["-tune", "stillimage"]
    return args


def build_still_segment_args(cfg: VideoConfig, out: Path) -> list[str]:
    w, h = cfg.resolution
    return [
        "-loop", "1", "-framerate", str(cfg.fps), "-i", str(cfg.background),
        "-vf", f"{scale_crop(w, h)},format=yuv420p",
        "-t", f"{cfg.segment_seconds:g}",
        *x264_args(cfg, still=True),
        "-an", str(out),
    ]


def seamless_clip_filter(cfg: VideoConfig, clip_duration: float) -> str | None:
    """Filtergraph che rende una clip ripetibile senza scatto.

    Output = clip[d..L-d] + dissolvenza(clip[L-d..L] -> clip[0..d]).
    L'ultimo frame dell'output e la clip al tempo d, esattamente dove il loop
    riparte. Durata risultante: L - d.
    """
    d = cfg.clip_crossfade
    if d <= 0 or clip_duration <= 3 * d:
        return None
    w, h = cfg.resolution
    return (
        f"[0:v]fps={cfg.fps},{scale_crop(w, h)},format=yuv420p,split[s1][s2];"
        f"[s1]trim=start={d:g},setpts=PTS-STARTPTS[a];"
        f"[s2]trim=end={d:g},setpts=PTS-STARTPTS[b];"
        f"[a][b]xfade=transition=fade:duration={d:g}:offset={clip_duration - 2 * d:.3f},format=yuv420p[v]"
    )


def build_clip_segment_args(cfg: VideoConfig, clip_duration: float, out: Path) -> list[str]:
    w, h = cfg.resolution
    graph = seamless_clip_filter(cfg, clip_duration)
    args = ["-i", str(cfg.background)]
    if graph:
        args += ["-filter_complex", graph, "-map", "[v]"]
    else:
        args += ["-vf", f"fps={cfg.fps},{scale_crop(w, h)},format=yuv420p", "-map", "0:v"]
    return [*args, *x264_args(cfg, still=False), "-an", str(out)]


def render_segment(runner: Runner, cfg: VideoConfig, out: Path, clip_duration: float | None) -> None:
    """Step E: segmento video ripetibile."""
    if cfg.is_clip:
        assert clip_duration is not None
        args = build_clip_segment_args(cfg, clip_duration, out)
        step = "E. segmento video (clip seamless)"
    else:
        args = build_still_segment_args(cfg, out)
        step = "E. segmento video (immagine statica)"
    runner.run(args, step=step)


def render_thumbnail(runner: Runner, cfg: VideoConfig, out: Path) -> None:
    """Step G: anteprima 1280x720 JPG come base per la miniatura YouTube."""
    runner.run(
        ["-i", str(cfg.background), "-frames:v", "1", "-vf", scale_crop(1280, 720), "-q:v", "2", str(out)],
        step="G. thumbnail 1280x720",
    )
