"""Wrapper minimale attorno a ffmpeg/ffprobe.

Ogni comando eseguito viene stampato e salvato in un log (commands.log),
cosi puoi rileggerlo, copiarlo e rilanciarlo a mano per studiarlo.
"""

from __future__ import annotations

import json
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


class FFmpegError(RuntimeError):
    """ffmpeg o ffprobe hanno restituito un codice di errore."""


def require_binaries() -> None:
    """Verifica che ffmpeg e ffprobe siano installati e nel PATH."""
    missing = [b for b in ("ffmpeg", "ffprobe") if shutil.which(b) is None]
    if missing:
        raise FFmpegError(
            f"Mancano {', '.join(missing)}. Installa ffmpeg "
            "(Ubuntu: sudo apt install ffmpeg | macOS: brew install ffmpeg | "
            "Windows: winget install Gyan.FFmpeg)."
        )


@dataclass
class Runner:
    """Esegue ffmpeg registrando ogni comando.

    dry_run=True stampa i comandi senza eseguirli: utile per capire
    cosa succedera prima di lanciare un render di ore.
    """

    dry_run: bool = False
    log_file: Path | None = None
    quiet: bool = False

    def run(
        self,
        args: list[str],
        *,
        step: str,
        capture: bool = False,
        loglevel: str = "error",
    ) -> str:
        """Lancia `ffmpeg <args>` e restituisce lo stderr se capture=True."""
        cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", loglevel]
        if not capture:
            cmd.append("-stats")  # mostra avanzamento (time=, speed=) a terminale
        cmd += [str(a) for a in args]
        self._log(step, cmd)
        if self.dry_run:
            return ""
        proc = subprocess.run(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE if (capture or self.quiet) else None,
            text=True,
        )
        if proc.returncode != 0:
            tail = (proc.stderr or "")[-3000:]
            raise FFmpegError(f"Step '{step}' fallito (exit {proc.returncode}).\n{tail}")
        return proc.stderr or ""

    def _log(self, step: str, cmd: list[str]) -> None:
        line = shlex.join(cmd)
        if not self.quiet:
            print(f"\n▶ [{step}]\n  {line}")
        if self.log_file is not None:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            with self.log_file.open("a", encoding="utf-8") as fh:
                fh.write(f"# {datetime.now():%Y-%m-%d %H:%M:%S}  {step}\n{line}\n\n")


def probe(path: Path) -> dict:
    """Restituisce formato e stream di un file media (JSON di ffprobe)."""
    proc = subprocess.run(
        [
            "ffprobe", "-v", "error", "-print_format", "json",
            "-show_format", "-show_streams", str(path),
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise FFmpegError(f"ffprobe non riesce a leggere {path}: {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def probe_duration(path: Path) -> float:
    """Durata in secondi di un file audio/video."""
    info = probe(path)
    try:
        return float(info["format"]["duration"])
    except (KeyError, ValueError) as exc:
        raise FFmpegError(f"Durata non disponibile per {path}") from exc


def parse_loudnorm_json(stderr: str) -> dict:
    """Estrae il blocco JSON stampato da `loudnorm=print_format=json` (pass 1)."""
    start = stderr.rfind("{")
    end = stderr.rfind("}")
    if start == -1 or end < start:
        raise FFmpegError("Output di loudnorm non trovato nello stderr di ffmpeg")
    return json.loads(stderr[start : end + 1])
