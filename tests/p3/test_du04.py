"""DU-04 Timeline IR, CAS commands and real FFmpeg acceptance (offline)."""
from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, SESSION_COOKIE, create_app
from server.timeline_models import (
    Rational,
    Timeline,
    TimelineClip,
    default_tracks,
    frame_index,
    quantized_duration_us,
    source_duration_to_timeline_us,
    source_time_at,
)
from server.timeline_render import TimelineRenderer
from server.services import _json_dumps, _now_text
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


def _project(client: TestClient, name: str = "Timeline") -> dict[str, Any]:
    response = client.post(
        "/api/projects", json={"name": name, "start_mode": "assets", "idempotency_key": name},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _video(
    path: Path, *, color: str = "red", duration: float = 2,
    frequency: int = 1000, sample_rate: int = 48_000,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate={sample_rate}:duration={duration}",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def _audio(path: Path, *, duration: float = 1, frequency: int = 320, rate: int = 44_100) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate={rate}:duration={duration}",
        str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def _upload(
    client: TestClient, project_id: str, path: Path, revision: int,
    *, media_type: str = "video",
) -> dict[str, Any]:
    response = client.post(
        f"/api/projects/{project_id}/assets",
        data={
            "expected_revision": str(revision), "idempotency_key": f"upload-{path.name}",
            "media_type": media_type,
        },
        files={"file": (path.name, path.read_bytes(), "audio/wav" if media_type == "audio" else "video/mp4")},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _timeline(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/timeline")
    assert response.status_code == 200, response.text
    return response.json()


def _command(
    client: TestClient, project_id: str, current: dict[str, Any], commands: list[dict[str, Any]],
    *, key: str, expected_status: int = 200,
) -> dict[str, Any]:
    response = client.post(
        f"/api/projects/{project_id}/commands",
        json={
            "timeline_id": current["timeline"]["id"],
            "expected_revision": current["timeline"]["revision"],
            "idempotency_key": key, "commands": commands,
        }, headers=_csrf(client),
    )
    assert response.status_code == expected_status, response.text
    return response.json()


def _add(
    client: TestClient, project_id: str, current: dict[str, Any], asset: dict[str, Any],
    *, track: str = "video-v1", key: str, start: int | None = None,
) -> dict[str, Any]:
    command: dict[str, Any] = {"type": "add_clip", "track_id": track, "asset_id": asset["asset_id"]}
    if start is not None:
        command["timeline_start"] = start
    return _command(client, project_id, current, [command], key=key)


def _clips(timeline: dict[str, Any], role: str) -> list[dict[str, Any]]:
    track = next(track for track in timeline["tracks"] if track["role"] == role)
    return sorted(track["clips"], key=lambda clip: (clip["timeline_start"], clip["id"]))


def _worker(app: Any) -> Worker:
    return Worker(
        app.state.settings, app.state.database, app.state.project_service,
        {**app.state.analysis_service.handlers(), **app.state.timeline_service.handlers()},
    )


def _export(client: TestClient, project_id: str, current: Timeline | dict[str, Any], key: str) -> dict[str, Any]:
    timeline = current.model_dump(mode="json") if isinstance(current, Timeline) else current["timeline"]
    response = client.post(
        f"/api/projects/{project_id}/export-jobs",
        json={"timeline_id": timeline["id"], "expected_revision": timeline["revision"], "idempotency_key": key},
        headers=_csrf(client),
    )
    assert response.status_code == 202, response.text
    return response.json()


def _probe(path: Path) -> dict[str, Any]:
    return json.loads(subprocess.run([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", str(path),
    ], check=True, capture_output=True, timeout=60).stdout)


def _decode(path: Path) -> None:
    subprocess.run([
        "ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-",
    ], check=True, capture_output=True, timeout=60)


def _frame(path: Path, seconds: float) -> np.ndarray:
    raw = subprocess.run([
        "ffmpeg", "-v", "error", "-ss", str(seconds), "-i", str(path),
        "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ], check=True, capture_output=True, timeout=60).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(720, 1280, 3)


def test_ir_roundtrip_strict_time_half_open_rate_and_absolute_frame_quantization() -> None:
    tracks = default_tracks()
    clip = TimelineClip(
        id="clip-one", asset_id="a" * 32, track_id="video-v1",
        source_in=1_000_000, source_out=2_000_001, timeline_start=333_333,
        duration_us=source_duration_to_timeline_us(1_000_000, 2_000_001, Rational(num=2, den=1)),
        playback_rate=Rational(num=2, den=1),
    )
    tracks[0].clips.append(clip)
    timeline = Timeline(id="timeline-one", project_id="p" * 32, revision=1, tracks=tracks)
    assert Timeline.model_validate_json(timeline.model_dump_json()) == timeline
    assert source_time_at(clip, 333_333) == 1_000_000
    assert source_time_at(clip, 333_333 + clip.duration_us) is None
    assert source_time_at(clip, 333_332) is None
    assert frame_index(333_333, Rational(num=30, den=1)) == 10
    assert quantized_duration_us(timeline) == 833_333
    with pytest.raises(ValueError):
        TimelineClip.model_validate({**clip.model_dump(mode="json"), "source_in": True})
    with pytest.raises(ValueError):
        TimelineClip.model_validate({**clip.model_dump(mode="json"), "source_out": clip.source_in})
    with pytest.raises(ValueError):
        TimelineClip.model_validate({**clip.model_dump(mode="json"), "duration_us": clip.duration_us + 1})
    with pytest.raises(ValueError):
        Timeline.model_validate({**timeline.model_dump(mode="json"), "timebase": 1000})


def test_real_vertical_edit_ir_export_media_and_reopen(tmp_path: Path) -> None:
    red = _video(tmp_path / "red.mp4", color="red", duration=2, frequency=1000)
    blue = _video(tmp_path / "blue.mp4", color="blue", duration=1, frequency=700)
    music_path = _audio(tmp_path / "music.wav", duration=1, frequency=320, rate=44_100)
    original_hashes = {path: hashlib.sha256(path.read_bytes()).hexdigest() for path in (red, blue, music_path)}
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    worker = _worker(app)
    with _client(app) as client:
        _register(client, "DU04Vertical")
        project = _project(client)
        first = _upload(client, project["project_id"], red, 1)
        second = _upload(client, project["project_id"], blue, 2)
        music = _upload(client, project["project_id"], music_path, 3, media_type="audio")
        current = _timeline(client, project["project_id"])
        assert current["migrated"] is False and current["timeline"]["duration_us"] == 0

        # Same Asset twice: independent stable Clip IDs and source edits.
        current = _add(client, project["project_id"], current, first, key="add-red-1")
        red_one = _clips(current["timeline"], "video")[0]
        current = _add(client, project["project_id"], current, first, key="add-red-2")
        red_two = _clips(current["timeline"], "video")[1]
        assert red_one["id"] != red_two["id"] and red_one["asset_id"] == red_two["asset_id"]
        current = _add(client, project["project_id"], current, second, key="add-blue")
        current = _add(client, project["project_id"], current, music, track="audio-music", key="add-music")
        current = _command(client, project["project_id"], current, [
            {"type": "trim_clip", "clip_id": red_one["id"], "source_in": 0, "source_out": 500_000},
            {"type": "subtitle", "text": "First subtitle", "timeline_start": 100_000, "timeline_end": 400_000},
        ], key="trim-and-subtitle")
        assert _clips(current["timeline"], "video")[0]["duration_us"] == 500_000
        assert _clips(current["timeline"], "video")[1]["duration_us"] == 2_000_000
        subtitle = _clips(current["timeline"], "subtitle")[0]
        current = _command(client, project["project_id"], current, [
            {"type": "subtitle", "clip_id": subtitle["id"], "text": "Edited subtitle", "timeline_start": 50_000, "timeline_end": 350_000},
            {"type": "move_clip", "clip_id": _clips(current["timeline"], "music")[0]["id"], "timeline_start": 250_000, "link_mode": "current"},
            {"type": "set_audio", "clip_id": _clips(current["timeline"], "original")[0]["id"], "volume": 0.25},
        ], key="subtitle-music-volume")
        assert _clips(current["timeline"], "subtitle")[0]["text"] == "Edited subtitle"
        assert _clips(current["timeline"], "music")[0]["timeline_start"] == 250_000
        assert _clips(current["timeline"], "original")[0]["volume"] == 0.25

        # Reorder is contiguous and moves only linked original audio, not independent music/subtitle.
        independent_music = _clips(current["timeline"], "music")[0]["timeline_start"]
        red_two = _clips(current["timeline"], "video")[1]
        current = _command(client, project["project_id"], current, [
            {"type": "reorder_clip", "clip_id": red_two["id"], "target_index": 0},
        ], key="reorder")
        assert _clips(current["timeline"], "video")[0]["id"] == red_two["id"]
        assert _clips(current["timeline"], "music")[0]["timeline_start"] == independent_music

        # Replace the last blue clip with a 0.5 s red source range, then delete the middle red instance.
        blue = _clips(current["timeline"], "video")[-1]
        middle = _clips(current["timeline"], "video")[1]
        current = _command(client, project["project_id"], current, [
            {"type": "replace_clip", "clip_id": blue["id"], "asset_id": first["asset_id"], "source_in": 500_000, "source_out": 1_000_000},
            {"type": "delete_clip", "clip_id": middle["id"]},
        ], key="replace-delete")
        videos = _clips(current["timeline"], "video")
        assert len(videos) == 2 and all(clip["asset_id"] == first["asset_id"] for clip in videos)
        reopened = _timeline(client, project["project_id"])
        assert reopened["timeline"] == current["timeline"]

        created = _export(client, project["project_id"], current, "export-vertical")
        assert created["job"]["type"] == "timeline_export"
        assert worker.run_once() is True
        workspace_response = client.get(f"/api/projects/{project['project_id']}/workspace")
        assert workspace_response.status_code == 200
        workspace = workspace_response.json()
        job = next(job for job in workspace["jobs"] if job["job_id"] == created["job"]["job_id"])
        assert job["status"] == "succeeded", json.dumps(job, ensure_ascii=False)
        assert job["result"]["timeline_revision"] == current["timeline"]["revision"]
        artifact = next(item for item in workspace["artifacts"] if item["job_id"] == job["job_id"])
        downloaded = client.get(artifact["download_url"])
        assert downloaded.status_code == 200
        assert hashlib.sha256(downloaded.content).hexdigest() == artifact["content_hash"]
        output = tmp_path / "vertical-output.mp4"
        output.write_bytes(downloaded.content)
        probe = _probe(output)
        _decode(output)
        video_stream = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
        audio_stream = next(stream for stream in probe["streams"] if stream["codec_type"] == "audio")
        assert (video_stream["width"], video_stream["height"], video_stream["r_frame_rate"]) == (1280, 720, "30/1")
        # Delete intentionally leaves a 0.5 s black gap; it is not an implicit ripple delete.
        assert int(video_stream["nb_read_frames"]) == 90  # 2.0 s red + 0.5 s gap + 0.5 s red
        assert audio_stream["sample_rate"] == "48000" and audio_stream["channels"] == 2
        assert "Edited subtitle" in job["result"]["subtitles_vtt"]
        # The visible first/second sections are actually red, not a JSON-only render claim.
        assert _frame(output, 0.1)[..., 0].mean() > 100
        assert _frame(output, 0.8)[..., 0].mean() > 100
        assert _frame(output, 2.2).mean() < 5
        # Music starts at 250 ms and is resampled from 44.1 kHz; original 1 kHz is attenuated.
        pcm = subprocess.run([
            "ffmpeg", "-v", "error", "-i", str(output), "-ac", "1", "-ar", "48000", "-f", "s16le", "-",
        ], check=True, capture_output=True, timeout=60).stdout
        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float64)
        assert samples.size >= 48_000
        def amplitude(chunk: np.ndarray, frequency: float) -> float:
            spectrum = np.abs(np.fft.rfft(chunk))
            frequencies = np.fft.rfftfreq(chunk.size, 1 / 48_000)
            return float(spectrum[np.argmin(np.abs(frequencies - frequency))])
        assert amplitude(samples[:12_000], 320) < amplitude(samples[24_000:48_000], 320) * 0.1
    assert all(hashlib.sha256(path.read_bytes()).hexdigest() == digest for path, digest in original_hashes.items())


def test_negative_atomic_cas_idempotency_concurrency_and_user_isolation(tmp_path: Path) -> None:
    source = _video(tmp_path / "source.mp4")
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client, _client(app) as other:
        _register(client, "DU04Atomic")
        project = _project(client)
        asset = _upload(client, project["project_id"], source, 1)
        current = _add(client, project["project_id"], _timeline(client, project["project_id"]), asset, key="add")
        clip = _clips(current["timeline"], "video")[0]
        before = _timeline(client, project["project_id"])
        rejected = _command(client, project["project_id"], current, [
            {"type": "trim_clip", "clip_id": clip["id"], "source_out": 500_000},
            {"type": "delete_clip", "clip_id": "clip-does-not-exist"},
        ], key="partial-failure", expected_status=422)
        assert rejected["code"] == "clip_not_found"
        assert _timeline(client, project["project_id"]) == before

        for command, code in (
            ({"type": "trim_clip", "clip_id": clip["id"], "source_in": 0, "source_out": 3_000_000}, "source_out_of_range"),
            ({"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"], "timeline_start": 0}, "clip_overlap"),
            ({"type": "replace_clip", "clip_id": clip["id"], "asset_id": "0" * 32}, "asset_not_usable"),
        ):
            result = _command(client, project["project_id"], before, [command], key=f"bad-{code}", expected_status=422)
            assert result["code"] == code
            assert _timeline(client, project["project_id"]) == before

        stale = _command(client, project["project_id"], before, [
            {"type": "move_clip", "clip_id": clip["id"], "timeline_start": 2_000_000},
        ], key="stale", expected_status=200)
        conflict = _command(client, project["project_id"], before, [
            {"type": "delete_clip", "clip_id": clip["id"]},
        ], key="stale-second", expected_status=409)
        assert conflict["current_revision"] == stale["new_revision"]

        replay = _command(client, project["project_id"], before, [
            {"type": "move_clip", "clip_id": clip["id"], "timeline_start": 2_000_000},
        ], key="stale")
        assert replay == stale
        changed = _command(client, project["project_id"], before, [
            {"type": "delete_clip", "clip_id": clip["id"]},
        ], key="stale", expected_status=409)
        assert changed["code"] == "idempotency_conflict"

        _register(other, "DU04Other")
        assert other.get(f"/api/projects/{project['project_id']}/timeline").status_code == 404
        denied = other.post(
            f"/api/projects/{project['project_id']}/commands", json={
                "timeline_id": before["timeline"]["id"], "expected_revision": before["timeline"]["revision"],
                "idempotency_key": "foreign", "commands": [{"type": "delete_clip", "clip_id": clip["id"]}],
            }, headers=_csrf(other),
        )
        assert denied.status_code == 404
        with _client(app) as anonymous:
            assert anonymous.get(f"/api/projects/{project['project_id']}/timeline").status_code == 401

    # Separate app: two different fresh keys race with the same expected revision.
    app2 = create_app(web_dist=tmp_path / "no-dist-2", data_dir=tmp_path / "race-data", secure_cookies=False)
    with _client(app2) as owner:
        _register(owner, "DU04Race")
        project2 = _project(owner, "Race")
        asset2 = _upload(owner, project2["project_id"], source, 1)
        current2 = _add(owner, project2["project_id"], _timeline(owner, project2["project_id"]), asset2, key="add-race")
        clip2 = _clips(current2["timeline"], "video")[0]
        session, csrf = owner.cookies.get(SESSION_COOKIE), owner.cookies.get(CSRF_COOKIE)
        assert session and csrf
        with _client(app2) as first, _client(app2) as second:
            for item in (first, second):
                item.cookies.set(SESSION_COOKIE, session)
                item.cookies.set(CSRF_COOKIE, csrf)
            barrier = threading.Barrier(2)
            def move(item: TestClient, start: int, key: str) -> Any:
                barrier.wait(timeout=5)
                return item.post(
                    f"/api/projects/{project2['project_id']}/commands", json={
                        "timeline_id": current2["timeline"]["id"], "expected_revision": current2["timeline"]["revision"],
                        "idempotency_key": key, "commands": [{
                            "type": "move_clip", "clip_id": clip2["id"], "timeline_start": start,
                        }],
                    }, headers=_csrf(item),
                )
            with ThreadPoolExecutor(max_workers=2) as executor:
                responses = list(executor.map(lambda args: move(*args), [(first, 3_000_000, "race-a"), (second, 4_000_000, "race-b")]))
            assert sorted(response.status_code for response in responses) == [200, 409]
            latest = _timeline(owner, project2["project_id"])["timeline"]
            assert latest["revision"] == current2["timeline"]["revision"] + 1
            assert _clips(latest, "video")[0]["timeline_start"] in {3_000_000, 4_000_000}


def test_legacy_plan_one_time_conversion_and_linked_subtitle_remap(tmp_path: Path) -> None:
    source = _video(tmp_path / "legacy.mp4", duration=2)
    music_path = _audio(tmp_path / "legacy-music.wav", duration=0.25, rate=32_000)
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "DU04Legacy")
        project = _project(client)
        asset = _upload(client, project["project_id"], source, 1)
        music = _upload(client, project["project_id"], music_path, 2, media_type="audio")
        payload = {
            "schema_version": 1, "workflow_id": "campus_vlog_v1", "revision": 7,
            "clips": [{"source_id": "video_01", "start_us": 0, "end_us": 1_000_000, "reason": "legacy"}],
            "repairs": [], "preferences": [],
            "asset_bindings": [{"source_id": "video_01", "asset_id": asset["asset_id"], "content_hash": asset["content_hash"]}],
            "raw_plan": json.dumps({
                "workflow_id": "campus_vlog_v1",
                "clips": [{"source_id": "video_01", "start": 0, "end": 1, "reason": "legacy"}],
                "captions": [{"source_id": "video_01", "start": 0.25, "end": 0.75, "text": "Legacy caption"}],
            }),
        }
        with app.state.database.write() as connection:
            current = connection.execute("SELECT * FROM projects WHERE project_id = ?", (project["project_id"],)).fetchone()
            state = json.loads(current["state_json"])
            ref = app.state.plan_service._ref("edit_plan", 7, payload)
            # Use the application's strict canonical JSON and real timestamps through its service boundary.
            now = _now_text()
            connection.execute(
                "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
                "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, 'edit_plan', 7, 1, ?, ?, ?, ?)",
                (project["project_id"], current["owner_id"], _json_dumps(payload), ref["hash"], now, now),
            )
            app.state.project_service._commit_index_and_state(
                connection, current, name=current["name"], active_stage=current["active_stage"],
                status=current["status"], now=now,
                state_changes={
                    "edit_plan_ref": ref,
                    "export_settings": {"subtitles": True, "keep_original": False, "fade": False, "music_asset_id": music["asset_id"]},
                },
            )
        converted = _timeline(client, project["project_id"])
        assert converted["migrated"] is True
        timeline = converted["timeline"]
        assert timeline["revision"] == 1
        assert timeline["metadata"]["legacy_edit_plan_ref"]["revision"] == 7
        assert _clips(timeline, "original")[0]["muted"] is True
        assert _clips(timeline, "music")[0]["loop"] is True
        assert _clips(timeline, "music")[0]["duration_us"] == 1_000_000
        cue = _clips(timeline, "subtitle")[0]
        assert (cue["source_in"], cue["source_out"], cue["timeline_start"]) == (250_000, 750_000, 250_000)
        video = _clips(timeline, "video")[0]
        original_document_count = 0
        with app.state.database.read() as connection:
            original_document_count = connection.execute(
                "SELECT COUNT(*) FROM project_documents WHERE project_id = ? AND kind = 'timeline'", (project["project_id"],),
            ).fetchone()[0]
        assert _timeline(client, project["project_id"])["timeline"] == timeline
        with app.state.database.read() as connection:
            assert connection.execute(
                "SELECT COUNT(*) FROM project_documents WHERE project_id = ? AND kind = 'timeline'", (project["project_id"],),
            ).fetchone()[0] == original_document_count

        current = _command(client, project["project_id"], converted, [
            {"type": "trim_clip", "clip_id": video["id"], "source_in": 500_000, "source_out": 1_000_000},
        ], key="legacy-trim")
        cue = _clips(current["timeline"], "subtitle")[0]
        assert (cue["source_in"], cue["source_out"], cue["timeline_start"], cue["duration_us"]) == (500_000, 750_000, 0, 250_000)
        current = _command(client, project["project_id"], current, [
            {"type": "move_clip", "clip_id": video["id"], "timeline_start": 2_000_000},
            {"type": "subtitle", "clip_id": cue["id"], "text": "Text only"},
        ], key="legacy-move-text")
        cue = _clips(current["timeline"], "subtitle")[0]
        assert cue["timeline_start"] == 2_000_000 and cue["linked_group_id"] == video["linked_group_id"]
        current = _command(client, project["project_id"], current, [
            {"type": "subtitle", "clip_id": cue["id"], "text": "Detached timing", "timeline_start": 100_000, "timeline_end": 300_000},
            {"type": "move_clip", "clip_id": video["id"], "timeline_start": 3_000_000},
        ], key="legacy-detach")
        cue = _clips(current["timeline"], "subtitle")[0]
        assert cue["timeline_start"] == 100_000 and cue["linked_group_id"] is None
        assert _clips(current["timeline"], "video")[0]["timeline_start"] == 3_000_000


def test_failed_export_preserves_original_and_last_success_then_retry_recovers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _video(tmp_path / "safe.mp4", duration=1)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    worker = _worker(app)
    with _client(app) as client:
        _register(client, "DU04Recovery")
        project = _project(client)
        asset = _upload(client, project["project_id"], source, 1)
        current = _add(client, project["project_id"], _timeline(client, project["project_id"]), asset, key="add")
        first = _export(client, project["project_id"], current, "export-good")
        assert worker.run_once()
        workspace = client.get(f"/api/projects/{project['project_id']}/workspace").json()
        old_artifact = workspace["artifacts"][0]
        old_download = client.get(old_artifact["download_url"])
        assert old_download.status_code == 200

        clip = _clips(current["timeline"], "video")[0]
        edited = _command(client, project["project_id"], current, [
            {"type": "trim_clip", "clip_id": clip["id"], "source_out": 500_000},
        ], key="trim-after-success")
        failed_job = _export(client, project["project_id"], edited, "export-fail")
        original = TimelineRenderer._render
        def fail(*_args: Any, **_kwargs: Any) -> Any:
            raise RuntimeError("injected Timeline render failure")
        monkeypatch.setattr(TimelineRenderer, "_render", fail)
        assert worker.run_once()
        monkeypatch.setattr(TimelineRenderer, "_render", original)
        failed_workspace = client.get(f"/api/projects/{project['project_id']}/workspace").json()
        assert next(job for job in failed_workspace["jobs"] if job["job_id"] == failed_job["job"]["job_id"])["status"] == "failed"
        assert failed_workspace["last_success_artifact_id"] == old_artifact["artifact_id"]
        assert failed_workspace["artifacts"][0]["current"] is False
        assert client.get(old_artifact["download_url"]).content == old_download.content
        # A lost response can be replayed even after the Timeline advanced; it must
        # return the original Job without creating work or overwriting current state.
        replay = client.post(
            f"/api/projects/{project['project_id']}/export-jobs",
            json={"timeline_id": current["timeline"]["id"], "expected_revision": current["timeline"]["revision"], "idempotency_key": "export-good"},
            headers=_csrf(client),
        )
        assert replay.status_code == 200 and replay.json()["job"]["job_id"] == first["job"]["job_id"]
        before_replay = client.get(f"/api/projects/{project['project_id']}/workspace").json()
        assert len(before_replay["jobs"]) == len(failed_workspace["jobs"])

        retry = client.post(
            f"/api/projects/{project['project_id']}/jobs/{failed_job['job']['job_id']}/retry",
            json={"expected_revision": failed_workspace["project"]["project_revision"], "idempotency_key": "retry-timeline"},
            headers=_csrf(client),
        )
        assert retry.status_code == 201, retry.text
        assert worker.run_once()
        recovered = client.get(f"/api/projects/{project['project_id']}/workspace").json()
        latest = next(job for job in recovered["jobs"] if job["job_id"] == retry.json()["job_id"])
        assert latest["status"] == "succeeded", json.dumps(latest)
        assert next(item for item in recovered["artifacts"] if item["job_id"] == latest["job_id"])["current"] is True
        assert client.get(old_artifact["download_url"]).status_code == 200
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash


def test_real_proxy_fallback_is_decodable_cached_and_owner_scoped(tmp_path: Path) -> None:
    source = _video(tmp_path / "proxy.mp4", duration=0.5)
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client, _client(app) as other:
        _register(client, "DU04Proxy")
        project = _project(client)
        asset = _upload(client, project["project_id"], source, 1)
        response = client.get(asset["media_url"] + "?proxy=1")
        assert response.status_code == 200, response.text
        proxy = tmp_path / "proxy-output.mp4"
        proxy.write_bytes(response.content)
        probe = _probe(proxy)
        _decode(proxy)
        video = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
        assert video["codec_name"] == "h264" and video["pix_fmt"] == "yuv420p"
        assert (video["width"], video["height"]) == (640, 360)
        again = client.get(asset["media_url"] + "?proxy=1", headers={"Range": "bytes=0-99"})
        assert again.status_code == 206 and again.content == response.content[:100]
        _register(other, "DU04ProxyOther")
        assert other.get(asset["media_url"] + "?proxy=1").status_code == 404


def test_looped_music_repeats_selected_source_range_in_real_export(tmp_path: Path) -> None:
    """Loop the chosen middle quarter, never the unselected tail of an Asset."""
    video = _video(tmp_path / "loop-range.mp4", duration=1)
    music_path = tmp_path / "three-tones.wav"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "sine=frequency=400:sample_rate=48000:duration=0.25",
        "-f", "lavfi", "-i", "sine=frequency=800:sample_rate=48000:duration=0.25",
        "-f", "lavfi", "-i", "sine=frequency=1200:sample_rate=48000:duration=0.25",
        "-filter_complex", "[0:a][1:a][2:a]concat=n=3:v=0:a=1[music]",
        "-map", "[music]", str(music_path),
    ], check=True, capture_output=True, timeout=60)
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "DU04LoopRange")
        project = _project(client)
        asset = _upload(client, project["project_id"], video, 1)
        music = _upload(client, project["project_id"], music_path, 2, media_type="audio")
        current = _add(client, project["project_id"], _timeline(client, project["project_id"]), asset, key="add")
        current = _command(client, project["project_id"], current, [{
            "type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"],
            "source_in": 250_000, "source_out": 500_000, "loop": True,
        }], key="add-selected-loop")
        current = _command(client, project["project_id"], current, [
            {"type": "trim_clip", "clip_id": _clips(current["timeline"], "music")[0]["id"], "timeline_end_us": 1_000_000},
            {"type": "set_audio", "clip_id": _clips(current["timeline"], "original")[0]["id"], "muted": True},
        ], key="extend-loop")
        job = _export(client, project["project_id"], current, "export-selected-loop")
        assert _worker(app).run_once()
        workspace = client.get(f"/api/projects/{project['project_id']}/workspace").json()
        result = next(item for item in workspace["jobs"] if item["job_id"] == job["job"]["job_id"])
        assert result["status"] == "succeeded", result
        artifact = next(item for item in workspace["artifacts"] if item["job_id"] == result["job_id"])
        output = tmp_path / "selected-loop.mp4"
        output.write_bytes(client.get(artifact["download_url"]).content)
        _decode(output)
        pcm = subprocess.run([
            "ffmpeg", "-v", "error", "-i", str(output), "-ac", "1", "-ar", "48000", "-f", "s16le", "-",
        ], check=True, capture_output=True, timeout=60).stdout
        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float64)
        for quarter in range(4):
            # Exclude AAC/loop boundary transients and inspect each repetition.
            chunk = samples[quarter * 12_000 + 2_400:quarter * 12_000 + 9_600]
            spectrum = np.abs(np.fft.rfft(chunk))
            frequencies = np.fft.rfftfreq(chunk.size, 1 / 48_000)
            amplitudes = {hz: spectrum[np.argmin(np.abs(frequencies - hz))] for hz in (400, 800, 1200)}
            assert amplitudes[800] > max(amplitudes[400], amplitudes[1200]) * 20, (quarter, amplitudes)


def test_trimmed_video_uses_source_time_and_keeps_a_short_final_frame(tmp_path: Path) -> None:
    source = tmp_path / "three-colors.mp4"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=1",
        "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=30:d=1",
        "-f", "lavfi", "-i", "color=c=green:s=320x180:r=30:d=1",
        "-filter_complex", "[0:v][1:v][2:v]concat=n=3:v=1:a=0[video]",
        "-map", "[video]", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
    ], check=True, capture_output=True, timeout=60)
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "DU04SourceTime")
        project = _project(client)
        asset = _upload(client, project["project_id"], source, 1)
        current = _timeline(client, project["project_id"])
        current = _command(client, project["project_id"], current, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
             "source_in": 1_200_000, "source_out": 1_700_000, "timeline_start": 0},
            {"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
             "source_in": 2_200_000, "source_out": 2_500_000, "timeline_start": 500_000},
            {"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
             "source_in": 100_000, "source_out": 101_000, "timeline_start": 800_000},
        ], key="source-ranges")
        job = _export(client, project["project_id"], current, "export-source-ranges")
        assert _worker(app).run_once()
        workspace = client.get(f"/api/projects/{project['project_id']}/workspace").json()
        result = next(item for item in workspace["jobs"] if item["job_id"] == job["job"]["job_id"])
        assert result["status"] == "succeeded", result
        artifact = next(item for item in workspace["artifacts"] if item["job_id"] == result["job_id"])
        output = tmp_path / "source-ranges.mp4"
        output.write_bytes(client.get(artifact["download_url"]).content)
        _decode(output)
        probe = _probe(output)
        assert int(next(stream for stream in probe["streams"] if stream["codec_type"] == "video")["nb_read_frames"]) == 25
        blue, green, red = (_frame(output, at).mean(axis=(0, 1)) for at in (0.2, 0.6, 0.8))
        assert blue[2] > 180 and max(blue[:2]) < 10
        assert green[1] > 90 and max(green[::2]) < 10
        assert red[0] > 180 and max(red[1:]) < 10
        # A video-only source still yields a decodable, silent stereo AAC track.
        pcm = subprocess.run([
            "ffmpeg", "-v", "error", "-i", str(output), "-ac", "1", "-f", "s16le", "-",
        ], check=True, capture_output=True, timeout=60).stdout
        assert np.max(np.abs(np.frombuffer(pcm, dtype=np.int16).astype(np.int32))) <= 2
    assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
