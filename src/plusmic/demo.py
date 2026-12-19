"""Genera asset sintetici (tracce + sfondo) per provare la pipeline senza musica vera."""

from __future__ import annotations

from pathlib import Path

from .ffmpeg import Runner

# Accordi (frequenze in Hz) per tre "tracce" ambient di prova
CHORDS = {
    "01_calm_morning": (220.00, 277.18, 329.63),   # La maggiore
    "02_deep_focus": (196.00, 246.94, 293.66),     # Sol maggiore
    "03_night_rain": (174.61, 220.00, 261.63),     # Fa maggiore
}

DEMO_TOML = """\
[project]
name = "demo-focus"
title = "Demo Focus Music"
duration = "{duration}"
output_dir = "output"

[audio]
tracks = ["audio/*.flac"]
crossfade = 4.0
loudness_lufs = -14.0
fade_in = 2
fade_out = 4

[video]
background = "images/background.png"
resolution = "1280x720"
fps = 30
preset = "veryfast"
segment_seconds = 10
"""


def make_demo(runner: Runner, out_dir: Path, seconds: float = 40, duration: str = "3m") -> Path:
    """Crea out_dir/{audio,images,demo.toml} e restituisce il percorso del TOML."""
    (out_dir / "audio").mkdir(parents=True, exist_ok=True)
    (out_dir / "images").mkdir(parents=True, exist_ok=True)

    for name, freqs in CHORDS.items():
        args: list[str] = []
        for f in freqs:
            args += ["-f", "lavfi", "-i", f"sine=frequency={f}:sample_rate=48000:duration={seconds:g}"]
        args += ["-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.05:duration={seconds:g}"]
        mix = (
            f"amix=inputs={len(freqs) + 1}:normalize=0,lowpass=f=2500,"
            "tremolo=f=0.2:d=0.4,volume=0.25,aformat=channel_layouts=stereo"
        )
        args += ["-filter_complex", mix, "-c:a", "flac", str(out_dir / "audio" / f"{name}.flac")]
        runner.run(args, step=f"demo: traccia {name}")

    runner.run(
        ["-f", "lavfi", "-i", "gradients=s=1920x1080:c0=0x0f2027:c1=0x2c5364:x0=0:y0=0:x1=1920:y1=1080",
         "-frames:v", "1", str(out_dir / "images" / "background.png")],
        step="demo: immagine di sfondo",
    )
    toml = out_dir / "demo.toml"
    toml.write_text(DEMO_TOML.format(duration=duration), encoding="utf-8")
    return toml
