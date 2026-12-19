"""Test end-to-end: genera asset demo, renderizza 60s di video e verifica il risultato.

Esegui solo questi con:  pytest -m integration
Saltali con:             pytest -m "not integration"
"""

import json
import re
import shutil
import subprocess

import pytest

from plusmic.config import load_config
from plusmic.demo import make_demo
from plusmic.ffmpeg import Runner, probe
from plusmic.render import render

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg non installato"),
]


def integrated_loudness(path) -> float:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    return float(re.findall(r"I:\s+(-?\d+\.\d) LUFS", out)[-1])


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    base = tmp_path_factory.mktemp("demo")
    toml = make_demo(Runner(quiet=True), base, seconds=25, duration="60s")
    cfg = load_config(toml)
    final = render(cfg, quiet=True)
    return cfg, final


def test_output_has_expected_streams(rendered):
    cfg, final = rendered
    info = probe(final)
    kinds = {s["codec_type"]: s for s in info["streams"]}
    assert kinds["video"]["codec_name"] == "h264"
    assert (kinds["video"]["width"], kinds["video"]["height"]) == cfg.video.resolution
    assert kinds["video"]["pix_fmt"] == "yuv420p"
    assert kinds["audio"]["codec_name"] == "aac"
    assert abs(float(info["format"]["duration"]) - 60) < 0.5


def test_loudness_is_normalized(rendered):
    cfg, final = rendered
    # tolleranza 1 LU: il fade in/out abbassa un poco la media
    assert abs(integrated_loudness(final) - cfg.audio.loudness_lufs) < 1.0


def test_support_files(rendered):
    cfg, _ = rendered
    out = cfg.output_dir
    assert (out / "thumbnail.jpg").stat().st_size > 0
    assert (out / "tracklist.txt").read_text().startswith("0:00 Calm Morning")
    assert "acrossfade" in (out / "commands.log").read_text()
    manifest = json.loads((out / "render.json").read_text())
    assert len(manifest["tracks"]) == 3 and manifest["output"]["bytes"] > 0
    assert not (out / "work").exists()  # intermedi rimossi di default


def test_dry_run_executes_nothing(tmp_path):
    toml = make_demo(Runner(quiet=True), tmp_path, seconds=20, duration="10m")
    cfg = load_config(toml)
    final = render(cfg, dry_run=True, quiet=True)
    assert not final.exists()
    assert (cfg.output_dir / "commands.log").read_text().count("ffmpeg ") == 7
