"""Lettura del file di progetto (TOML) e parsing delle durate."""

from __future__ import annotations

import glob
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

AUDIO_EXT = {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi", ".gif"}

_DURATION_RE = re.compile(r"^(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m)?(?:(\d+(?:\.\d+)?)s)?$")


def parse_duration(value: str | int | float) -> float:
    """Converte '2h', '1h30m', '90m', '45s', '01:30:00' o 3600 in secondi."""
    if isinstance(value, (int, float)):
        seconds = float(value)
    else:
        text = value.strip().lower().replace(" ", "")
        if ":" in text:
            parts = [float(p) for p in text.split(":")]
            seconds = 0.0
            for part in parts:
                seconds = seconds * 60 + part
        elif re.fullmatch(r"\d+(?:\.\d+)?", text):
            seconds = float(text)
        else:
            m = _DURATION_RE.match(text)
            if not m or not any(m.groups()):
                raise ValueError(f"Durata non valida: {value!r} (esempi: 2h, 1h30m, 90m)")
            h, mi, s = (float(g) if g else 0.0 for g in m.groups())
            seconds = h * 3600 + mi * 60 + s
    if seconds <= 0:
        raise ValueError(f"La durata deve essere positiva: {value!r}")
    return seconds


def parse_resolution(value: str) -> tuple[int, int]:
    """'1920x1080' -> (1920, 1080). Accetta anche gli alias 1080p e 4k."""
    aliases = {"720p": "1280x720", "1080p": "1920x1080", "1440p": "2560x1440", "4k": "3840x2160"}
    text = aliases.get(value.lower(), value.lower())
    m = re.fullmatch(r"(\d+)x(\d+)", text)
    if not m:
        raise ValueError(f"Risoluzione non valida: {value!r}")
    w, h = int(m.group(1)), int(m.group(2))
    if w % 2 or h % 2:
        raise ValueError("Larghezza e altezza devono essere pari (richiesto da yuv420p)")
    return w, h


@dataclass
class AudioConfig:
    tracks: list[Path]
    shuffle: bool = False
    seed: int | None = None
    crossfade: float = 6.0
    loudness_lufs: float = -14.0
    true_peak: float = -1.5
    lra: float = 11.0
    fade_in: float = 3.0
    fade_out: float = 8.0
    bitrate: str = "256k"      # YouTube ricodifica comunque: 256k AAC e piu che sufficiente
    aac_coder: str = "fast"    # "fast" e ~2x piu veloce di "twoloop" (default ffmpeg)
    sample_rate: int = 48000


@dataclass
class VideoConfig:
    background: Path
    resolution: tuple[int, int] = (1920, 1080)
    fps: int = 30
    crf: int = 18
    preset: str = "slow"
    segment_seconds: float = 60.0
    clip_crossfade: float = 1.0

    @property
    def is_clip(self) -> bool:
        return self.background.suffix.lower() in VIDEO_EXT


@dataclass
class ProjectConfig:
    name: str
    duration: float
    output_dir: Path
    audio: AudioConfig
    video: VideoConfig
    title: str = ""
    extra: dict = field(default_factory=dict)  # sezione [metadata] libera


def _resolve_tracks(patterns: list[str], base: Path) -> list[Path]:
    """Espande glob (es. 'assets/audio/*.mp3') relativi al file di progetto."""
    found: list[Path] = []
    for pattern in patterns:
        full = pattern if Path(pattern).is_absolute() else str(base / pattern)
        matches = sorted(Path(p) for p in glob.glob(full))
        if not matches and Path(full).exists():
            matches = [Path(full)]
        found.extend(p for p in matches if p.suffix.lower() in AUDIO_EXT)
    if not found:
        raise ValueError(f"Nessuna traccia audio trovata per {patterns}")
    return found


def load_config(path: Path, duration_override: str | None = None) -> ProjectConfig:
    """Legge il TOML e restituisce la configurazione con percorsi assoluti."""
    path = Path(path).resolve()
    base = path.parent
    data = tomllib.loads(path.read_text(encoding="utf-8"))

    proj = data.get("project", {})
    aud = data.get("audio", {})
    vid = data.get("video", {})

    tracks = aud.get("tracks")
    if isinstance(tracks, str):
        tracks = [tracks]
    if not tracks:
        raise ValueError("[audio] tracks e obbligatorio")

    background = vid.get("background")
    if not background:
        raise ValueError("[video] background e obbligatorio (immagine o clip)")
    bg = Path(background)
    bg = bg if bg.is_absolute() else base / bg
    if not bg.exists():
        raise ValueError(f"Background non trovato: {bg}")

    audio = AudioConfig(
        tracks=_resolve_tracks(tracks, base),
        **{k: v for k, v in aud.items() if k != "tracks"},
    )
    video = VideoConfig(
        background=bg,
        resolution=parse_resolution(str(vid.get("resolution", "1920x1080"))),
        **{k: v for k, v in vid.items() if k not in ("background", "resolution")},
    )
    if audio.crossfade < 0:
        raise ValueError("crossfade non puo essere negativo")

    out = Path(proj.get("output_dir", "output"))
    out = out if out.is_absolute() else base / out
    name = proj.get("name") or path.stem

    return ProjectConfig(
        name=name,
        title=proj.get("title", ""),
        duration=parse_duration(duration_override or proj.get("duration", "2h")),
        output_dir=out / name,
        audio=audio,
        video=video,
        extra=data.get("metadata", {}),
    )
