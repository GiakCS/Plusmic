"""Costruzione dell'audio: playlist in crossfade, loop senza stacchi, loudness.

Idea chiave per video di 10 ore: NON si processano 10 ore di filtri.
1. Si crea UN "ciclo" della playlist (tracce in crossfade) che si richiude
   su se stesso senza stacco (loop seamless).
2. Si normalizza il ciclo a -14 LUFS (standard YouTube) con loudnorm a 2 passate.
3. Il ciclo viene ripetuto (-stream_loop) fino alla durata voluta e codificato
   in AAC una sola volta.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .config import AudioConfig
from .ffmpeg import Runner, parse_loudnorm_json


@dataclass(frozen=True)
class CyclePlan:
    """Dove inizia ogni traccia dentro il ciclo, e quanto dura il ciclo."""

    starts: list[float]
    length: float


def plan_cycle(durations: list[float], crossfade: float) -> CyclePlan:
    """Calcola la timeline del ciclo.

    Con n tracce e crossfade d, la catena e: t1, t2, ..., tn, t1 (t1 ripetuta).
    La traccia k inizia a S_k = somma(L_j, j<k) - k*d. Tagliando l'intervallo
    [d, S_n + d) si ottiene un ciclo che finisce esattamente dove ricomincia:
    il primo e l'ultimo campione sono entrambi t1 "pura" al tempo d.
    Lunghezza ciclo = somma(L) - n*d.

    Esempio: tracce 180s, 200s, crossfade 6s -> starts [0, 168], ciclo 368s.
    """
    if not durations:
        raise ValueError("Serve almeno una traccia")
    if crossfade > 0:
        short = [d for d in durations if d <= 2 * crossfade]
        if short:
            raise ValueError(
                f"Tracce troppo corte ({min(short):.1f}s) per un crossfade di {crossfade}s: "
                "ogni traccia deve durare piu del doppio del crossfade"
            )
    starts: list[float] = []
    t = 0.0
    for length in durations:
        starts.append(max(0.0, t - crossfade))
        t += length - crossfade
    return CyclePlan(starts=starts, length=sum(durations) - len(durations) * crossfade)


def build_cycle_filter(n_tracks: int, crossfade: float, cycle_length: float, sample_rate: int) -> str:
    """Filtergraph ffmpeg per il ciclo. Gli input sono le n tracce + la prima ripetuta.

    Esempio con 2 tracce (input 0,1 + input 2 = traccia 0 di nuovo):
      [0:a]aformat=...[i0];[1:a]aformat=...[i1];[2:a]aformat=...[i2];
      [i0][i1]acrossfade=d=6:c1=qsin:c2=qsin[x1];[x1][i2]acrossfade=...[x2];
      [x2]atrim=start=6:end=374,asetpts=PTS-STARTPTS[cycle]
    """
    fmt = f"aformat=sample_fmts=fltp:sample_rates={sample_rate}:channel_layouts=stereo"
    parts = [f"[{i}:a]{fmt}[i{i}]" for i in range(n_tracks + 1)]
    if crossfade > 0:
        prev = "i0"
        for i in range(1, n_tracks + 1):
            # qsin = curva "equal power": il volume percepito resta costante nel crossfade
            parts.append(f"[{prev}][i{i}]acrossfade=d={crossfade:g}:c1=qsin:c2=qsin[x{i}]")
            prev = f"x{i}"
    else:
        labels = "".join(f"[i{i}]" for i in range(n_tracks + 1))
        parts.append(f"{labels}concat=n={n_tracks + 1}:v=0:a=1[x]")
        prev = "x"
    start = crossfade
    parts.append(
        f"[{prev}]atrim=start={start:.6f}:end={start + cycle_length:.6f},asetpts=PTS-STARTPTS[cycle]"
    )
    return ";".join(parts)


def render_cycle(runner: Runner, tracks: list[Path], plan: CyclePlan, cfg: AudioConfig, out: Path) -> None:
    """Step A: crea il ciclo in crossfade (FLAC lossless, intermedio)."""
    args: list[str] = []
    for track in [*tracks, tracks[0]]:
        args += ["-i", str(track)]
    args += [
        "-filter_complex", build_cycle_filter(len(tracks), cfg.crossfade, plan.length, cfg.sample_rate),
        "-map", "[cycle]", "-c:a", "flac", str(out),
    ]
    runner.run(args, step="A. ciclo playlist con crossfade")


def measure_loudness(runner: Runner, src: Path, cfg: AudioConfig) -> dict:
    """Step B (pass 1): misura loudness integrata, true peak e LRA del ciclo."""
    stderr = runner.run(
        [
            "-i", str(src),
            "-af", f"loudnorm=I={cfg.loudness_lufs}:TP={cfg.true_peak}:LRA={cfg.lra}:print_format=json",
            "-f", "null", "-",
        ],
        step="B. loudnorm pass 1 (misura)",
        capture=True,
        loglevel="info",
    )
    if runner.dry_run:  # valori segnaposto: in dry-run il file non esiste
        return {"input_i": "-20.0", "input_tp": "-3.0", "input_lra": "7.0",
                "input_thresh": "-30.0", "target_offset": "0.0"}
    return parse_loudnorm_json(stderr)


def loudnorm_pass2_filter(cfg: AudioConfig, m: dict) -> str:
    """Filtro della pass 2: applica i valori misurati in modo lineare (gain costante)."""
    return (
        f"loudnorm=I={cfg.loudness_lufs}:TP={cfg.true_peak}:LRA={cfg.lra}"
        f":measured_I={m['input_i']}:measured_TP={m['input_tp']}"
        f":measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}"
        f":offset={m['target_offset']}:linear=true:print_format=summary,"
        f"aresample={cfg.sample_rate}"  # loudnorm lavora a 192 kHz: si torna a 48 kHz
    )


def normalize_cycle(runner: Runner, src: Path, measured: dict, cfg: AudioConfig, out: Path) -> None:
    """Step C (pass 2): applica la normalizzazione al ciclo."""
    runner.run(
        ["-i", str(src), "-af", loudnorm_pass2_filter(cfg, measured), "-c:a", "flac", str(out)],
        step="C. loudnorm pass 2 (applica)",
    )


def render_final_audio(runner: Runner, cycle: Path, duration: float, cfg: AudioConfig, out: Path) -> None:
    """Step D: ripete il ciclo fino alla durata, fade in/out, codifica AAC."""
    fades = []
    if cfg.fade_in > 0:
        fades.append(f"afade=t=in:st=0:d={cfg.fade_in:g}")
    if cfg.fade_out > 0:
        fades.append(f"afade=t=out:st={max(0.0, duration - cfg.fade_out):.3f}:d={cfg.fade_out:g}")
    args = ["-stream_loop", "-1", "-i", str(cycle)]
    if fades:
        args += ["-af", ",".join(fades)]
    args += [
        "-t", f"{duration:.3f}",
        "-c:a", "aac", "-aac_coder", cfg.aac_coder, "-b:a", cfg.bitrate, "-ar", str(cfg.sample_rate), "-ac", "2",
        str(out),
    ]
    runner.run(args, step="D. audio finale (loop + fade + AAC)")
