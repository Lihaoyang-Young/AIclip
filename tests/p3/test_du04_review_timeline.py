"""Regression tests for Reviewer R1 findings F02/F03 (timeline boundary C3).

Covers legacy raw_plan caption validation/switch/pending restoration and loop
music source-range trimming with real FFmpeg export/signal checks.  Uses only
local generated media and a loopback ASR stub; no paid provider/private media.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from core.scene import load_skills
from core.schemas import Caption
from server.app import create_app
from server.services import _now_text
from tests.p3.test_du03_workflow import Provider, _approve
from tests.p3.test_du04_boundaries import (
    _artifact,
    _clips,
    _client,
    _command,
    _csrf,
    _decode,
    _export_raw,
    _install_legacy_plan,
    _job,
    _legacy_payload,
    _probe,
    _project,
    _register,
    _timeline,
    _upload,
    _video,
    _worker,
    _workspace,
)

PASSWORD = "Correct-horse-12345"


def _install_cut_ready_legacy(
    app: Any, client: Any, pid: str, payload: dict[str, Any],
    export_settings: dict[str, Any],
) -> None:
    _install_legacy_plan(app, pid, payload, export_settings=export_settings)
    asset_ids = [
        binding["asset_id"] for binding in payload["asset_bindings"]
    ]
    with app.state.database.write(immediate=True) as connection:
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ?", (pid,),
        ).fetchone()
        assert row is not None
        app.state.project_service._commit_index_and_state(
            connection, row, name=row["name"], active_stage=row["active_stage"],
            status=row["status"], now=_now_text(),
            state_changes={
                "workflow_mode": "collaborative",
                "workflow_stage": "cut_review",
                "analysis_settings": {
                    "asset_ids": asset_ids,
                    "skill_snapshot": asdict(load_skills()["campus"].customize(target_s=1)),
                    "render_options": export_settings,
                    "mode": "collaborative",
                    "goal": "restore legacy subtitles",
                    "target_duration_us": 1_000_000,
                },
            },
        )


def _scenario_assets_and_captions() -> tuple[list[dict[str, Any]], list[Any]]:
    valid = {"source_id": "video_01", "start": 0.1, "end": 0.4, "text": "  Valid   cue  "}
    invalid: list[Any] = [
        {"source_id": "video_01", "start": 0.5, "end": 0.6, "text": None},
        {"source_id": "video_01", "start": 0.5, "end": 0.6, "text": ""},
        {"source_id": "video_01", "start": 0.5, "end": 0.6, "text": "   "},
        {"source_id": "video_01", "start": 0.5, "end": 0.6, "text": "x" * 300},
        {"source_id": "video_01", "start": 0.5, "end": 0.6, "text": "bad\x00text"},
        {"source_id": "unknown", "start": 0.1, "end": 0.4, "text": "unknown source"},
        {"source_id": "video_01", "start": 0.8, "end": 1.5, "text": "out of range"},
        {"source_id": "video_01", "start": -0.1, "end": 0.2, "text": "negative start"},
        {"source_id": "video_01", "start": 0.5, "end": 0.6, "text": 123},
        {"source_id": "video_01", "start": True, "end": 0.6, "text": "bool start"},
        "not-a-caption-dict",
        {"source_id": "video_01", "start": 0.5},
    ]
    return [valid, *invalid], invalid


def test_f02_legacy_raw_captions_validate_and_keep_only_valid_rows(tmp_path: Path) -> None:
    source = _video(tmp_path / "legacy-mixed.mp4", duration=1)
    app = create_app(
        web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
    )
    with _client(app) as client:
        _register(client, "ReviewF02Mixed")
        project = _project(client, "ReviewF02Mixed")
        pid = project["project_id"]
        asset = _upload(client, pid, source)
        captions, invalid = _scenario_assets_and_captions()
        payload = _legacy_payload(asset, captions=captions)
        _install_legacy_plan(
            app, pid, payload,
            export_settings={
                "subtitles": True, "keep_original": True, "fade": False,
                "music_asset_id": None,
            },
        )
        response = client.get(f"/api/projects/{pid}/timeline")
        assert response.status_code == 200, response.text
        converted = response.json()
        assert converted["migrated"] is True
        timeline = converted["timeline"]
        metadata = timeline["metadata"]
        assert metadata["subtitles_requested"] is True
        assert metadata["asr_subtitles_imported"] is True
        assert metadata["legacy_subtitles_pending"] is False
        assert metadata["warnings"] == [f"已跳过 {len(invalid)} 条无效字幕。"], metadata["warnings"]
        cues = _clips(timeline, "subtitle")
        assert [cue["text"] for cue in cues] == ["Valid cue"]
        cue = cues[0]
        assert (cue["source_in"], cue["source_out"], cue["timeline_start"], cue["duration_us"]) == (
            100_000, 400_000, 100_000, 300_000,
        )
        assert cue["asset_id"] == asset["asset_id"]
        assert cue["source"]["content_hash"] == asset["content_hash"]
        assert cue["linked_group_id"] == _clips(timeline, "video")[0]["linked_group_id"]
        assert "None" not in json.dumps(timeline, ensure_ascii=False)


def test_f02_invalid_only_raw_captions_stay_pending_and_restore_via_asr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with Provider() as provider:
        provider.asr_sentences = [{
            "begin_time": 0, "end_time": 900,
            "text": "Restored from real pending path", "sentence_end": True,
        }]
        monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-test-key")
        monkeypatch.setenv("AICLIP_API_URL", provider.analysis_url)
        monkeypatch.setenv("AICLIP_ASR_API_URL", provider.asr_url)
        monkeypatch.setenv("AICLIP_PROVIDER_ALLOW_LOOPBACK", "1")
        app = create_app(
            web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
        )
        with _client(app) as client:
            _register(client, "ReviewF02Pending")
            project = _project(client, "ReviewF02Pending")
            pid = project["project_id"]
            asset = _upload(client, pid, _video(tmp_path / "legacy-pending.mp4", duration=1))
            invalid = [
                {"source_id": "video_01", "start": 0.1, "end": 0.8, "text": None},
                {"source_id": "video_01", "start": 0.1, "end": 0.8, "text": ""},
                {"source_id": "video_01", "start": 0.1, "end": 0.8, "text": "x" * 300},
                {"source_id": "video_01", "start": 0.1, "end": 0.8, "text": "bad\x00cue"},
                {"source_id": "missing", "start": 0.1, "end": 0.8, "text": "unknown"},
                {"source_id": "video_01", "start": 0.2, "end": 2.0, "text": "beyond source"},
            ]
            options = {
                "subtitles": True, "keep_original": True, "fade": False,
                "music_asset_id": None,
            }
            _install_cut_ready_legacy(
                app, client, pid, _legacy_payload(asset, captions=invalid), options,
            )
            response = client.get(f"/api/projects/{pid}/timeline")
            assert response.status_code == 200, response.text
            migrated = response.json()
            timeline = migrated["timeline"]
            assert migrated["migrated"] is True
            assert _clips(timeline, "subtitle") == []
            assert timeline["metadata"]["subtitles_requested"] is True
            assert timeline["metadata"]["asr_subtitles_imported"] is False
            assert timeline["metadata"]["legacy_subtitles_pending"] is True
            assert timeline["metadata"]["warnings"] == [f"已跳过 {len(invalid)} 条无效字幕。"]
            assert provider.asr_calls == 0

            denied = _export_raw(client, pid, timeline, "pending-before-restore")
            assert denied.status_code == 409
            assert denied.json()["code"] == "legacy_subtitles_pending"

            _approve(client, pid, "cut")
            assert _worker(app).run_once() is True
            restored = _timeline(client, pid)["timeline"]
            assert restored["metadata"]["legacy_subtitles_pending"] is False
            cues = _clips(restored, "subtitle")
            assert [cue["text"] for cue in cues] == ["Restored from real pending path"]
            assert provider.asr_calls == 1
            assert f"已跳过 {len(invalid)} 条无效字幕。" in restored["metadata"]["warnings"]


def test_f02_disabled_raw_captions_are_not_imported_or_burned(tmp_path: Path) -> None:
    source = _video(tmp_path / "legacy-disabled.mp4", duration=1, color="red")
    app = create_app(
        web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
    )
    with _client(app) as client:
        _register(client, "ReviewF02Disabled")
        project = _project(client, "ReviewF02Disabled")
        pid = project["project_id"]
        asset = _upload(client, pid, source)
        payload = _legacy_payload(asset, captions=[{
            "source_id": "video_01", "start": 0.1, "end": 0.8,
            "text": "Captions were disabled",
        }])
        _install_legacy_plan(
            app, pid, payload,
            export_settings={
                "subtitles": False, "keep_original": True, "fade": False,
                "music_asset_id": None,
            },
        )
        converted = _timeline(client, pid)
        timeline = converted["timeline"]
        assert _clips(timeline, "subtitle") == []
        assert timeline["metadata"]["subtitles_requested"] is False
        assert timeline["metadata"].get("legacy_subtitles_pending") is not True
        export = _export_raw(client, pid, timeline, "export-disabled-captions")
        assert export.status_code == 202, export.text
        job_id = export.json()["job"]["job_id"]
        assert _worker(app).run_once() is True
        workspace = _workspace(client, pid)
        job = _job(workspace, job_id)
        assert job["status"] == "succeeded", job
        assert job["result"]["subtitles_vtt"] is None
        artifact = _artifact(workspace, job_id)
        downloaded = client.get(artifact["download_url"])
        assert downloaded.status_code == 200
        output = tmp_path / "disabled-captions-output.mp4"
        output.write_bytes(downloaded.content)
        _decode(output)
        _probe(output)
        raw = subprocess.run([
            "ffmpeg", "-v", "error", "-ss", "0.4", "-i", str(output),
            "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        ], check=True, capture_output=True, timeout=60).stdout
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(720, 1280, 3)
        white = int(((frame[:, :, 0] > 180) & (frame[:, :, 1] > 180) & (frame[:, :, 2] > 180)).sum())
        assert white == 0, white


def test_f02_new_selection_import_honors_switch_and_keeps_warning(tmp_path: Path) -> None:
    source = _video(tmp_path / "selection-clean.mp4", duration=1)
    app = create_app(
        web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
    )

    def run_import(name: str, *, subtitles: bool) -> dict[str, Any]:
        with _client(app) as client:
            _register(client, name)
            project = _project(client, name)
            pid = project["project_id"]
            asset = _upload(client, pid, source, key=f"up-{name}")
            options = {
                "subtitles": subtitles, "keep_original": True, "fade": False,
                "music_asset_id": None,
            }
            with app.state.database.write(immediate=True) as connection:
                row = connection.execute(
                    "SELECT * FROM projects WHERE project_id = ?", (pid,),
                ).fetchone()
                assert row is not None
                app.state.project_service._commit_index_and_state(
                    connection, row, name=row["name"], active_stage=row["active_stage"],
                    status=row["status"], now=_now_text(),
                    state_changes={"export_settings": options},
                )
            payload = _legacy_payload(asset)
            edit_ref = app.state.plan_service._ref("edit_plan", 1, payload)
            warnings = ["ASR partial warning"]
            captions = (Caption("video_01", 0.1, 0.5, "Clean selection cue"),)
            with app.state.database.write(immediate=True) as connection:
                row = connection.execute(
                    "SELECT * FROM projects WHERE project_id = ?", (pid,),
                ).fetchone()
                assert row is not None
                changes = app.state.timeline_service.import_legacy(
                    connection, row, edit_payload=payload, edit_ref=edit_ref,
                    base_timeline_ref=None, captions=captions, warnings=warnings,
                )
                app.state.project_service._commit_index_and_state(
                    connection, row, name=row["name"], active_stage=row["active_stage"],
                    status=row["status"], now=_now_text(),
                    state_changes={"edit_plan_ref": edit_ref, **changes},
                )
            return _timeline(client, pid)["timeline"]

    disabled = run_import("ReviewF02SelectionOff", subtitles=False)
    assert _clips(disabled, "subtitle") == []
    assert disabled["metadata"]["subtitles_requested"] is False
    assert disabled["metadata"]["warnings"] == ["ASR partial warning"]
    assert disabled["metadata"].get("legacy_subtitles_pending") is not True

    enabled = run_import("ReviewF02SelectionOn", subtitles=True)
    cues = _clips(enabled, "subtitle")
    assert [cue["text"] for cue in cues] == ["Clean selection cue"]
    assert (cues[0]["source_in"], cues[0]["source_out"], cues[0]["timeline_start"]) == (
        100_000, 500_000, 100_000,
    )
    assert enabled["metadata"]["subtitles_requested"] is True
    assert enabled["metadata"]["asr_subtitles_imported"] is True
    assert enabled["metadata"]["warnings"] == ["ASR partial warning"]
    assert enabled["metadata"].get("legacy_subtitles_pending") is not True


def _make_multitone_music(path: Path) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "sine=frequency=400:sample_rate=48000:duration=0.25",
        "-f", "lavfi", "-i", "sine=frequency=800:sample_rate=48000:duration=0.25",
        "-f", "lavfi", "-i", "sine=frequency=1200:sample_rate=48000:duration=0.25",
        "-f", "lavfi", "-i", "sine=frequency=1600:sample_rate=48000:duration=0.25",
        "-filter_complex", "[0:a][1:a][2:a][3:a]concat=n=4:v=0:a=1[music]",
        "-map", "[music]", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def test_f03_loop_music_source_trim_preserves_duration_and_repeats_new_range(tmp_path: Path) -> None:
    video_path = _video(tmp_path / "loop-trim-video.mp4", duration=1, audio=False)
    music_path = _make_multitone_music(tmp_path / "loop-trim-music.wav")
    music_hash = hashlib.sha256(music_path.read_bytes()).hexdigest()
    app = create_app(
        web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
    )
    with _client(app) as client:
        _register(client, "ReviewF03LoopTrim")
        project = _project(client, "ReviewF03LoopTrim")
        pid = project["project_id"]
        video = _upload(client, pid, video_path, key="video-up")
        music = _upload(client, pid, music_path, media_type="audio", key="music-up")
        current = _timeline(client, pid)
        current = _command(client, pid, current, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": video["asset_id"]},
            {"type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"],
             "loop": True},
        ], key="add-video-music-loop")
        clip = _clips(current, "music")[0]
        assert (clip["loop"], clip["source_in"], clip["source_out"], clip["duration_us"]) == (
            True, 0, 1_000_000, 1_000_000,
        )
        extended = _command(client, pid, current, [
            {"type": "trim_clip", "clip_id": clip["id"], "timeline_end_us": 3_000_000},
        ], key="extend-music-3s")
        clip = _clips(extended, "music")[0]
        assert (clip["loop"], clip["source_in"], clip["source_out"], clip["duration_us"]) == (
            True, 0, 1_000_000, 3_000_000,
        )

        reselected = _command(client, pid, extended, [
            {"type": "trim_clip", "clip_id": clip["id"],
             "source_in": 250_000, "source_out": 500_000},
        ], key="trim-loop-source-only")
        clip_after = _clips(reselected, "music")[0]
        assert (clip_after["loop"], clip_after["source_in"], clip_after["source_out"],
                clip_after["duration_us"], clip_after["timeline_start"]) == (
            True, 250_000, 500_000, 3_000_000, 0,
        )
        assert reselected["timeline"]["duration_us"] == 3_000_000

        shortened = _command(client, pid, reselected, [
            {"type": "trim_clip", "clip_id": clip["id"], "timeline_end_us": 2_000_000},
        ], key="explicit-shorten-output")
        shortened_clip = _clips(shortened, "music")[0]
        assert (shortened_clip["source_in"], shortened_clip["source_out"],
                shortened_clip["duration_us"], shortened_clip["loop"]) == (
            250_000, 500_000, 2_000_000, True,
        )
        restored = _command(client, pid, shortened, [
            {"type": "trim_clip", "clip_id": clip["id"], "timeline_end_us": 3_000_000},
        ], key="restore-output-3s")
        assert _clips(restored, "music")[0]["duration_us"] == 3_000_000
        assert _clips(restored, "music")[0]["source_in"] == 250_000
        assert _clips(restored, "music")[0]["source_out"] == 500_000

        export = _export_raw(client, pid, restored, "export-loop-source-trim")
        assert export.status_code == 202, export.text
        job_id = export.json()["job"]["job_id"]
        assert _worker(app).run_once() is True
        workspace = _workspace(client, pid)
        job = _job(workspace, job_id)
        assert job["status"] == "succeeded", job
        artifact = _artifact(workspace, job_id)
        downloaded = client.get(artifact["download_url"])
        assert downloaded.status_code == 200
        output = tmp_path / "loop-source-trim-output.mp4"
        output.write_bytes(downloaded.content)
        _decode(output)
        probe = _probe(output)
        video_stream = next(s for s in probe["streams"] if s["codec_type"] == "video")
        audio_stream = next(s for s in probe["streams"] if s["codec_type"] == "audio")
        assert (video_stream["width"], video_stream["height"], video_stream["r_frame_rate"]) == (
            1280, 720, "30/1",
        )
        assert int(video_stream["nb_read_frames"]) == 90
        assert (audio_stream["codec_name"], audio_stream["sample_rate"], audio_stream["channels"]) == (
            "aac", "48000", 2,
        )
        assert abs(float(probe["format"]["duration"]) - 3.0) <= 1 / 15

        pcm = subprocess.run([
            "ffmpeg", "-v", "error", "-i", str(output), "-ac", "1", "-ar", "48000",
            "-f", "s16le", "-",
        ], check=True, capture_output=True, timeout=60).stdout
        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float64)
        assert samples.size >= 2.8 * 48_000
        for quarter_index in range(12):
            start = int((quarter_index * 0.25 + 0.04) * 48_000)
            end = int((quarter_index * 0.25 + 0.17) * 48_000)
            chunk = samples[start:end]
            spectrum = np.abs(np.fft.rfft(chunk))
            frequencies = np.fft.rfftfreq(chunk.size, 1 / 48_000)
            amplitudes = {
                hz: float(spectrum[int(np.argmin(np.abs(frequencies - hz)))])
                for hz in (400, 800, 1200, 1600)
            }
            assert amplitudes[800] > max(
                amplitudes[400], amplitudes[1200], amplitudes[1600],
            ) * 10, (quarter_index, amplitudes)

        # Non-loop music keeps the old behavior: trimming source range changes duration.
        added_nonloop = _command(client, pid, restored, [
            {"type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"],
             "loop": False, "timeline_start": 3_000_000},
        ], key="add-nonloop-control")
        nonloop_clip = _clips(added_nonloop, "music")[1]
        assert nonloop_clip["loop"] is False and nonloop_clip["duration_us"] == 1_000_000
        nonloop_trimmed = _command(client, pid, added_nonloop, [
            {"type": "trim_clip", "clip_id": nonloop_clip["id"],
             "source_in": 250_000, "source_out": 500_000},
        ], key="trim-nonloop-source")
        nonloop_after = _clips(nonloop_trimmed, "music")[1]
        assert (nonloop_after["source_in"], nonloop_after["source_out"],
                nonloop_after["duration_us"]) == (250_000, 500_000, 250_000)
    assert hashlib.sha256(music_path.read_bytes()).hexdigest() == music_hash
