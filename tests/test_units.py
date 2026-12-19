"""Test unitari: logica pura, nessun ffmpeg eseguito. Velocissimi."""

from pathlib import Path

import pytest

from plusmic.audio import build_cycle_filter, loudnorm_pass2_filter, plan_cycle
from plusmic.config import AudioConfig, VideoConfig, load_config, parse_duration, parse_resolution
from plusmic.ffmpeg import parse_loudnorm_json
from plusmic.render import build_chapters, format_timestamp, track_title
from plusmic.video import seamless_clip_filter


@pytest.mark.parametrize(
    "text,expected",
    [("2h", 7200), ("1h30m", 5400), ("90m", 5400), ("45s", 45), ("01:30:00", 5400),
     ("10:00", 600), ("3600", 3600), (120, 120), ("2.5h", 9000)],
)
def test_parse_duration(text, expected):
    assert parse_duration(text) == expected


@pytest.mark.parametrize("bad", ["", "abc", "2x", "-5", "0"])
def test_parse_duration_invalid(bad):
    with pytest.raises(ValueError):
        parse_duration(bad)


def test_parse_resolution():
    assert parse_resolution("1920x1080") == (1920, 1080)
    assert parse_resolution("4k") == (3840, 2160)
    with pytest.raises(ValueError):
        parse_resolution("1921x1080")  # dispari: non valido per yuv420p


def test_plan_cycle_math():
    plan = plan_cycle([180, 200, 150], crossfade=6)
    # S_k = somma(L_j, j<k) - k*d, poi spostato di -d per il taglio iniziale
    assert plan.starts == [0, 168, 362]
    assert plan.length == 530 - 3 * 6


def test_plan_cycle_without_crossfade():
    plan = plan_cycle([60, 60], crossfade=0)
    assert plan.starts == [0, 60]
    assert plan.length == 120


def test_plan_cycle_rejects_short_tracks():
    with pytest.raises(ValueError, match="troppo corte"):
        plan_cycle([10, 200], crossfade=6)


def test_cycle_filter_chains_all_inputs():
    graph = build_cycle_filter(3, 6, 512, 48000)
    assert graph.count("acrossfade") == 3          # n tracce + prima ripetuta = n crossfade
    assert "[3:a]" in graph                         # input extra (traccia 1 ripetuta)
    assert "atrim=start=6.000000:end=518.000000" in graph
    assert graph.endswith("[cycle]")


def test_cycle_filter_concat_when_no_crossfade():
    graph = build_cycle_filter(2, 0, 120, 48000)
    assert "concat=n=3" in graph and "acrossfade" not in graph


def test_loudnorm_json_and_pass2():
    stderr = 'blah\n[Parsed_loudnorm_0 @ 0x1] \n{\n "input_i" : "-20.5",\n "input_tp" : "-3.1",\n' \
             ' "input_lra" : "6.0",\n "input_thresh" : "-31.0",\n "target_offset" : "0.2"\n}\n'
    m = parse_loudnorm_json(stderr)
    assert m["input_i"] == "-20.5"
    f = loudnorm_pass2_filter(AudioConfig(tracks=[]), m)
    assert "measured_I=-20.5" in f and "linear=true" in f and f.endswith("aresample=48000")


def test_seamless_clip_filter():
    cfg = VideoConfig(background=Path("x.mp4"), clip_crossfade=1.0)
    graph = seamless_clip_filter(cfg, 10.0)
    assert "xfade=transition=fade:duration=1:offset=8.000" in graph
    assert seamless_clip_filter(cfg, 2.5) is None   # clip troppo corta: niente crossfade


def test_timestamps_and_titles():
    assert format_timestamp(65) == "1:05"
    assert format_timestamp(3725) == "1:02:05"
    assert format_timestamp(5, force_hours=True) == "0:00:05"
    assert track_title(Path("01_rainy_cafe-lofi.mp3")) == "Rainy Cafe Lofi"


def test_chapters_repeat_cycle():
    plan = plan_cycle([100, 100], crossfade=0)       # ciclo 200s
    chapters = build_chapters(["A", "B"], plan, duration=450)
    assert [(c.start, c.title) for c in chapters] == [
        (0, "A"), (100, "B"), (200, "A"), (300, "B"), (400, "A")]


def test_load_config_resolves_relative_paths(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "t1.mp3").write_bytes(b"")
    (tmp_path / "bg.jpg").write_bytes(b"")
    toml = tmp_path / "p.toml"
    toml.write_text('[project]\nname="x"\nduration="2h"\n[audio]\ntracks=["a/*.mp3"]\n'
                    '[video]\nbackground="bg.jpg"\nresolution="4k"\n')
    cfg = load_config(toml, duration_override="30m")
    assert cfg.duration == 1800
    assert cfg.audio.tracks == [tmp_path / "a" / "t1.mp3"]
    assert cfg.video.resolution == (3840, 2160) and not cfg.video.is_clip
    assert cfg.output_dir == tmp_path / "output" / "x"
