"""Regression tests for DU-04 contract-audit fixes F05-F09.

Kept self-contained (only public helpers/real FastAPI+SQLite+FFmpeg) so it does
not modify or depend on other agents' test fixtures.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, create_app
from server.services import ServiceError, _json_dumps, _now_text
from server.timeline_models import (
    MAX_TIMELINE_US,
    Rational,
    SourceReference,
    Timeline,
    TimelineClip,
    default_tracks,
    frame_index,
    frame_index_to_us,
    quantized_clip_frames,
)
from server.worker import Worker

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


def _client(app: Any) -> TestClient:
    return TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)


def _csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF_COOKIE)
    assert token
    return {"Origin": ORIGIN, "X-CSRF-Token": token}


def _register(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/register", json={"username": username, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 201, response.text


def _project(client: TestClient, name: str = "ContractFixes") -> dict[str, Any]:
    response = client.post(
        "/api/projects", json={"name": name, "start_mode": "assets", "idempotency_key": name},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _make_video(
    path: Path, *, duration: float = 1, color: str = "red", frequency: int = 1000,
    audio: bool = True,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={duration}",
    ]
    if audio:
        args += [
            "-f", "lavfi", "-i",
            f"sine=frequency={frequency}:sample_rate=48000:duration={duration}",
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", str(path),
        ]
    else:
        args += ["-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, check=True, capture_output=True, timeout=60)
    return path


def _make_audio(path: Path, *, duration: float = 1, frequency: int = 440) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate=44100:duration={duration}",
        str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def _upload(
    client: TestClient, project_id: str, path: Path, expected_revision: int,
    *, media_type: str = "video", key: str | None = None,
) -> dict[str, Any]:
    response = client.post(
        f"/api/projects/{project_id}/assets",
        data={
            "expected_revision": str(expected_revision),
            "idempotency_key": key or f"upload-{path.name}",
            "media_type": media_type,
        },
        files={"file": (path.name, path.read_bytes(), "audio/wav" if media_type == "audio" else "video/mp4")},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _workspace(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/workspace")
    assert response.status_code == 200, response.text
    return response.json()


def _timeline(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/timeline")
    assert response.status_code == 200, response.text
    return response.json()


def _command_raw(
    client: TestClient, project_id: str, current: dict[str, Any],
    commands: list[dict[str, Any]], key: str,
) -> Any:
    return client.post(
        f"/api/projects/{project_id}/commands",
        json={
            "timeline_id": current["timeline"]["id"],
            "expected_revision": current["timeline"]["revision"],
            "idempotency_key": key,
            "commands": commands,
        },
        headers=_csrf(client),
    )


def _command(
    client: TestClient, project_id: str, current: dict[str, Any],
    commands: list[dict[str, Any]], key: str, *, expected_status: int = 200,
) -> dict[str, Any]:
    response = _command_raw(client, project_id, current, commands, key)
    assert response.status_code == expected_status, response.text
    return response.json()


def _clips(timeline: dict[str, Any], role: str) -> list[dict[str, Any]]:
    track = next(track for track in timeline["tracks"] if track["role"] == role)
    return sorted(track["clips"], key=lambda clip: (clip["timeline_start"], clip["id"]))


def _cue(timeline: dict[str, Any], text: str) -> dict[str, Any]:
    return next(clip for clip in _clips(timeline, "subtitle") if clip["text"] == text)


def _worker(app: Any) -> Worker:
    return Worker(
        app.state.settings,
        app.state.database,
        app.state.project_service,
        {**app.state.analysis_service.handlers(), **app.state.timeline_service.handlers()},
    )


def _probe(path: Path) -> dict[str, Any]:
    return json.loads(subprocess.run([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
        "-of", "json", str(path),
    ], check=True, capture_output=True, timeout=60).stdout)


def _decode(path: Path) -> None:
    subprocess.run([
        "ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-",
    ], check=True, capture_output=True, timeout=60)


def _legacy_payload(
    asset: dict[str, Any], *, clips: list[dict[str, Any]],
    captions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    captions = captions or []
    raw_plan = json.dumps({
        "workflow_id": "campus_vlog_v1",
        "clips": [
            {
                "source_id": clip["source_id"],
                "start": clip["start_us"] / 1_000_000,
                "end": clip["end_us"] / 1_000_000,
                "reason": clip.get("reason", "legacy"),
            }
            for clip in clips
        ],
        "captions": captions,
    })
    return {
        "schema_version": 1,
        "workflow_id": "campus_vlog_v1",
        "revision": 1,
        "clips": clips,
        "repairs": [],
        "preferences": [],
        "asset_bindings": [{
            "source_id": "video_01",
            "asset_id": asset["asset_id"],
            "content_hash": asset["content_hash"],
        }],
        "raw_plan": raw_plan,
    }


def _install_legacy_plan(
    app: Any, project_id: str, payload: dict[str, Any],
    *, export_settings: dict[str, Any] | None = None,
) -> None:
    ref = app.state.plan_service._ref("edit_plan", 1, payload)
    with app.state.database.write(immediate=True) as connection:
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ?", (project_id,),
        ).fetchone()
        now = _now_text()
        connection.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
            "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, 'edit_plan', 1, 1, ?, ?, ?, ?)",
            (project_id, row["owner_id"], _json_dumps(payload), ref["hash"], now, now),
        )
        app.state.project_service._commit_index_and_state(
            connection, row, name=row["name"], active_stage=row["active_stage"],
            status=row["status"], now=now,
            state_changes={
                "edit_plan_ref": ref,
                "export_settings": export_settings or {
                    "subtitles": False, "keep_original": True, "fade": False,
                    "music_asset_id": None,
                },
                "workflow_mode": "collaborative",
                "workflow_stage": "cut_review",
            },
        )


def _persist_timeline(app: Any, project_id: str, timeline: Timeline) -> None:
    """Persist a valid Timeline revision as the active snapshot (fixture setup)."""
    with app.state.database.write(immediate=True) as connection:
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ?", (project_id,),
        ).fetchone()
        owner_id = row["owner_id"]
        app.state.timeline_service.validate(
            timeline, app.state.timeline_service._assets(connection, owner_id, project_id),
        )
        payload = app.state.timeline_service._timeline_serialized(timeline)
        ref = app.state.timeline_service._ref(timeline.revision, timeline)
        now = _now_text()
        connection.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
            "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, 'timeline', ?, 1, ?, ?, ?, ?)",
            (project_id, owner_id, timeline.revision, payload, ref["hash"], now, now),
        )
        app.state.project_service._commit_index_and_state(
            connection, row, name=row["name"], active_stage=row["active_stage"],
            status=row["status"], now=now,
            state_changes={"active_timeline_id": timeline.id, "active_timeline_ref": ref},
        )


def _doc_count(app: Any, project_id: str, kind: str) -> int:
    with app.state.database.read() as connection:
        return int(connection.execute(
            "SELECT COUNT(*) FROM project_documents WHERE project_id = ? AND kind = ?",
            (project_id, kind),
        ).fetchone()[0])


def _export_and_download(
    client: TestClient, app: Any, project_id: str, timeline: dict[str, Any],
    *, key: str, output: Path,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    response = client.post(
        f"/api/projects/{project_id}/export-jobs",
        json={
            "timeline_id": timeline["id"],
            "expected_revision": timeline["revision"],
            "idempotency_key": key,
        },
        headers=_csrf(client),
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["job"]["job_id"]
    assert _worker(app).run_once() is True
    workspace = _workspace(client, project_id)
    job = next(item for item in workspace["jobs"] if item["job_id"] == job_id)
    assert job["status"] == "succeeded", json.dumps(job, ensure_ascii=False)
    artifact = next(item for item in workspace["artifacts"] if item["job_id"] == job_id)
    download = client.get(artifact["download_url"])
    assert download.status_code == 200, download.text
    output.write_bytes(download.content)
    assert hashlib.sha256(download.content).hexdigest() == artifact["content_hash"]
    return job, artifact, job["result"].get("subtitles_vtt")


def _vtt_timestamp(value_us: int) -> str:
    milliseconds = (value_us + 500) // 1000
    seconds, millis = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


# ---------------------------------------------------------------------------
# F05: legacy renderer frame allocation migration
# ---------------------------------------------------------------------------


def test_f05_short_legacy_clip_migration_records_changes_and_real_exports(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "legacy-short.mp4", duration=1, color="red", frequency=1000)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "ContractFixF05")
        project = _project(client, "ContractFixF05")
        pid = project["project_id"]
        asset = _upload(client, pid, source, 1, key="video-1")
        clips = [
            {"source_id": "video_01", "start_us": 0, "end_us": 10_000, "reason": "short head"},
            {"source_id": "video_01", "start_us": 10_000, "end_us": 500_000, "reason": "tail"},
        ]
        captions = [
            {"source_id": "video_01", "start": 0.001, "end": 0.009, "text": "Tiny cue"},
            {"source_id": "video_01", "start": 0.02, "end": 0.25, "text": "After short"},
        ]
        _install_legacy_plan(
            app, pid, _legacy_payload(asset, clips=clips, captions=captions),
            export_settings={
                "subtitles": True, "keep_original": True, "fade": False,
                "music_asset_id": None,
            },
        )
        converted = _timeline(client, pid)
        assert converted["migrated"] is True
        timeline = converted["timeline"]
        metadata = timeline["metadata"]
        assert metadata["origin"] == "legacy_edit_plan"
        assert metadata["legacy_frame_allocation"]["legacy_total_frames"] == 15
        assert metadata["legacy_frame_allocation"]["migrated_total_frames"] == 15
        assert metadata["legacy_frame_allocation"]["source_total_us"] == 500_000
        changes = metadata["legacy_time_changes"]
        assert changes, metadata
        assert any(change["clip_id"] == _clips(timeline, "video")[1]["id"] for change in changes)

        videos = _clips(timeline, "video")
        originals = _clips(timeline, "original")
        assert len(videos) == 2 and len(originals) == 2
        assert [(clip["source_in"], clip["source_out"]) for clip in videos] == [
            (0, 10_000), (10_000, 500_000),
        ]
        assert [(clip["source_in"], clip["source_out"]) for clip in originals] == [
            (0, 10_000), (10_000, 500_000),
        ]
        assert [(clip["timeline_start"], clip["duration_us"]) for clip in videos] == [
            (0, 10_000), (16_667, 490_000),
        ]
        assert [(clip["timeline_start"], clip["duration_us"]) for clip in originals] == [
            (0, 10_000), (16_667, 490_000),
        ]
        assert len({clip["linked_group_id"] for clip in videos + originals[:2]}) == 2
        for video, audio in zip(videos, originals):
            assert video["linked_group_id"] == audio["linked_group_id"]
            assert video["source"]["content_hash"] == asset["content_hash"]
            assert audio["source"]["content_hash"] == asset["content_hash"]
        assert quantized_clip_frames(
            Timeline.model_validate(timeline).tracks[0].clips[0], Rational(num=30, den=1),
        ) == (0, 1)
        assert quantized_clip_frames(
            Timeline.model_validate(timeline).tracks[0].clips[1], Rational(num=30, den=1),
        ) == (1, 15)

        tiny = _cue(timeline, "Tiny cue")
        after = _cue(timeline, "After short")
        assert (tiny["source_in"], tiny["source_out"]) == (1_000, 9_000)
        assert tiny["timeline_start"] == videos[0]["timeline_start"] + 1_000
        assert tiny["duration_us"] == 8_000
        assert tiny["linked_group_id"] == videos[0]["linked_group_id"]
        assert tiny["asset_id"] == asset["asset_id"]
        assert tiny["source"]["content_hash"] == asset["content_hash"]
        assert (after["source_in"], after["source_out"]) == (20_000, 250_000)
        assert after["timeline_start"] == videos[1]["timeline_start"] + 10_000
        assert after["duration_us"] == 230_000
        assert after["linked_group_id"] == videos[1]["linked_group_id"]
        assert after["asset_id"] == asset["asset_id"]
        assert after["source"]["content_hash"] == asset["content_hash"]

        output = tmp_path / "legacy-short-output.mp4"
        job, _artifact, vtt = _export_and_download(
            client, app, pid, timeline, key="export-legacy-short", output=output,
        )
        _decode(output)
        probe = _probe(output)
        video_stream = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
        audio_stream = next(stream for stream in probe["streams"] if stream["codec_type"] == "audio")
        assert int(video_stream["nb_read_frames"]) == 15
        assert (video_stream["codec_name"], video_stream["pix_fmt"]) == ("h264", "yuv420p")
        assert audio_stream["codec_name"] == "aac" and audio_stream["sample_rate"] == "48000"
        assert vtt is not None
        assert f"{_vtt_timestamp(after['timeline_start'])} --> {_vtt_timestamp(after['timeline_start'] + after['duration_us'])}\nAfter short" in vtt
        assert "Tiny cue" in vtt
        pcm = subprocess.run([
            "ffmpeg", "-v", "error", "-i", str(output), "-ac", "1", "-ar", "48000",
            "-f", "s16le", "-",
        ], check=True, capture_output=True, timeout=60).stdout
        assert max(abs(int.from_bytes(pcm[i:i + 2], "little", signed=True)) for i in range(0, len(pcm) - 1, 2)) > 100

        # Linked trim after migration keeps video/original audio/cue source time aligned.
        current = _command(client, pid, converted, [
            {"type": "trim_clip", "clip_id": videos[1]["id"], "source_in": 100_000, "source_out": 300_000},
        ], key="trim-migrated-linked")
        trimmed_video = _clips(current["timeline"], "video")[1]
        trimmed_audio = _clips(current["timeline"], "original")[1]
        trimmed_cue = _cue(current["timeline"], "After short")
        assert (trimmed_video["source_in"], trimmed_video["source_out"], trimmed_video["duration_us"]) == (
            100_000, 300_000, 200_000,
        )
        assert (trimmed_audio["source_in"], trimmed_audio["source_out"], trimmed_audio["duration_us"]) == (
            100_000, 300_000, 200_000,
        )
        assert trimmed_audio["linked_group_id"] == trimmed_video["linked_group_id"]
        assert (trimmed_cue["source_in"], trimmed_cue["source_out"], trimmed_cue["duration_us"]) == (
            100_000, 250_000, 150_000,
        )
        assert trimmed_cue["timeline_start"] == trimmed_video["timeline_start"] + 0
        assert trimmed_cue["linked_group_id"] == trimmed_video["linked_group_id"]
        assert job["result"]["timeline_revision"] == 1
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash


def test_f05_legacy_frame_allocation_is_deterministic_and_avoids_accumulated_drift(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "legacy-drift.mp4", duration=2, audio=False)
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "ContractFixF05Drift")
        project = _project(client, "ContractFixF05Drift")
        pid = project["project_id"]
        asset = _upload(client, pid, source, 1, key="video-1")
        count = 30
        clips = [
            {"source_id": "video_01", "start_us": 0, "end_us": 1_010_000, "reason": f"clip {i}"}
            for i in range(count)
        ]
        _install_legacy_plan(app, pid, _legacy_payload(asset, clips=clips))
        converted = _timeline(client, pid)
        timeline = converted["timeline"]
        assert converted["migrated"] is True
        allocation = timeline["metadata"]["legacy_frame_allocation"]
        # 30 * 1.01 s = 30.3 s = 909 frames at 30 fps; no per-segment rounding drift.
        expected_legacy_frames = [
            max(index + 1, frame_index((index + 1) * 1_010_000, Rational(num=30, den=1)))
            for index in range(count)
        ]
        boundaries = [0]
        for end in expected_legacy_frames:
            boundaries.append(end)
        assert allocation["legacy_total_frames"] == 909
        assert allocation["migrated_total_frames"] == 909
        parsed = Timeline.model_validate(timeline)
        videos = _clips(timeline, "video")
        assert len(videos) == count
        fps = Rational(num=30, den=1)
        parsed_videos = sorted(
            next(track for track in parsed.tracks if track.role == "video").clips,
            key=lambda clip: clip.timeline_start,
        )
        for index, (video, model_clip) in enumerate(zip(videos, parsed_videos)):
            assert (video["source_in"], video["source_out"]) == (0, 1_010_000)
            assert quantized_clip_frames(model_clip, fps) == (boundaries[index], boundaries[index + 1])
        assert _timeline(client, pid)["timeline"] == timeline


# ---------------------------------------------------------------------------
# F06: loop is only legal for music clips
# ---------------------------------------------------------------------------


def test_f06_only_music_loop_is_allowed_by_commands_and_validate(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "loop-video.mp4", duration=1)
    music_path = _make_audio(tmp_path / "loop-music.wav", duration=1)
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "ContractFixF06")
        project = _project(client, "ContractFixF06")
        pid = project["project_id"]
        video = _upload(client, pid, source, 1, key="video-1")
        rev = _workspace(client, pid)["project"]["project_revision"]
        music = _upload(client, pid, music_path, rev, media_type="audio", key="audio-1")
        current = _timeline(client, pid)
        rejected = _command_raw(client, pid, current, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": video["asset_id"], "loop": True},
        ], "add-video-loop")
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["code"] == "invalid_loop"
        assert _timeline(client, pid) == current

        added = _command(client, pid, current, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": video["asset_id"]},
            {"type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"], "loop": True},
        ], key="add-video-and-loop-music")
        music_clip = _clips(added["timeline"], "music")[0]
        assert music_clip["loop"] is True
        extended = _command(client, pid, added, [
            {"type": "trim_clip", "clip_id": music_clip["id"], "timeline_end_us": 2_000_000,
             "link_mode": "current"},
        ], key="extend-loop-music")
        after = _clips(extended["timeline"], "music")[0]
        assert after["loop"] is True and after["duration_us"] == 2_000_000
        assert (after["source_in"], after["source_out"]) == (
            music_clip["source_in"], music_clip["source_out"],
        )

        # Service-level validate must also reject persisted non-music loop clips.
        bad = Timeline.model_validate(extended["timeline"])
        video_track = next(track for track in bad.tracks if track.role == "video")
        video_track.clips[0].loop = True
        with app.state.database.read() as connection:
            row = connection.execute(
                "SELECT owner_id FROM projects WHERE project_id = ?", (pid,),
            ).fetchone()
            assets = app.state.timeline_service._assets(connection, row["owner_id"], pid)
        with pytest.raises(ServiceError) as excinfo:
            app.state.timeline_service.validate(bad, assets)
        assert excinfo.value.status_code == 422
        assert excinfo.value.code == "invalid_loop"

        non_loop_music = _command(client, pid, extended, [
            {"type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"],
             "loop": False, "timeline_start": 3_000_000},
        ], key="add-nonloop-music")
        second = _clips(non_loop_music["timeline"], "music")[1]
        bad_trim = _command_raw(client, pid, non_loop_music, [
            {"type": "trim_clip", "clip_id": second["id"], "timeline_end_us": 4_000_000},
        ], "trim-nonloop")
        assert bad_trim.status_code == 422
        assert bad_trim.json()["code"] == "invalid_time_range"


# ---------------------------------------------------------------------------
# F07: reorder must lock-check every actually moved clip and roll back batches
# ---------------------------------------------------------------------------


def test_f07_reorder_lock_checks_all_moved_linked_clips_and_rolls_back_batch(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "reorder-lock.mp4", duration=1)
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "ContractFixF07")
        project = _project(client, "ContractFixF07")
        pid = project["project_id"]
        asset = _upload(client, pid, source, 1, key="video-1")
        current = _timeline(client, pid)
        added = _command(client, pid, current, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
             "timeline_start": 0},
            {"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
             "timeline_start": 1_000_000},
        ], key="add-two")
        videos = _clips(added["timeline"], "video")
        originals = _clips(added["timeline"], "original")
        first_group = videos[0]["linked_group_id"]
        first_audio = next(clip for clip in originals if clip["linked_group_id"] == first_group)
        second_audio = next(clip for clip in originals if clip["linked_group_id"] != first_group)

        # Lock only the linked original audio of the first group; the moved video
        # itself is unlocked.  Reordering must still reject because linked audio moves.
        locked_audio_timeline = Timeline.model_validate(added["timeline"])
        locked_audio_timeline.revision += 1
        for track in locked_audio_timeline.tracks:
            for clip in track.clips:
                if clip.id == first_audio["id"]:
                    clip.locked = True
        _persist_timeline(app, pid, locked_audio_timeline)
        snapshot = _timeline(client, pid)
        assert next(clip for clip in _clips(snapshot["timeline"], "original")
                    if clip["id"] == first_audio["id"])["locked"] is True
        before_workspace = _workspace(client, pid)
        before_timeline_docs = _doc_count(app, pid, "timeline")
        before_command_docs = _doc_count(app, pid, "timeline_command")
        rejected = _command_raw(client, pid, snapshot, [
            {"type": "set_audio", "clip_id": second_audio["id"], "volume": 0.5},
            {"type": "reorder_clip", "clip_id": videos[1]["id"], "target_index": 0},
        ], "reorder-linked-audio-locked")
        assert rejected.status_code == 409, rejected.text
        assert rejected.json()["code"] == "clip_locked"
        after_workspace = _workspace(client, pid)
        assert after_workspace["timeline"] == snapshot["timeline"]
        assert after_workspace["project"]["project_revision"] == before_workspace["project"]["project_revision"]
        assert _doc_count(app, pid, "timeline") == before_timeline_docs
        assert _doc_count(app, pid, "timeline_command") == before_command_docs
        # The earlier set_audio command in the failed batch must not leak.
        assert next(clip for clip in _clips(snapshot["timeline"], "original")
                    if clip["id"] == second_audio["id"])["volume"] == 1.0

        # Lock the first video itself (audio unlocked) and repeat around the lock.
        locked_video_timeline = Timeline.model_validate(snapshot["timeline"])
        locked_video_timeline.revision += 1
        for track in locked_video_timeline.tracks:
            for clip in track.clips:
                if clip.id == videos[0]["id"]:
                    clip.locked = True
        _persist_timeline(app, pid, locked_video_timeline)
        snapshot = _timeline(client, pid)
        before_workspace = _workspace(client, pid)
        rejected = _command_raw(client, pid, snapshot, [
            {"type": "reorder_clip", "clip_id": videos[1]["id"], "target_index": 0},
        ], "reorder-locked-video")
        assert rejected.status_code == 409, rejected.text
        assert rejected.json()["code"] == "clip_locked"
        after_workspace = _workspace(client, pid)
        assert after_workspace["timeline"] == snapshot["timeline"]
        assert after_workspace["project"]["project_revision"] == before_workspace["project"]["project_revision"]


# ---------------------------------------------------------------------------
# F08: replace current detaches target without rewriting old-source tracks
# ---------------------------------------------------------------------------


def test_f08_replace_current_detaches_old_source_link_without_touching_old_clips(tmp_path: Path) -> None:
    source_a = _make_video(tmp_path / "asset-a.mp4", duration=2, color="red", frequency=1000)
    source_b = _make_video(tmp_path / "asset-b.mp4", duration=2, color="blue", frequency=700)
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "ContractFixF08")
        project = _project(client, "ContractFixF08")
        pid = project["project_id"]
        asset_a = _upload(client, pid, source_a, 1, key="video-a")
        rev = _workspace(client, pid)["project"]["project_revision"]
        asset_b = _upload(client, pid, source_b, rev, key="video-b")
        payload = _legacy_payload(
            asset_a,
            clips=[{"source_id": "video_01", "start_us": 0, "end_us": 2_000_000, "reason": "legacy"}],
            captions=[{"source_id": "video_01", "start": 0.25, "end": 0.75, "text": "Old cue"}],
        )
        _install_legacy_plan(app, pid, payload, export_settings={
            "subtitles": True, "keep_original": True, "fade": False, "music_asset_id": None,
        })
        converted = _timeline(client, pid)
        timeline = converted["timeline"]
        video = _clips(timeline, "video")[0]
        old_audio = _clips(timeline, "original")[0]
        old_cue = _cue(timeline, "Old cue")
        old_group = video["linked_group_id"]
        assert old_audio["linked_group_id"] == old_group
        assert old_cue["linked_group_id"] == old_group
        old_audio_snapshot = old_audio
        old_cue_snapshot = old_cue

        replaced = _command(client, pid, converted, [
            {"type": "replace_clip", "clip_id": video["id"], "asset_id": asset_b["asset_id"],
             "link_mode": "current"},
        ], key="replace-current-b")
        new_timeline = replaced["timeline"]
        new_video = _clips(new_timeline, "video")[0]
        assert new_video["id"] == video["id"]
        assert new_video["asset_id"] == asset_b["asset_id"]
        assert new_video["linked_group_id"] is None
        # Old-source tracks remain byte-for-byte field-preserved, not re-written.
        assert _clips(new_timeline, "original") == [old_audio_snapshot]
        assert _cue(new_timeline, "Old cue") == old_cue_snapshot
        assert old_audio_snapshot["linked_group_id"] == old_group
        assert old_cue_snapshot["linked_group_id"] == old_group

        # A subsequent linked trim on the new video must not touch old Asset A audio/cue.
        trimmed = _command(client, pid, replaced, [
            {"type": "trim_clip", "clip_id": new_video["id"], "source_in": 1_000_000,
             "source_out": 2_000_000, "link_mode": "linked"},
        ], key="linked-trim-after-current-replace")
        trimmed_timeline = trimmed["timeline"]
        trimmed_video = _clips(trimmed_timeline, "video")[0]
        assert (trimmed_video["asset_id"], trimmed_video["source_in"], trimmed_video["source_out"],
                trimmed_video["duration_us"]) == (asset_b["asset_id"], 1_000_000, 2_000_000, 1_000_000)
        assert _clips(trimmed_timeline, "original") == [old_audio_snapshot]
        assert _cue(trimmed_timeline, "Old cue") == old_cue_snapshot


# ---------------------------------------------------------------------------
# F09: predictable time/clip resource limits are explicit 413 timeline_limit
# ---------------------------------------------------------------------------


def test_f09_time_and_clip_count_limits_return_413_and_keep_strict_schema(tmp_path: Path) -> None:
    source = _make_video(tmp_path / "limits.mp4", duration=1)
    silent = _make_video(tmp_path / "limits-silent.mp4", duration=1, audio=False)
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "ContractFixF09")
        project = _project(client, "ContractFixF09")
        pid = project["project_id"]
        asset = _upload(client, pid, source, 1, key="video-1")
        current = _timeline(client, pid)
        added = _command(client, pid, current, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
             "timeline_start": 0},
        ], key="add-clip")
        clip = _clips(added["timeline"], "video")[0]
        snapshot = _timeline(client, pid)
        workspace_before = _workspace(client, pid)

        # Cross-field time overflow: start itself passes strict Micros schema,
        # but start + duration exceeds the 2h resource budget -> 413.
        for key, commands in (
            ("move-past-2h", [{"type": "move_clip", "clip_id": clip["id"],
                               "timeline_start": MAX_TIMELINE_US, "link_mode": "current"}]),
            ("add-past-2h", [{"type": "add_clip", "track_id": "video-v1",
                              "asset_id": asset["asset_id"],
                              "timeline_start": MAX_TIMELINE_US - 500_000}]),
        ):
            response = _command_raw(client, pid, added, commands, key)
            assert response.status_code == 413, (key, response.status_code, response.text)
            body = response.json()
            assert body["code"] == "timeline_limit", (key, body)
        assert _timeline(client, pid) == snapshot
        assert _workspace(client, pid)["project"]["project_revision"] == workspace_before["project"]["project_revision"]

        # Strict request/field schema remains strict: out-of-range direct field
        # values and boolean-as-number are still 422 validation_failed, not 413.
        strict_too_large = _command_raw(client, pid, added, [
            {"type": "move_clip", "clip_id": clip["id"],
             "timeline_start": MAX_TIMELINE_US + 1, "link_mode": "current"},
        ], "strict-too-large")
        assert strict_too_large.status_code == 422
        assert strict_too_large.json()["code"] == "validation_failed"
        strict_bool = _command_raw(client, pid, added, [
            {"type": "trim_clip", "clip_id": clip["id"], "source_in": True},
        ], "strict-bool")
        assert strict_bool.status_code == 422
        assert strict_bool.json()["code"] == "validation_failed"
        too_many_commands = _command_raw(client, pid, added, [
            {"type": "set_audio", "clip_id": _clips(added["timeline"], "original")[0]["id"],
             "volume": 0.5},
        ] * 51, "too-many-commands")
        assert too_many_commands.status_code == 422
        assert too_many_commands.json()["code"] == "validation_failed"
        assert _timeline(client, pid) == snapshot

        # Per-track clip count cap (MAX_CLIPS=1000) is a resource limit too:
        # seed a valid 1000-clip video track then ask for one more clip.
        silent_project = _project(client, "ContractFixF09Count")
        silent_pid = silent_project["project_id"]
        silent_asset = _upload(client, silent_pid, silent, 1, key="silent-video")
        tracks = default_tracks()
        video_track = tracks[0]
        for index in range(1000):
            video_track.clips.append(TimelineClip(
                id=f"clip-count-{index:04d}",
                asset_id=silent_asset["asset_id"],
                track_id="video-v1",
                source_in=0,
                source_out=1_000,
                timeline_start=frame_index_to_us(index, Rational(num=30, den=1)),
                duration_us=1_000,
                source=SourceReference(
                    asset_id=silent_asset["asset_id"],
                    content_hash=silent_asset["content_hash"],
                    media_type="video",
                ),
            ))
        seeded = Timeline(
            id="timeline-count-limit",
            project_id=silent_pid,
            revision=1,
            tracks=tracks,
            metadata={"origin": "user"},
        )
        _persist_timeline(app, silent_pid, seeded)
        seeded_view = _timeline(client, silent_pid)
        assert len(_clips(seeded_view["timeline"], "video")) == 1000
        workspace_before_count = _workspace(client, silent_pid)
        overflow = _command_raw(client, silent_pid, seeded_view, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": silent_asset["asset_id"]},
        ], "add-1001st-clip")
        assert overflow.status_code == 413, overflow.text
        assert overflow.json()["code"] == "timeline_limit"
        assert _timeline(client, silent_pid)["timeline"] == seeded_view["timeline"]
        assert _workspace(client, silent_pid)["project"]["project_revision"] == (
            workspace_before_count["project"]["project_revision"]
        )
