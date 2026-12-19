"""Interfaccia a riga di comando: `plusmic render|demo|probe`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import load_config
from .demo import make_demo
from .ffmpeg import FFmpegError, Runner, probe, require_binaries
from .render import render


def _cmd_render(ns: argparse.Namespace) -> int:
    cfg = load_config(Path(ns.config), duration_override=ns.duration)
    render(cfg, dry_run=ns.dry_run, keep_work=ns.keep_work)
    return 0


def _cmd_demo(ns: argparse.Namespace) -> int:
    out = Path(ns.out)
    toml = make_demo(Runner(), out, duration=ns.duration)
    print(f"\n✔ Asset demo creati. Ora prova:\n  plusmic render {toml}")
    return 0


def _cmd_probe(ns: argparse.Namespace) -> int:
    info = probe(Path(ns.file))
    fmt = info["format"]
    print(f"File: {fmt['filename']}\nDurata: {float(fmt['duration']):.2f}s  Bitrate: {fmt.get('bit_rate')}")
    for s in info["streams"]:
        if s["codec_type"] == "video":
            print(f"  video: {s['codec_name']} {s['width']}x{s['height']} {s.get('r_frame_rate')} {s.get('pix_fmt')}")
        elif s["codec_type"] == "audio":
            print(f"  audio: {s['codec_name']} {s.get('sample_rate')}Hz {s.get('channels')}ch {s.get('bit_rate')}")
    if ns.json:
        print(json.dumps(info, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="plusmic", description="Render di video musicali lunghi per YouTube")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("render", help="renderizza un progetto TOML")
    r.add_argument("config", help="file di progetto, es. projects/example.toml")
    r.add_argument("--duration", help="sovrascrive la durata, es. 30m per un test veloce")
    r.add_argument("--dry-run", action="store_true", help="stampa i comandi ffmpeg senza eseguirli")
    r.add_argument("--keep-work", action="store_true", help="conserva i file intermedi in work/")
    r.set_defaults(func=_cmd_render)

    d = sub.add_parser("demo", help="genera tracce e sfondo sintetici per provare")
    d.add_argument("--out", default="demo", help="cartella di destinazione (default: demo)")
    d.add_argument("--duration", default="3m", help="durata del video demo (default: 3m)")
    d.set_defaults(func=_cmd_demo)

    pr = sub.add_parser("probe", help="mostra codec, durata e risoluzione di un file")
    pr.add_argument("file")
    pr.add_argument("--json", action="store_true", help="stampa anche il JSON completo di ffprobe")
    pr.set_defaults(func=_cmd_probe)
    return p


def main(argv: list[str] | None = None) -> int:
    ns = build_parser().parse_args(argv)
    try:
        require_binaries()
        return ns.func(ns)
    except (FFmpegError, ValueError, FileNotFoundError) as exc:
        print(f"✖ {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
