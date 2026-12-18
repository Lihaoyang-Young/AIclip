"""Real-media scalar and channel vectors. Tolerances frozen in D1."""
from __future__ import annotations

import subprocess
from pathlib import Path
import threading

import numpy as np
import pytest

from server.effects import Effect, sample, CurvePoint
from server.timeline_models import Timeline
from test_du05 import (AgentProvider, _prepare_stack, _add, _clips, _command, _probe,
                      _decode, _frame_rgb, _upload, _project_get, _video)


class Context:
    cancel_event = threading.Event()
    def check(self, **_): pass


def test_du06_transform_scale_position_crop_and_opacity_real_frames(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU06Geometry", videos=0)
        with client:
            source = tmp_path / "geometry.mp4"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
                "color=c=blue:s=320x180:r=30:d=2,drawbox=x=80:y=45:w=160:h=90:color=red:t=fill",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source)], check=True, capture_output=True)
            asset = _upload(client, pid, source, _project_get(client, pid)["project_revision"])
            current = _add(client, pid, current, asset, key="add")
            clip = _clips(current["timeline"], "video")[0]
            base = Timeline.model_validate(current["timeline"])
            vectors = [
                ("scale", 1.0, 2.0),
                ("position_x", 0.0, 0.25),
                ("position_y", 0.0, 0.25),
                ("opacity", 0.0, 1.0),
                *[(p, 0.0, 0.25) for p in ("crop_left", "crop_right", "crop_top", "crop_bottom")],
            ]
            for prop, start, end in vectors:
                ir = base.model_copy(deep=True)
                ir.tracks[0].clips[0].effects = [Effect(registry_id="transform", keyframes=[
                    {"property": prop, "time_us": 0, "value": start, "interpolation": "linear"},
                    {"property": prop, "time_us": 2_000_000, "value": end, "interpolation": "linear"},
                ])]
                directory = tmp_path / prop; directory.mkdir()
                path = app.state.timeline_service.renderer()._render(ir, directory, Context())["output"]
                _decode(path)
                assert int(next(s for s in _probe(path)["streams"] if s["codec_type"] == "video")["nb_read_frames"]) == 60
                a, b, c = (_frame_rgb(path, t) for t in (0.0, 1.0, 1.9))
                if prop == "scale":
                    assert a[360, 200, 2] > 240 and b[360, 200, 0] > 240 and c[360, 200, 0] > 240
                elif prop == "position_x":
                    assert a[360, 400, 0] > 240 and b[360, 400, 2] > 240 and c[360, 400, 2] > 240
                elif prop == "position_y":
                    assert a[220, 640, 0] > 240 and b[220, 640, 2] > 240 and c[220, 640, 2] > 240
                elif prop == "opacity":
                    assert a[360, 640].max() < 12 and abs(int(b[360, 640, 0]) - 126) < 12
                    assert abs(int(c[360, 640, 0]) - 240) < 12
                else:
                    y, x = {"crop_left": (360, 100), "crop_right": (360, 1180),
                            "crop_top": (40, 640), "crop_bottom": (680, 640)}[prop]
                    assert a[y, x, 2] > 240 and b[y, x].max() < 12 and c[y, x].max() < 12
                    assert b[360, 640, 0] > 240


@pytest.mark.parametrize("interpolation", ["linear", "hold", "smoothstep"])
@pytest.mark.parametrize("channels", [1, 2])
def test_du06_audio_keyframes_sample_exact_stereo_and_static_multiplier(tmp_path, monkeypatch, interpolation, channels):
    """Inspect actual renderer PCM prior to AAC: exact channels and sample clock."""
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name=f"DU06Audio{interpolation}", videos=0)
        with client:
            audio = tmp_path / "stereo.wav"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",
                ("aevalsrc=0.1*sin(2*PI*400*t)|0.15*sin(2*PI*1000*t):s=48000:d=2:c=stereo" if channels == 2 else
                 "aevalsrc=0.1*sin(2*PI*400*t):s=48000:d=2:c=mono"),
                "-c:a", "pcm_f32le", str(audio)], check=True, capture_output=True)
            asset = _upload(client, pid, audio, _project_get(client, pid)["project_revision"], media_type="audio")
            current = _add(client, pid, current, asset, track="audio-music", key="add-audio")
            clip = _clips(current["timeline"], "music")[0]
            points = [{"time_us": 0, "value": 0.25, "interpolation": interpolation},
                      {"time_us": 1_000_000, "value": 1.0, "interpolation": "linear"},
                      {"time_us": 2_000_000, "value": 0.5, "interpolation": "linear"}]
            current = _command(client, pid, current, [
                {"type": "set_audio", "clip_id": clip["id"], "volume": 0.8},
                {"type": "set_keyframes", "clip_id": clip["id"], "registry_id": "volume",
                 "property": "gain", "keyframes": points}], key="audio-curve")
            ir = Timeline.model_validate(current["timeline"])
            directory = tmp_path / "pcm"; directory.mkdir()
            rendered = app.state.timeline_service.renderer()._audio(ir, directory, {}, Context(), [], [])
            path = rendered[0][0]
            raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-"],
                                 check=True, capture_output=True).stdout
            pcm = np.frombuffer(raw, dtype="<f4").reshape(-1, 2)
            assert len(pcm) == 96_000
            time = np.arange(96_000) / 48_000
            curve = np.array([sample([CurvePoint(**p) for p in points], round(t*1e6)) for t in time])
            right = 0.15*np.sin(2*np.pi*1000*time) if channels == 2 else 0.1*np.sin(2*np.pi*400*time)
            reference = np.stack([0.1*np.sin(2*np.pi*400*time), right], axis=1) * curve[:, None] * 0.8
            # Output currently stores PCM s16: 1 LSB quantization plus float source.
            assert np.max(np.abs(pcm - reference)) < 0.00004
            if interpolation == "hold":
                assert abs(pcm[48_001, 0] - reference[48_001, 0]) < 0.00004


@pytest.mark.parametrize("kind", ["fade_in", "fade_out", "fade_black", "cross_dissolve", "hard_cut"])
def test_du06_each_transition_real_decode_rgb_and_duration(tmp_path, monkeypatch, kind):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name=f"DU06{kind}", videos=2)
        with client:
            for i, asset in enumerate(assets):
                current = _add(client, pid, current, asset, key=f"add-{i}")
            clips = _clips(current["timeline"], "video")
            command = {"type": "set_transition", "clip_id": clips[0]["id"], "transition_type": kind,
                       "duration_us": 0 if kind == "hard_cut" else 500_000}
            if kind not in {"fade_in", "fade_out"}:
                command["to_clip_id"] = clips[1]["id"]
            current = _command(client, pid, current, [command], key="transition")
            directory = tmp_path / "render"; directory.mkdir()
            result = app.state.timeline_service.renderer()._render(
                Timeline.model_validate(current["timeline"]), directory, Context())
            path = result["output"]
            probe = _probe(path)
            video = next(s for s in probe["streams"] if s["codec_type"] == "video")
            expected = 105 if kind == "cross_dissolve" else 120
            assert int(video["nb_read_frames"]) == expected
            _decode(path)
            for time, channel, expected_value in (
                (0.0, 0, 0 if kind == "fade_in" else 253),
                (1.0, 0, 253), (3.4 if kind == "cross_dissolve" else 3.9, 2, 254),
            ):
                rgb = _frame_rgb(path, time).mean((0, 1))
                assert abs(rgb[channel] - expected_value) <= 12, (kind, time, rgb)
            if kind == "fade_black":
                assert _frame_rgb(path, 2.0).mean() < 12
            if kind == "cross_dissolve":
                middle = _frame_rgb(path, 1.75).mean((0, 1))
                assert abs(middle[0] - 126) <= 12 and abs(middle[2] - 127) <= 12, middle
