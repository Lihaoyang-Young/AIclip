"""Strict P001/P002 R030 review-fix regressions: full-length PCM and AAC packets."""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import time

import numpy as np
import pytest

from server.effects import REGISTRY_VERSION, registry
from server.timeline_models import Canvas, Timeline
from test_du05 import (
    AgentProvider, _add, _clips, _command, _decode, _export, _job_by_id,
    _prepare_stack, _project_get, _timeline, _upload, _workspace,
)
from test_du07 import RenderContext, _set_fade, _video_audio, _wav
import server.timeline_render as timeline_render


def emit(name: str, **facts) -> None:
    root = os.environ.get("AICLIP_R030_FIX_RECORDS")
    if root:
        directory = Path(root)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{name}.json").write_text(
            json.dumps(facts, indent=2, allow_nan=False), encoding="utf-8")


def audit_aac_output(path: Path, expected_samples: int) -> tuple[np.ndarray, dict]:
    """Default full decode must be exact; packets must be continuous with exact priming/tail trim."""
    decode = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(path), "-vn",
        "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
    ], check=True, capture_output=True, timeout=120).stdout
    pcm = np.frombuffer(decode, dtype="<f4").reshape(-1, 2).astype(np.float64)
    assert len(pcm) == expected_samples, (
        f"full decode length {len(pcm)} != exact expected {expected_samples}: {path}")
    probe = json.loads(subprocess.run([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
        "-of", "json", str(path),
    ], check=True, capture_output=True, timeout=60).stdout)
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert (audio["codec_name"], int(audio["sample_rate"]), int(audio["channels"])) == ("aac", 48_000, 2)
    assert int(audio.get("initial_padding", -1)) == 1024
    if audio.get("duration_ts") is not None:
        assert int(audio["duration_ts"]) == expected_samples, audio.get("duration_ts")
    packets = json.loads(subprocess.run([
        "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_packets",
        "-show_entries", "packet=pts,duration:packet_side_data=skip_samples,discard_padding",
        "-of", "json", str(path),
    ], check=True, capture_output=True, timeout=60).stdout)["packets"]
    data_packets = math.ceil(expected_samples / 1024)
    assert len(packets) == data_packets + 1, (len(packets), data_packets + 1)
    pts = [int(packet["pts"]) for packet in packets]
    durations = [int(packet["duration"]) for packet in packets]
    assert pts[0] == -1024 and all(duration == 1024 for duration in durations[:-1]), (pts[:3], set(durations))
    expected_pts = [index * 1024 for index in range(data_packets)]
    assert pts[1:] == expected_pts, [
        (index + 1, pts[index], pts[index + 1], pts[index + 1] - pts[index])
        for index in range(len(pts) - 1) if pts[index + 1] - pts[index] != 1024
    ]
    first_side = (packets[0].get("side_data_list") or [{}])[0]
    assert int(first_side.get("skip_samples", 0)) == 1024
    assert int(first_side.get("discard_padding", 0)) == 0
    expected_discard = data_packets * 1024 - expected_samples
    assert durations[-1] in {1024, 1024 - expected_discard}
    presented_end = (
        pts[-1] + durations[-1] - expected_discard
        if durations[-1] == 1024 else pts[-1] + durations[-1]
    )
    assert presented_end == expected_samples
    for index, packet in enumerate(packets[1:], start=1):
        side = (packet.get("side_data_list") or [{}])[0]
        skip = int(side.get("skip_samples", 0))
        discard = int(side.get("discard_padding", 0))
        assert skip == 0, (index, side)
        assert discard == (expected_discard if index == len(packets) - 1 else 0), (index, side)
    facts = dict(
        path=str(path.resolve()), bytes=path.stat().st_size,
        decoded_samples=len(pcm), expected_samples=expected_samples,
        packet_count=len(packets), data_packets=data_packets,
        first_pts=pts[0], last_pts=pts[-1], all_duration_1024=all(d == 1024 for d in durations),
        last_packet_duration=durations[-1], presented_end_samples=presented_end,
        pts_contiguous=True, last_discard_padding=expected_discard,
        audio_duration_ts=audio.get("duration_ts"), duration_s=float(probe["format"]["duration"]),
    )
    return pcm, facts


def rms_window(pcm: np.ndarray, start: float, stop: float) -> float:
    segment = pcm[round(start * 48_000):round(stop * 48_000)]
    return float(np.sqrt(np.mean(segment ** 2)))


def render_dirs(app, ir: Timeline, root: Path, *, repeats: int = 3) -> tuple[list, list]:
    renderer = app.state.timeline_service.renderer()
    previews, finals = [], []
    for index in range(repeats):
        for kind, canvas, bucket in (
            ("preview", Canvas(width=640, height=360), previews),
            ("final", Canvas(width=1280, height=720), finals),
        ):
            directory = root / f"{kind}-{index}"
            directory.mkdir(parents=True, exist_ok=True)
            candidate = ir.model_copy(deep=True)
            candidate.canvas = canvas
            result = renderer._render(candidate, directory, RenderContext())
            _decode(Path(result["output"]))
            bucket.append(Path(result["output"]))
    return previews, finals


def test_r030_p001_repeated_preview_export_packets_full_decode_and_audible_tail(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R030P001Tail", videos=0)
        with client:
            red = _upload(client, pid, _video_audio(tmp_path / "red3.mp4", color="red",
                                                     frequency=440, seconds=3, amplitude=0.5),
                          _project_get(client, pid)["project_revision"], key="upload-red")
            blue = _upload(client, pid, _video_audio(tmp_path / "blue3.mp4", color="blue",
                                                      frequency=880, seconds=3, amplitude=0.5),
                           _project_get(client, pid)["project_revision"], key="upload-blue")
            current = _add(client, pid, current, red, key="add-red")
            current = _add(client, pid, current, blue, key="add-blue")
            videos = _clips(current["timeline"], "video")
            originals = _clips(current["timeline"], "original")
            current = _command(client, pid, current, [
                {"type": "trim_clip", "clip_id": videos[0]["id"], "source_in": 0,
                 "source_out": 2_000_000, "link_mode": "linked"},
                {"type": "move_clip", "clip_id": videos[1]["id"],
                 "timeline_start": 2_000_000, "link_mode": "linked"},
                {"type": "trim_clip", "clip_id": originals[0]["id"],
                 "source_out": 2_500_000, "link_mode": "current"},
                {"type": "move_clip", "clip_id": originals[1]["id"],
                 "timeline_start": 1_500_000, "link_mode": "current"},
            ], key="tail-geometry")
            originals = _clips(current["timeline"], "original")
            current = _command(client, pid, current, [
                _set_fade(originals[0]["id"], "fade_in", 0, 250_000),
                _set_fade(originals[0]["id"], "fade_out", 1_500_000, 1_000_000),
                _set_fade(originals[1]["id"], "fade_in", 0, 1_000_000),
            ], key="tail-fades")
            ir = Timeline.model_validate(current["timeline"])
            assert ir.duration_us == 5_000_000
            previews, finals = render_dirs(app, ir, tmp_path / "renders", repeats=3)
            records = []
            preview_pcms, final_pcms = [], []
            for kind, paths, bucket in (("preview", previews, preview_pcms), ("final", finals, final_pcms)):
                for index, path in enumerate(paths):
                    pcm, facts = audit_aac_output(path, 240_000)
                    bucket.append(pcm)
                    records.append(facts)
                    # Blue is full-gain until 4.5s, then 0.5s silent padding to 5.0s.
                    assert rms_window(pcm, 4.40, 4.48) > 0.1, (kind, index)
                    assert rms_window(pcm, 4.48, 4.50) > 0.05, (kind, index)
                    assert rms_window(pcm, 4.60, 4.95) < 1e-4, (kind, index)
            for index in range(3):
                assert float(np.max(np.abs(preview_pcms[index] - final_pcms[index]))) <= 1e-5
                assert float(np.max(np.abs(final_pcms[index] - final_pcms[0]))) <= 1e-5
            emit("P001-tail-padding-preview-export", timeline=current["timeline"], records=records,
                 rms_preview=[rms_window(preview_pcms[0], 4.40, 4.48),
                              rms_window(preview_pcms[0], 4.48, 4.50),
                              rms_window(preview_pcms[0], 4.60, 4.95)])


def test_r030_p001_continuous_audible_signal_through_4_48_to_end(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R030P001Continuous", videos=0)
        with client:
            asset = _upload(client, pid, _video_audio(tmp_path / "red5.mp4", color="red",
                                                       frequency=440, seconds=5, amplitude=0.5),
                            _project_get(client, pid)["project_revision"], key="upload-red5")
            current = _add(client, pid, current, asset, key="add-red5")
            original = _clips(current["timeline"], "original")[0]
            current = _command(client, pid, current, [
                {"type": "set_audio", "clip_id": original["id"], "volume": 0.8},
                _set_fade(original["id"], "fade_in", 0, 250_000),
            ], key="continuous-volume-fade")
            ir = Timeline.model_validate(current["timeline"])
            previews, finals = render_dirs(app, ir, tmp_path / "renders", repeats=2)
            records = []
            preview_pcms, final_pcms = [], []
            for kind, paths, bucket in (("preview", previews, preview_pcms), ("final", finals, final_pcms)):
                for path in paths:
                    pcm, facts = audit_aac_output(path, 240_000)
                    bucket.append(pcm)
                    records.append(facts)
                    assert rms_window(pcm, 4.40, 4.48) > 0.1
                    assert rms_window(pcm, 4.48, 4.98) > 0.1
                    assert rms_window(pcm, 4.98, 5.00) > 0.05
            for preview, final in zip(preview_pcms, final_pcms):
                assert float(np.max(np.abs(preview - final))) <= 1e-5
            emit("P001-continuous-tail", timeline=current["timeline"], records=records)


def test_r030_p001_noninteger_frame_crossfade_exact_204800_packets(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, _worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R030P001Crossfade", videos=2)
        with client:
            current = _add(client, pid, current, _assets[0], key="add-video-a", start=0)
            current = _add(client, pid, current, _assets[1], key="add-video-b", start=2_000_000)
            a = _upload(client, pid, _wav(tmp_path / "a.wav",
                           "0.30*sin(2*PI*440*t)|0.15*sin(2*PI*1100*t)", seconds=2.0),
                        _project_get(client, pid)["project_revision"], media_type="audio", key="upload-a")
            b = _upload(client, pid, _wav(tmp_path / "b.wav",
                           "0.20*sin(2*PI*880*t)|0.25*sin(2*PI*660*t)", seconds=3.0),
                        _project_get(client, pid)["project_revision"], media_type="audio", key="upload-b")
            current = _add(client, pid, current, a, key="add-music-a", track="audio-music", start=0)
            current = _add(client, pid, current, b, key="add-music-b", track="audio-music", start=2_000_000)
            originals = _clips(current["timeline"], "original")
            current = _command(client, pid, current, [
                {"type": "set_audio", "clip_id": clip["id"], "muted": True} for clip in originals
            ] + [{"type": "subtitle", "text": "非整数帧交叉淡化字幕",
                  "timeline_start": 2_000_000, "timeline_end": 3_000_000}], key="mute-sub")
            music = _clips(current["timeline"], "music")
            overlap = 750_000
            current = _command(client, pid, current, [
                {"type": "move_clip", "clip_id": music[1]["id"],
                 "timeline_start": 2_000_000 - overlap, "link_mode": "current"},
                _set_fade(music[0]["id"], "fade_out", music[0]["duration_us"] - overlap, overlap),
                _set_fade(music[1]["id"], "fade_in", 0, overlap),
            ], key="crossfade")
            ir = Timeline.model_validate(current["timeline"])
            assert ir.duration_us == 4_250_000
            previews, finals = render_dirs(app, ir, tmp_path / "renders", repeats=2)
            records = []
            for paths in (previews, finals):
                for path in paths:
                    pcm, facts = audit_aac_output(path, 204_800)
                    records.append(facts)
                    assert rms_window(pcm, 4.00, 4.20) > 0.05
            emit("P001-noninteger-crossfade", timeline=current["timeline"], records=records,
                 expected_samples=204_800, quantized_frames=128)


def test_r030_p001_cancel_between_mix_and_package_keeps_old_artifact(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, _assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="R030P001Cancel", videos=0)
        with client:
            asset = _upload(client, pid, _video_audio(tmp_path / "red5.mp4", color="red",
                                                       frequency=440, seconds=5, amplitude=0.5),
                            _project_get(client, pid)["project_revision"], key="upload-red5")
            current = _add(client, pid, current, asset, key="add-red5")
            first = _export(client, pid, current, key="old-export")
            assert worker.run_once()
            state = _workspace(client, pid)
            old_job = _job_by_id(state, first["job"]["job_id"])
            assert old_job["status"] == "succeeded", old_job
            old_artifact = state["artifacts"][0]
            old_bytes = client.get(old_artifact["download_url"]).content
            original = _clips(current["timeline"], "original")[0]
            current = _command(client, pid, current, [
                {"type": "set_audio", "clip_id": original["id"], "volume": 0.7},
            ], key="new-revision-for-cancel")
            original_run = timeline_render._run
            triggered = []

            def cancelling_run(program, stage, args, *, cwd=None, cancel_event=None):
                value = original_run(program, stage, args, cwd=cwd, cancel_event=cancel_event)
                if stage == "混合Timeline音频" and cancel_event is not None:
                    triggered.append(stage)
                    cancel_event.set()
                return value

            monkeypatch.setattr(timeline_render, "_run", cancelling_run)
            second = _export(client, pid, current, key="cancelled-new-export")
            assert worker.run_once()
            state = _workspace(client, pid)
            new_job = _job_by_id(state, second["job"]["job_id"])
            assert triggered == ["混合Timeline音频"]
            assert new_job["status"] != "succeeded", new_job
            assert new_job.get("error_code") == "cancelled", new_job
            assert len(state["artifacts"]) == 1 and state["artifacts"][0]["artifact_id"] == old_artifact["artifact_id"]
            response = client.get(old_artifact["download_url"])
            assert response.status_code == 200 and response.content == old_bytes
            work = app.state.settings.work_root / f"{new_job['job_id']}-1" / "timeline-render"
            assert not (work / "output.mp4").exists()
            emit("P001-cancel-between-mix-and-package", old_artifact_id=old_artifact["artifact_id"],
                 old_sha256=hashlib.sha256(old_bytes).hexdigest(),
                 new_job_id=new_job["job_id"], new_job_status=new_job["status"],
                 error_code=new_job.get("error_code"), triggered=triggered,
                 old_bytes_len=len(old_bytes), formal_artifacts=len(state["artifacts"]))


def test_r030_p002_registry_fade_metadata_matches_preview_capability():
    actual = registry()
    assert actual["version"] == REGISTRY_VERSION == "du07.1"
    definitions = {effect["id"]: effect for effect in actual["effects"]}
    for name in ("fade_in", "fade_out"):
        definition = definitions[name]
        assert definition["preview"] == "approximate", definition
        assert definition["renderer"] == "ffmpeg-du06-du07", definition
        assert "tests/p3/test_du06.py" in definition["tests"], definition
        assert "tests/p3/test_du07.py" in definition["tests"], definition
        assert set(definition["parameters"]["properties"]) == {"start_us", "duration_us"}
    assert definitions["transform"]["preview"] == "approximate"
    assert definitions["volume"]["preview"] == "approximate"
