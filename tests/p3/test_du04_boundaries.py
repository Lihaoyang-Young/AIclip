"""DU-04 backend boundary, permission, atomicity, media-integrity and state tests.

These are offline integration tests against the real FastAPI app, real SQLite
storage and real FFmpeg/FFprobe media.  They complement ``test_du04.py`` with
negative, cross-user, rollback, stale-publication and link-mode gaps.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from core.filesystem import io_path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, SESSION_COOKIE, create_app
from server.services import ServiceError, _json_dumps, _now_text
from server.timeline_render import TimelineRenderer
from server.worker import Worker

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


# ---------------------------------------------------------------------------
# Local real-media fixtures (FFmpeg generated; no provider, no private media)
# ---------------------------------------------------------------------------


def _video(
    path: Path, *, color: str = "red", duration: float = 2,
    frequency: int = 1000, sample_rate: int = 48_000, audio: bool = True,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={duration}",
    ]
    if audio:
        args += [
            "-f", "lavfi", "-i",
            f"sine=frequency={frequency}:sample_rate={sample_rate}:duration={duration}",
            "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
            "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
        ]
    else:
        args += [
            "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path),
        ]
    subprocess.run(args, check=True, capture_output=True, timeout=60)
    return path


def _audio(path: Path, *, duration: float = 1, frequency: int = 320, rate: int = 44_100) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate={rate}:duration={duration}",
        str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


@pytest.fixture(scope="session")
def media(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    base = tmp_path_factory.mktemp("du04-boundaries-media")
    return {
        "red": _video(base / "red.mp4", color="red", duration=2, frequency=1000),
        "blue": _video(base / "blue.mp4", color="blue", duration=1, frequency=700),
        "silent": _video(base / "silent.mp4", color="green", duration=1, audio=False),
        "music": _audio(base / "music.wav", duration=1, frequency=320, rate=44_100),
    }


# ---------------------------------------------------------------------------
# API and DB helpers
# ---------------------------------------------------------------------------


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


def _project_rev(client: TestClient, project_id: str) -> int:
    response = client.get(f"/api/projects/{project_id}")
    assert response.status_code == 200, response.text
    return int(response.json()["project_revision"])


def _upload(
    client: TestClient, project_id: str, path: Path, *, media_type: str = "video",
    revision: int | None = None, key: str | None = None,
) -> dict[str, Any]:
    expected = _project_rev(client, project_id) if revision is None else revision
    response = client.post(
        f"/api/projects/{project_id}/assets",
        data={
            "expected_revision": str(expected),
            "idempotency_key": key or f"upload-{path.name}",
            "media_type": media_type,
        },
        files={"file": (path.name, path.read_bytes(), "audio/wav" if media_type == "audio" else "video/mp4")},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _tl_obj(value: Any) -> dict[str, Any]:
    if isinstance(value, dict) and "tracks" in value:
        return value
    return value["timeline"]


def _timeline(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/timeline")
    assert response.status_code == 200, response.text
    return response.json()


def _command_raw(
    client: TestClient, project_id: str, current: Any, commands: list[dict[str, Any]],
    key: str, headers: dict[str, str] | None = None,
) -> Any:
    timeline = _tl_obj(current)
    return client.post(
        f"/api/projects/{project_id}/commands",
        json={
            "timeline_id": timeline["id"],
            "expected_revision": timeline["revision"],
            "idempotency_key": key,
            "commands": commands,
        },
        headers=_csrf(client) if headers is None else headers,
    )


def _command(
    client: TestClient, project_id: str, current: Any, commands: list[dict[str, Any]],
    *, key: str, expected_status: int = 200,
) -> dict[str, Any]:
    response = _command_raw(client, project_id, current, commands, key)
    assert response.status_code == expected_status, response.text
    return response.json()


def _add(
    client: TestClient, project_id: str, current: Any, asset: dict[str, Any],
    *, track: str = "video-v1", key: str, start: int | None = None,
    source_in: int | None = None, source_out: int | None = None,
    loop: bool | None = None,
) -> dict[str, Any]:
    command: dict[str, Any] = {
        "type": "add_clip", "track_id": track, "asset_id": asset["asset_id"],
    }
    if start is not None:
        command["timeline_start"] = start
    if source_in is not None:
        command["source_in"] = source_in
    if source_out is not None:
        command["source_out"] = source_out
    if loop is not None:
        command["loop"] = loop
    return _command(client, project_id, current, [command], key=key)


def _track(value: Any, role: str) -> dict[str, Any]:
    return next(track for track in _tl_obj(value)["tracks"] if track["role"] == role)


def _clips(value: Any, role: str) -> list[dict[str, Any]]:
    clips = _track(value, role)["clips"]
    return sorted(clips, key=lambda clip: (clip["timeline_start"], clip["id"]))


def _cue(value: Any, text: str) -> dict[str, Any] | None:
    return next((clip for clip in _clips(value, "subtitle") if clip["text"] == text), None)


def _worker(app: Any) -> Worker:
    return Worker(
        app.state.settings, app.state.database, app.state.project_service,
        {**app.state.analysis_service.handlers(), **app.state.timeline_service.handlers()},
    )


def _export_raw(
    client: TestClient, project_id: str, current: Any, key: str,
    *, headers: dict[str, str] | None = None, timeline_id: str | None = None,
    expected_revision: int | None = None,
) -> Any:
    timeline = _tl_obj(current)
    return client.post(
        f"/api/projects/{project_id}/export-jobs",
        json={
            "timeline_id": timeline_id or timeline["id"],
            "expected_revision": (
                timeline["revision"] if expected_revision is None else expected_revision
            ),
            "idempotency_key": key,
        },
        headers=_csrf(client) if headers is None else headers,
    )


def _export(client: TestClient, project_id: str, current: Any, key: str) -> dict[str, Any]:
    response = _export_raw(client, project_id, current, key)
    assert response.status_code == 202, response.text
    return response.json()


def _workspace(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/workspace")
    assert response.status_code == 200, response.text
    return response.json()


def _job(workspace: dict[str, Any], job_id: str) -> dict[str, Any]:
    return next(job for job in workspace["jobs"] if job["job_id"] == job_id)


def _artifact(workspace: dict[str, Any], job_id: str) -> dict[str, Any]:
    return next(item for item in workspace["artifacts"] if item["job_id"] == job_id)


def _doc_counts(app: Any, project_id: str) -> dict[str, int]:
    with app.state.database.read() as connection:
        rows = connection.execute(
            "SELECT kind, COUNT(*) AS count FROM project_documents "
            "WHERE project_id = ? GROUP BY kind", (project_id,),
        ).fetchall()
    return {row["kind"]: int(row["count"]) for row in rows}


def _stored_media_path(app: Any, asset_id: str) -> Path:
    with app.state.database.read() as connection:
        row = connection.execute(
            "SELECT storage_key FROM assets WHERE asset_id = ?", (asset_id,),
        ).fetchone()
    assert row is not None
    return io_path(app.state.asset_service.store.resolve(row["storage_key"]))


def _set_asset_hash(app: Any, asset_id: str, content_hash: str) -> None:
    with app.state.database.write(immediate=True) as connection:
        connection.execute(
            "UPDATE assets SET content_hash = ? WHERE asset_id = ?",
            (content_hash, asset_id),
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


# ---------------------------------------------------------------------------
# Legacy plan fixtures
# ---------------------------------------------------------------------------


def _legacy_payload(
    asset: dict[str, Any], *, clips: list[dict[str, Any]] | None = None,
    captions: list[dict[str, Any]] | None = None,
    bindings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    selected = clips or [{
        "source_id": "video_01", "start_us": 0, "end_us": 1_000_000, "reason": "legacy",
    }]
    captions = captions or []
    raw_plan = json.dumps({
        "workflow_id": "campus_vlog_v1",
        "clips": [
            {
                "source_id": clip["source_id"],
                "start": clip["start_us"] / 1_000_000,
                "end": clip["end_us"] / 1_000_000,
                "reason": clip.get("reason", ""),
            }
            for clip in selected
        ],
        "captions": captions,
    })
    return {
        "schema_version": 1,
        "workflow_id": "campus_vlog_v1",
        "revision": 1,
        "clips": selected,
        "repairs": [],
        "preferences": [],
        "asset_bindings": bindings or [{
            "source_id": "video_01",
            "asset_id": asset["asset_id"],
            "content_hash": asset["content_hash"],
        }],
        "raw_plan": raw_plan,
    }


def _install_legacy_plan(
    app: Any, project_id: str, payload: dict[str, Any], *,
    export_settings: dict[str, Any] | None = None, revision: int = 1,
) -> dict[str, Any]:
    ref = app.state.plan_service._ref("edit_plan", revision, payload)
    with app.state.database.write(immediate=True) as connection:
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ?", (project_id,),
        ).fetchone()
        assert row is not None
        now = _now_text()
        connection.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, "
            "schema_version, payload_json, payload_hash, created_at, updated_at) "
            "VALUES (?, ?, 'edit_plan', ?, 1, ?, ?, ?, ?)",
            (
                project_id, row["owner_id"], revision, _json_dumps(payload),
                ref["hash"], now, now,
            ),
        )
        app.state.project_service._commit_index_and_state(
            connection, row, name=row["name"], active_stage=row["active_stage"],
            status=row["status"], now=now,
            state_changes={"edit_plan_ref": ref, "export_settings": export_settings or {}},
        )
    return ref


# ---------------------------------------------------------------------------
# 1. Queued export publication protection
# ---------------------------------------------------------------------------


def test_export_queued_then_edit_never_publishes_stale_revision(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    worker = _worker(app)
    with _client(app) as client:
        _register(client, "DU04StaleExport")
        project = _project(client)
        project_id = project["project_id"]
        timeline = _timeline(client, project_id)
        empty = _export_raw(client, project_id, timeline, "export-empty")
        assert empty.status_code == 422, empty.text
        assert empty.json()["code"] == "empty_timeline"
        assert _workspace(client, project_id)["jobs"] == []

        asset = _upload(client, project_id, media["blue"])
        timeline = _add(client, project_id, timeline, asset, key="add-base")
        clip = _clips(timeline, "video")[0]
        base_job = _export(client, project_id, timeline, "export-base")
        assert base_job["created"] is True
        assert worker.run_once() is True
        workspace = _workspace(client, project_id)
        base = _job(workspace, base_job["job"]["job_id"])
        assert base["status"] == "succeeded", base
        base_artifact = _artifact(workspace, base["job_id"])
        assert base_artifact["current"] is True
        base_download = client.get(base_artifact["download_url"])
        assert base_download.status_code == 200
        base_bytes = base_download.content
        assert base_bytes

        # Trim, then queue an export for revision 3.  A duplicate active export
        # with another idempotency key must deduplicate to the same Job.
        timeline = _command(client, project_id, timeline, [
            {"type": "trim_clip", "clip_id": clip["id"], "source_out": 500_000},
        ], key="trim-after-base")
        stale_job = _export(client, project_id, timeline, "export-stale")
        workspace_before_dup = _workspace(client, project_id)
        duplicate = _export_raw(client, project_id, timeline, "export-duplicate-key")
        assert duplicate.status_code == 200, duplicate.text
        duplicate_body = duplicate.json()
        assert duplicate_body["created"] is False
        assert duplicate_body["job"]["job_id"] == stale_job["job"]["job_id"]
        workspace_after_dup = _workspace(client, project_id)
        assert (
            workspace_after_dup["project"]["project_revision"]
            == workspace_before_dup["project"]["project_revision"]
        )
        assert len(workspace_after_dup["jobs"]) == 2

        # Editing again clears the render pointer.  The already queued export
        # for the previous revision must fail stale without publishing.
        stale_timeline = timeline
        timeline = _command(client, project_id, timeline, [
            {"type": "move_clip", "clip_id": clip["id"], "timeline_start": 1_000_000},
        ], key="move-after-export")
        assert _tl_obj(timeline)["revision"] == 4
        stale_attempt = _export_raw(client, project_id, stale_timeline, "export-old-revision")
        assert stale_attempt.status_code == 409, stale_attempt.text
        assert stale_attempt.json()["code"] == "revision_conflict"
        assert stale_attempt.json()["current_revision"] == 4
        wrong_timeline = _export_raw(
            client, project_id, timeline, "export-wrong-timeline",
            timeline_id="timeline-does-not-exist", expected_revision=4,
        )
        assert wrong_timeline.status_code == 409
        assert wrong_timeline.json()["code"] == "timeline_changed"
        assert len(_workspace(client, project_id)["jobs"]) == 2

        latest_job = _export(client, project_id, timeline, "export-latest")
        assert worker.run_once() is True
        assert worker.run_once() is True
        workspace = _workspace(client, project_id)
        stale = _job(workspace, stale_job["job"]["job_id"])
        assert stale["status"] == "failed" and stale["error_code"] == "stale_job", stale
        latest = _job(workspace, latest_job["job"]["job_id"])
        assert latest["status"] == "succeeded", latest
        assert latest["result"]["timeline_revision"] == 4
        latest_artifact = _artifact(workspace, latest["job_id"])
        assert latest_artifact["current"] is True
        assert workspace["last_success_artifact_id"] == latest_artifact["artifact_id"]
        assert len(workspace["artifacts"]) == 2
        assert all(item["job_id"] != stale["job_id"] for item in workspace["artifacts"])
        refreshed_base = next(
            item for item in workspace["artifacts"]
            if item["artifact_id"] == base_artifact["artifact_id"]
        )
        assert refreshed_base["current"] is False
        preserved = client.get(base_artifact["download_url"])
        assert preserved.status_code == 200 and preserved.content == base_bytes

        latest_download = client.get(latest_artifact["download_url"])
        assert latest_download.status_code == 200
        output = tmp_path / "latest.mp4"
        output.write_bytes(latest_download.content)
        assert hashlib.sha256(output.read_bytes()).hexdigest() == latest_artifact["content_hash"]
        probe = _probe(output)
        _decode(output)
        video_stream = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
        assert (video_stream["width"], video_stream["height"], video_stream["r_frame_rate"]) == (1280, 720, "30/1")
        # 1.5 s output: 1.0 s black gap (30 frames) + 0.5 s clip (15 frames).
        assert int(video_stream["nb_read_frames"]) == 45

        # Retrying a failed stale export after newer edits must still not publish
        # the old frozen revision or overwrite current Timeline state.
        retry = client.post(
            f"/api/projects/{project_id}/jobs/{stale['job_id']}/retry",
            json={
                "expected_revision": workspace["project"]["project_revision"],
                "idempotency_key": "retry-stale-export",
            },
            headers=_csrf(client),
        )
        assert retry.status_code == 201, retry.text
        retry_job_id = retry.json()["job_id"]
        assert worker.run_once() is True
        workspace = _workspace(client, project_id)
        retried = _job(workspace, retry_job_id)
        assert retried["status"] == "failed" and retried["error_code"] == "stale_job", retried
        assert len(workspace["artifacts"]) == 2
        assert _timeline(client, project_id)["timeline"]["revision"] == 4
        assert client.get(base_artifact["download_url"]).status_code == 200


# ---------------------------------------------------------------------------
# 2. Cross-user permissions, media access, CSRF/origin
# ---------------------------------------------------------------------------


def test_two_user_permissions_media_ranges_and_idempotency_scope(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    worker = _worker(app)
    with _client(app) as owner, _client(app) as other, _client(app) as anonymous:
        _register(owner, "DU04Owner")
        _register(other, "DU04Intruder")
        project = _project(owner, "OwnerProject")
        project_id = project["project_id"]
        asset = _upload(owner, project_id, media["blue"])
        timeline = _timeline(owner, project_id)
        owner_add = _add(owner, project_id, timeline, asset, key="shared-idempotency-key")
        timeline = _timeline(owner, project_id)
        export = _export(owner, project_id, timeline, "owner-export")
        assert worker.run_once() is True
        workspace = _workspace(owner, project_id)
        job = _job(workspace, export["job"]["job_id"])
        assert job["status"] == "succeeded", job
        artifact = _artifact(workspace, job["job_id"])

        # Owner media: original, byte Range, attachment disposition and proxy.
        original = owner.get(asset["media_url"])
        assert original.status_code == 200
        full_bytes = original.content
        assert full_bytes == media["blue"].read_bytes()
        ranged = owner.get(asset["media_url"], headers={"Range": "bytes=0-99"})
        assert ranged.status_code == 206 and ranged.content == full_bytes[:100]
        attachment = owner.get(asset["media_url"] + "?download=1")
        assert attachment.status_code == 200
        assert "attachment" in attachment.headers.get("content-disposition", "").lower()
        proxy = owner.get(asset["media_url"] + "?proxy=1")
        assert proxy.status_code == 200, proxy.text
        proxy_file = tmp_path / "owner-proxy.mp4"
        proxy_file.write_bytes(proxy.content)
        _decode(proxy_file)
        proxy_probe = _probe(proxy_file)
        proxy_video = next(stream for stream in proxy_probe["streams"] if stream["codec_type"] == "video")
        assert (proxy_video["width"], proxy_video["height"]) == (640, 360)
        assert owner.head(asset["media_url"]).status_code == 200

        # Cross-user reads and mutations are uniformly denied without revealing state.
        denied_commands = other.post(
            f"/api/projects/{project_id}/commands",
            json={
                "timeline_id": timeline["timeline"]["id"],
                "expected_revision": timeline["timeline"]["revision"],
                "idempotency_key": "intrude-command",
                "commands": [{"type": "delete_clip", "clip_id": _clips(timeline, "video")[0]["id"]}],
            },
            headers=_csrf(other),
        )
        assert denied_commands.status_code == 404
        denied_export = other.post(
            f"/api/projects/{project_id}/export-jobs",
            json={
                "timeline_id": timeline["timeline"]["id"],
                "expected_revision": timeline["timeline"]["revision"],
                "idempotency_key": "intrude-export",
            },
            headers=_csrf(other),
        )
        assert denied_export.status_code == 404
        denied_retry = other.post(
            f"/api/projects/{project_id}/jobs/{job['job_id']}/retry",
            json={
                "expected_revision": workspace["project"]["project_revision"],
                "idempotency_key": "intrude-retry",
            },
            headers=_csrf(other),
        )
        assert denied_retry.status_code == 404
        denied_cancel = other.post(
            f"/api/projects/{project_id}/jobs/{job['job_id']}/cancel",
            headers=_csrf(other),
        )
        assert denied_cancel.status_code == 404
        denied_get_urls = [
            f"/api/projects/{project_id}",
            f"/api/projects/{project_id}/timeline",
            f"/api/projects/{project_id}/workspace",
            f"/api/projects/{project_id}/assets",
            f"/api/projects/{project_id}/jobs",
            f"/api/projects/{project_id}/jobs/{job['job_id']}",
            f"/api/projects/{project_id}/artifacts",
            artifact["download_url"],
            asset["media_url"],
            asset["media_url"] + "?download=1",
            asset["media_url"] + "?proxy=1",
        ]
        for url in denied_get_urls:
            response = other.get(url)
            assert response.status_code == 404, (url, response.status_code, response.text)
        assert other.get(asset["media_url"], headers={"Range": "bytes=0-99"}).status_code == 404
        assert other.head(asset["media_url"]).status_code == 404
        assert other.head(asset["media_url"] + "?proxy=1").status_code == 404
        assert _timeline(owner, project_id)["timeline"] == timeline["timeline"]
        assert len(_workspace(owner, project_id)["jobs"]) == 1
        assert owner.get(artifact["download_url"]).content == client_download(owner, artifact)

        # Same idempotency key in another user's project is independent, while
        # the owner's asset cannot be added/replaced into the other project.
        other_project = _project(other, "OtherProject")
        other_project_id = other_project["project_id"]
        other_asset = _upload(other, other_project_id, media["blue"], key="other-upload")
        other_timeline = _timeline(other, other_project_id)
        cross_add = _command_raw(other, other_project_id, other_timeline, [
            {"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"]},
        ], "cross-add")
        assert cross_add.status_code == 422
        assert cross_add.json()["code"] == "asset_not_usable"
        assert _timeline(other, other_project_id) == other_timeline
        other_added = _add(
            other, other_project_id, other_timeline, other_asset,
            key="shared-idempotency-key",
        )
        assert other_added["new_revision"] == 2
        assert other_added["transaction_id"] != owner_add["transaction_id"]
        other_clip = _clips(other_added, "video")[0]
        cross_replace = _command_raw(other, other_project_id, other_added, [
            {"type": "replace_clip", "clip_id": other_clip["id"], "asset_id": asset["asset_id"]},
        ], "cross-replace")
        assert cross_replace.status_code == 422
        assert cross_replace.json()["code"] == "asset_not_usable"
        assert _clips(_timeline(other, other_project_id), "video")[0]["asset_id"] == other_asset["asset_id"]

        # Anonymous access is unauthenticated on both reads and mutations.
        anonymous_requests = [
            ("get", f"/api/projects/{project_id}/timeline", {}),
            ("get", f"/api/projects/{project_id}/workspace", {}),
            ("get", f"/api/projects/{project_id}/assets", {}),
            ("get", f"/api/projects/{project_id}/jobs", {}),
            ("get", f"/api/projects/{project_id}/jobs/{job['job_id']}", {}),
            ("get", f"/api/projects/{project_id}/artifacts", {}),
            ("get", artifact["download_url"], {}),
            ("get", asset["media_url"], {}),
            ("get", asset["media_url"] + "?proxy=1", {}),
            ("get", asset["media_url"], {"headers": {"Range": "bytes=0-99"}}),
            ("post", f"/api/projects/{project_id}/commands", {"json": {
                "timeline_id": timeline["timeline"]["id"],
                "expected_revision": timeline["timeline"]["revision"],
                "idempotency_key": "anon-command",
                "commands": [{"type": "subtitle", "text": "anon", "timeline_start": 0, "timeline_end": 1000}],
            }}),
            ("post", f"/api/projects/{project_id}/export-jobs", {"json": {
                "timeline_id": timeline["timeline"]["id"],
                "expected_revision": timeline["timeline"]["revision"],
                "idempotency_key": "anon-export",
            }}),
        ]
        for method, url, kwargs in anonymous_requests:
            response = getattr(anonymous, method)(url, **kwargs)
            assert response.status_code == 401, (method, url, response.status_code, response.text)


def client_download(client: TestClient, artifact: dict[str, Any]) -> bytes:
    response = client.get(artifact["download_url"])
    assert response.status_code == 200
    return response.content


def test_csrf_and_origin_guards_reject_timeline_and_export_mutations(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as owner, _client(app) as other:
        _register(owner, "DU04CsrfOwner")
        _register(other, "DU04CsrfOther")
        project = _project(owner)
        project_id = project["project_id"]
        asset = _upload(owner, project_id, media["blue"])
        timeline = _timeline(owner, project_id)
        _add(owner, project_id, timeline, asset, key="csrf-seed")
        snapshot = _timeline(owner, project_id)
        clip = _clips(snapshot, "video")[0]
        command_body = {
            "timeline_id": snapshot["timeline"]["id"],
            "expected_revision": snapshot["timeline"]["revision"],
            "idempotency_key": "csrf-delete",
            "commands": [{"type": "delete_clip", "clip_id": clip["id"]}],
        }
        export_body = {
            "timeline_id": snapshot["timeline"]["id"],
            "expected_revision": snapshot["timeline"]["revision"],
            "idempotency_key": "csrf-export",
        }
        owner_session = owner.cookies.get(SESSION_COOKIE)
        owner_csrf = owner.cookies.get(CSRF_COOKIE)
        other_csrf = other.cookies.get(CSRF_COOKIE)
        assert owner_session and owner_csrf and other_csrf and owner_csrf != other_csrf
        workspace_before = _workspace(owner, project_id)
        docs_before = _doc_counts(app, project_id)

        command_denials = [
            ("missing header", {"Origin": ORIGIN}, "csrf_failed"),
            ("wrong header", {"Origin": ORIGIN, "X-CSRF-Token": "wrong-token"}, "csrf_failed"),
            ("wrong origin", {"Origin": "http://evil.example", "X-CSRF-Token": owner_csrf}, "cross_origin_denied"),
            ("cross site", {"Origin": ORIGIN, "X-CSRF-Token": owner_csrf, "Sec-Fetch-Site": "cross-site"}, "cross_origin_denied"),
        ]
        for label, headers, code in command_denials:
            response = owner.post(
                f"/api/projects/{project_id}/commands", json=command_body, headers=headers,
            )
            assert response.status_code == 403, (label, response.status_code, response.text)
            assert response.json()["code"] == code, (label, response.json())

        with _client(app) as mixed:
            mixed.cookies.set(SESSION_COOKIE, owner_session)
            mixed.cookies.set(CSRF_COOKIE, other_csrf)
            mixed_response = mixed.post(
                f"/api/projects/{project_id}/commands", json=command_body,
                headers={"Origin": ORIGIN, "X-CSRF-Token": other_csrf},
            )
            assert mixed_response.status_code == 403
            assert mixed_response.json()["code"] == "csrf_failed"

        export_denials = [
            ({"Origin": ORIGIN}, "csrf_failed"),
            ({"Origin": "http://evil.example", "X-CSRF-Token": owner_csrf}, "cross_origin_denied"),
            ({"Origin": ORIGIN, "X-CSRF-Token": owner_csrf, "Sec-Fetch-Site": "same-site"}, "cross_origin_denied"),
        ]
        for headers, code in export_denials:
            response = owner.post(
                f"/api/projects/{project_id}/export-jobs", json=export_body, headers=headers,
            )
            assert response.status_code == 403, response.text
            assert response.json()["code"] == code, response.text

        assert _timeline(owner, project_id) == snapshot
        workspace_after = _workspace(owner, project_id)
        assert (
            workspace_after["project"]["project_revision"]
            == workspace_before["project"]["project_revision"]
        )
        assert workspace_after["jobs"] == []
        assert _doc_counts(app, project_id) == docs_before

        # A same-origin request with a matching session CSRF token is still accepted.
        allowed = owner.post(
            f"/api/projects/{project_id}/commands",
            json={
                "timeline_id": snapshot["timeline"]["id"],
                "expected_revision": snapshot["timeline"]["revision"],
                "idempotency_key": "csrf-allowed",
                "commands": [{
                    "type": "subtitle", "text": "Allowed cue",
                    "timeline_start": 0, "timeline_end": 100_000,
                }],
            },
            headers={
                "Origin": ORIGIN, "X-CSRF-Token": owner_csrf,
                "Sec-Fetch-Site": "same-origin",
            },
        )
        assert allowed.status_code == 200, allowed.text
        assert allowed.json()["new_revision"] == snapshot["timeline"]["revision"] + 1
        assert _cue(allowed.json(), "Allowed cue") is not None


# ---------------------------------------------------------------------------
# 3. Batch atomic rollback and idempotency receipts
# ---------------------------------------------------------------------------


def test_batch_failure_rolls_back_candidate_documents_revision_and_key(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "DU04Batch")
        project = _project(client)
        project_id = project["project_id"]
        blue = _upload(client, project_id, media["blue"])
        red = _upload(client, project_id, media["red"])
        music = _upload(client, project_id, media["music"], media_type="audio")
        timeline = _timeline(client, project_id)
        timeline = _add(client, project_id, timeline, blue, key="batch-add-blue")
        timeline = _add(
            client, project_id, timeline, red, key="batch-add-red", start=2_000_000,
        )
        before = _timeline(client, project_id)
        clips = _clips(before, "video")
        blue_clip = next(clip for clip in clips if clip["asset_id"] == blue["asset_id"])
        red_clip = next(clip for clip in clips if clip["asset_id"] == red["asset_id"])
        workspace_before = _workspace(client, project_id)
        docs_before = _doc_counts(app, project_id)

        # First commands are valid; the last makes the candidate video track overlap.
        failed_batch = [
            {"type": "trim_clip", "clip_id": blue_clip["id"], "source_out": 500_000},
            {"type": "subtitle", "text": "Ghost cue", "timeline_start": 0, "timeline_end": 1_000_000},
            {"type": "add_clip", "track_id": "video-v1", "asset_id": red["asset_id"], "timeline_start": 400_000},
        ]
        first = _command_raw(client, project_id, before, failed_batch, "batch-atomic")
        assert first.status_code == 422, first.text
        assert first.json()["code"] == "clip_overlap"
        assert _timeline(client, project_id) == before
        assert _workspace(client, project_id)["project"]["project_revision"] == (
            workspace_before["project"]["project_revision"]
        )
        assert _doc_counts(app, project_id) == docs_before
        assert _workspace(client, project_id)["jobs"] == []

        # Re-sending the failed request does not replay a receipt; it fails identically.
        again = _command_raw(client, project_id, before, failed_batch, "batch-atomic")
        assert again.status_code == 422 and again.json()["code"] == "clip_overlap"
        assert _timeline(client, project_id) == before
        assert _doc_counts(app, project_id) == docs_before

        # Mid-batch business failure after a valid add command also rolls back.
        mid_failure = _command_raw(client, project_id, before, [
            {"type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"]},
            {"type": "set_audio", "clip_id": blue_clip["id"], "volume": 0.5},
        ], "batch-mid-failure")
        assert mid_failure.status_code == 422, mid_failure.text
        assert mid_failure.json()["code"] == "invalid_track_command"
        assert _timeline(client, project_id) == before
        assert _doc_counts(app, project_id) == docs_before

        # The failed batch did not burn the key or leak its earlier candidate edits.
        successful = _command(client, project_id, before, [
            {"type": "move_clip", "clip_id": red_clip["id"], "timeline_start": 4_000_000},
        ], key="batch-atomic")
        assert successful["new_revision"] == before["timeline"]["revision"] + 1
        timeline = successful["timeline"]
        assert _clips(timeline, "video")[0]["duration_us"] == blue_clip["duration_us"]
        assert _clips(timeline, "video")[1]["timeline_start"] == 4_000_000
        assert _clips(timeline, "subtitle") == []
        assert _clips(timeline, "music") == []
        workspace_after = _workspace(client, project_id)
        assert workspace_after["project"]["project_revision"] == (
            workspace_before["project"]["project_revision"] + 1
        )
        docs_after = _doc_counts(app, project_id)
        assert docs_after.get("timeline", 0) == docs_before.get("timeline", 0) + 1
        assert docs_after.get("timeline_command", 0) == docs_before.get("timeline_command", 0) + 1

        replay = _command(client, project_id, before, [
            {"type": "move_clip", "clip_id": red_clip["id"], "timeline_start": 4_000_000},
        ], key="batch-atomic")
        assert replay == successful
        assert _timeline(client, project_id)["timeline"]["revision"] == successful["new_revision"]
        assert _doc_counts(app, project_id) == docs_after


# ---------------------------------------------------------------------------
# 4. Missing/changed Asset boundaries and legacy failure rollback
# ---------------------------------------------------------------------------


def test_asset_missing_corrupt_changed_export_failure_and_legacy_rejection(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    worker = _worker(app)
    fixture_hash = hashlib.sha256(media["blue"].read_bytes()).hexdigest()
    with _client(app) as client:
        _register(client, "DU04AssetGuard")
        project = _project(client, "AssetGuard")
        project_id = project["project_id"]
        asset = _upload(client, project_id, media["blue"])
        timeline = _add(client, project_id, _timeline(client, project_id), asset, key="asset-add")
        timeline = _timeline(client, project_id)
        clip = _clips(timeline, "video")[0]
        base_job = _export(client, project_id, timeline, "asset-base")
        assert worker.run_once() is True
        workspace = _workspace(client, project_id)
        base_artifact = _artifact(workspace, base_job["job"]["job_id"])
        base_bytes = client_download(client, base_artifact)
        assert client.get(base_artifact["download_url"]).status_code == 200

        # A changed Asset content hash invalidates frozen source references.
        original_hash = asset["content_hash"]
        _set_asset_hash(app, asset["asset_id"], "0" * 64)
        snapshot = _timeline(client, project_id)
        docs_before = _doc_counts(app, project_id)
        changed = _command_raw(client, project_id, snapshot, [
            {"type": "move_clip", "clip_id": clip["id"], "timeline_start": 1_000_000},
        ], "changed-asset")
        assert changed.status_code == 422, changed.text
        assert changed.json()["code"] == "asset_changed"
        assert _timeline(client, project_id) == snapshot
        assert _doc_counts(app, project_id) == docs_before
        _set_asset_hash(app, asset["asset_id"], original_hash)

        # Corrupt stored bytes are rejected at media read and at export time.
        stored = _stored_media_path(app, asset["asset_id"])
        assert stored.is_file()
        stored.write_bytes(b"changed-media-bytes")
        corrupt_media = client.get(asset["media_url"])
        assert corrupt_media.status_code == 410
        assert corrupt_media.json()["code"] == "media_corrupt"
        corrupt_proxy = client.get(asset["media_url"] + "?proxy=1")
        assert corrupt_proxy.status_code == 410
        assert corrupt_proxy.json()["code"] == "media_corrupt"

        edited = _command(client, project_id, snapshot, [
            {"type": "trim_clip", "clip_id": clip["id"], "source_out": 500_000},
        ], key="edit-corrupt-media")
        corrupt_job = _export(client, project_id, edited, "export-corrupt-media")
        assert worker.run_once() is True
        workspace = _workspace(client, project_id)
        corrupt = _job(workspace, corrupt_job["job"]["job_id"])
        assert corrupt["status"] == "failed" and corrupt["error_code"] == "media_corrupt", corrupt
        assert workspace["last_success_artifact_id"] == base_artifact["artifact_id"]
        assert [item["artifact_id"] for item in workspace["artifacts"]] == [base_artifact["artifact_id"]]
        preserved = client.get(base_artifact["download_url"])
        assert preserved.status_code == 200 and preserved.content == base_bytes

        # A missing media file is rejected at media read and export time.
        stored.unlink()
        missing_media = client.get(asset["media_url"])
        assert missing_media.status_code == 410
        assert missing_media.json()["code"] == "media_missing"
        missing_proxy = client.get(asset["media_url"] + "?proxy=1")
        assert missing_proxy.status_code == 410
        assert missing_proxy.json()["code"] == "media_missing"
        missing_job = _export(client, project_id, edited, "export-missing-media")
        assert missing_job["job"]["job_id"] != corrupt_job["job"]["job_id"]
        assert worker.run_once() is True
        workspace = _workspace(client, project_id)
        missing = _job(workspace, missing_job["job"]["job_id"])
        assert missing["status"] == "failed" and missing["error_code"] == "media_missing", missing
        assert workspace["last_success_artifact_id"] == base_artifact["artifact_id"]
        assert [item["artifact_id"] for item in workspace["artifacts"]] == [base_artifact["artifact_id"]]
        preserved = client.get(base_artifact["download_url"])
        assert preserved.status_code == 200 and preserved.content == base_bytes
        assert _timeline(client, project_id)["timeline"] == edited["timeline"]

        # Legacy conversion failures (changed binding hash / missing asset / bad
        # music asset) reject the whole request without creating a timeline snapshot.
        changed_project = _project(client, "LegacyChangedAsset")
        changed_id = changed_project["project_id"]
        changed_asset = _upload(client, changed_id, media["blue"])
        _install_legacy_plan(app, changed_id, _legacy_payload(
            changed_asset,
            clips=[{"source_id": "video_01", "start_us": 0, "end_us": 500_000, "reason": "legacy"}],
            bindings=[{
                "source_id": "video_01", "asset_id": changed_asset["asset_id"],
                "content_hash": "0" * 64,
            }],
        ))
        before_ws = _workspace(client, changed_id)
        before_docs = _doc_counts(app, changed_id)
        rejected = client.get(f"/api/projects/{changed_id}/timeline")
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["code"] == "invalid_legacy_plan"
        after_ws = _workspace(client, changed_id)
        assert after_ws["timeline"] is None
        assert after_ws["project"]["project_revision"] == before_ws["project"]["project_revision"]
        assert _doc_counts(app, changed_id) == before_docs

        missing_project = _project(client, "LegacyMissingAsset")
        missing_id = missing_project["project_id"]
        fake_asset = {"asset_id": "a" * 32, "content_hash": "b" * 64}
        _install_legacy_plan(app, missing_id, _legacy_payload(
            fake_asset,
            clips=[{"source_id": "video_01", "start_us": 0, "end_us": 500_000, "reason": "legacy"}],
        ))
        before_ws = _workspace(client, missing_id)
        before_docs = _doc_counts(app, missing_id)
        rejected = client.get(f"/api/projects/{missing_id}/timeline")
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["code"] == "invalid_legacy_plan"
        after_ws = _workspace(client, missing_id)
        assert after_ws["timeline"] is None
        assert after_ws["project"]["project_revision"] == before_ws["project"]["project_revision"]
        assert _doc_counts(app, missing_id) == before_docs

        bad_music_project = _project(client, "LegacyBadMusic")
        bad_music_id = bad_music_project["project_id"]
        good_asset = _upload(client, bad_music_id, media["blue"])
        _install_legacy_plan(
            app, bad_music_id,
            _legacy_payload(
                good_asset,
                clips=[{"source_id": "video_01", "start_us": 0, "end_us": 500_000, "reason": "legacy"}],
            ),
            export_settings={"music_asset_id": "c" * 32, "keep_original": True},
        )
        before_ws = _workspace(client, bad_music_id)
        before_docs = _doc_counts(app, bad_music_id)
        rejected = client.get(f"/api/projects/{bad_music_id}/timeline")
        assert rejected.status_code == 422, rejected.text
        assert rejected.json()["code"] == "invalid_legacy_plan"
        after_ws = _workspace(client, bad_music_id)
        assert after_ws["timeline"] is None
        assert after_ws["project"]["project_revision"] == before_ws["project"]["project_revision"]
        assert _doc_counts(app, bad_music_id) == before_docs
    assert hashlib.sha256(media["blue"].read_bytes()).hexdigest() == fixture_hash


# ---------------------------------------------------------------------------
# 5. Subtitle mapping, link_mode and reorder semantics
# ---------------------------------------------------------------------------


def test_subtitle_source_mapping_linked_move_trim_and_current_isolation(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "DU04SubtitleMap")
        project = _project(client)
        project_id = project["project_id"]
        red = _upload(client, project_id, media["red"])
        music = _upload(client, project_id, media["music"], media_type="audio")
        _install_legacy_plan(
            app, project_id,
            _legacy_payload(
                red,
                clips=[{"source_id": "video_01", "start_us": 0, "end_us": 2_000_000, "reason": "legacy"}],
                captions=[
                    {"source_id": "video_01", "start": 0.25, "end": 0.75, "text": "inside start"},
                    {"source_id": "video_01", "start": 1.25, "end": 1.75, "text": "inside end"},
                    {"source_id": "video_01", "start": 0.1, "end": 1.9, "text": "span"},
                    {"source_id": "video_01", "start": 1.8, "end": 1.95, "text": "outside"},
                ],
            ),
            export_settings={
                "subtitles": True, "keep_original": True, "fade": False,
                "music_asset_id": music["asset_id"],
            },
        )
        converted = _timeline(client, project_id)
        assert converted["migrated"] is True
        timeline = converted["timeline"]
        assert timeline["revision"] == 1
        video = _clips(timeline, "video")[0]
        original = _clips(timeline, "original")[0]
        group = video["linked_group_id"]
        assert group and original["linked_group_id"] == group
        for text, source_range, timeline_start in (
            ("inside start", (250_000, 750_000), 250_000),
            ("inside end", (1_250_000, 1_750_000), 1_250_000),
            ("span", (100_000, 1_900_000), 100_000),
            ("outside", (1_800_000, 1_950_000), 1_800_000),
        ):
            cue = _cue(timeline, text)
            assert cue is not None, text
            assert (cue["source_in"], cue["source_out"]) == source_range, text
            assert cue["timeline_start"] == timeline_start, text
            assert cue["linked_group_id"] == group, text
        assert _clips(timeline, "music")[0]["timeline_start"] == 0

        current = _command(client, project_id, converted, [
            {"type": "subtitle", "text": "independent", "timeline_start": 0, "timeline_end": 200_000},
        ], key="independent-subtitle")
        independent = _cue(current, "independent")
        assert independent is not None and independent["linked_group_id"] is None

        # Linked move shifts video, original audio and source-linked cues, not
        # independent music/subtitles.
        current = _command(client, project_id, current, [
            {"type": "move_clip", "clip_id": video["id"], "timeline_start": 1_000_000},
        ], key="linked-move")
        moved = current["timeline"]
        assert _clips(moved, "video")[0]["timeline_start"] == 1_000_000
        assert _clips(moved, "original")[0]["timeline_start"] == 1_000_000
        for text, start in (
            ("inside start", 1_250_000), ("inside end", 2_250_000),
            ("span", 1_100_000), ("outside", 2_800_000),
        ):
            assert _cue(moved, text)["timeline_start"] == start, text
        assert _cue(moved, "independent")["timeline_start"] == 0
        assert _clips(moved, "music")[0]["timeline_start"] == 0

        current = _command(client, project_id, current, [
            {"type": "move_clip", "clip_id": video["id"], "timeline_start": 0},
        ], key="linked-move-back")
        assert _cue(current, "inside start")["timeline_start"] == 250_000
        assert _cue(current, "outside")["timeline_start"] == 1_800_000

        # Linked trim intersects source-linked cues, shifts starts and drops
        # cues that fall completely outside the new source range.
        current = _command(client, project_id, current, [
            {"type": "trim_clip", "clip_id": video["id"], "source_in": 500_000, "source_out": 1_500_000},
        ], key="linked-trim")
        trimmed = current["timeline"]
        video_after = _clips(trimmed, "video")[0]
        original_after = _clips(trimmed, "original")[0]
        assert (video_after["source_in"], video_after["source_out"], video_after["duration_us"], video_after["timeline_start"]) == (
            500_000, 1_500_000, 1_000_000, 0,
        )
        assert (original_after["source_in"], original_after["source_out"], original_after["duration_us"], original_after["timeline_start"]) == (
            500_000, 1_500_000, 1_000_000, 0,
        )
        for text, expected in (
            ("inside start", (500_000, 750_000, 0, 250_000)),
            ("inside end", (1_250_000, 1_500_000, 750_000, 250_000)),
            ("span", (500_000, 1_500_000, 0, 1_000_000)),
        ):
            cue = _cue(trimmed, text)
            assert cue is not None, text
            assert (
                cue["source_in"], cue["source_out"], cue["timeline_start"], cue["duration_us"],
            ) == expected, (text, cue)
            assert cue["linked_group_id"] == group
        assert _cue(trimmed, "outside") is None
        assert _cue(trimmed, "independent")["timeline_start"] == 0
        assert _cue(trimmed, "independent")["duration_us"] == 200_000
        assert _clips(trimmed, "music")[0]["duration_us"] == 2_000_000
        original_snapshot = _clips(trimmed, "original")
        subtitle_snapshot = _clips(trimmed, "subtitle")
        music_snapshot = _clips(trimmed, "music")

        # link_mode=current trims only the selected video clip: linked original
        # audio and source-linked cues keep their prior time mapping.
        current = _command(client, project_id, current, [
            {
                "type": "trim_clip", "clip_id": video["id"],
                "source_in": 600_000, "source_out": 1_000_000, "link_mode": "current",
            },
        ], key="current-trim")
        isolated = current["timeline"]
        video_isolated = _clips(isolated, "video")[0]
        assert (
            video_isolated["source_in"], video_isolated["source_out"], video_isolated["duration_us"],
        ) == (600_000, 1_000_000, 400_000)
        assert video_isolated["linked_group_id"] == group
        assert _clips(isolated, "original") == original_snapshot
        assert _clips(isolated, "subtitle") == subtitle_snapshot
        assert _clips(isolated, "music") == music_snapshot


def test_reorder_compacts_linked_groups_but_keeps_music_and_detached_subtitle(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "DU04ReorderLinked")
        project = _project(client)
        project_id = project["project_id"]
        red = _upload(client, project_id, media["red"])
        music = _upload(client, project_id, media["music"], media_type="audio")
        _install_legacy_plan(
            app, project_id,
            _legacy_payload(
                red,
                clips=[
                    {"source_id": "video_01", "start_us": 0, "end_us": 1_000_000, "reason": "one"},
                    {"source_id": "video_01", "start_us": 1_000_000, "end_us": 2_000_000, "reason": "two"},
                ],
                captions=[
                    {"source_id": "video_01", "start": 0.25, "end": 0.75, "text": "Cue one"},
                    {"source_id": "video_01", "start": 1.25, "end": 1.75, "text": "Cue two"},
                ],
            ),
            export_settings={
                "subtitles": True, "keep_original": True, "fade": False,
                "music_asset_id": music["asset_id"],
            },
        )
        converted = _timeline(client, project_id)
        assert converted["migrated"] is True
        timeline = converted["timeline"]
        videos = _clips(timeline, "video")
        assert len(videos) == 2
        v1, v2 = videos
        assert (v1["timeline_start"], v2["timeline_start"]) == (0, 1_000_000)
        assert v1["asset_id"] == v2["asset_id"] == red["asset_id"]
        assert v1["id"] != v2["id"] and v1["linked_group_id"] != v2["linked_group_id"]
        g1, g2 = v1["linked_group_id"], v2["linked_group_id"]
        originals = _clips(timeline, "original")
        assert [(clip["linked_group_id"], clip["timeline_start"]) for clip in originals] == [
            (g1, 0), (g2, 1_000_000),
        ]
        assert (_cue(timeline, "Cue one")["linked_group_id"], _cue(timeline, "Cue one")["timeline_start"]) == (g1, 250_000)
        assert (_cue(timeline, "Cue two")["linked_group_id"], _cue(timeline, "Cue two")["timeline_start"]) == (g2, 1_250_000)
        music_before = _clips(timeline, "music")
        assert len(music_before) == 1
        assert (music_before[0]["timeline_start"], music_before[0]["duration_us"], music_before[0]["loop"]) == (0, 2_000_000, True)

        current = _command(client, project_id, converted, [
            {"type": "subtitle", "text": "Detached", "timeline_start": 100_000, "timeline_end": 150_000},
        ], key="reorder-detached")
        assert _cue(current, "Detached")["linked_group_id"] is None
        detached_snapshot = _cue(current, "Detached")

        # Move the second linked group forward to create a timeline gap.
        current = _command(client, project_id, current, [
            {"type": "move_clip", "clip_id": v2["id"], "timeline_start": 1_500_000},
        ], key="move-gap")
        assert _clips(current, "video")[1]["timeline_start"] == 1_500_000
        assert _clips(current, "original")[1]["timeline_start"] == 1_500_000
        assert _cue(current, "Cue two")["timeline_start"] == 1_750_000

        # Reorder compacts from zero and moves each linked group together.
        current = _command(client, project_id, current, [
            {"type": "reorder_clip", "clip_id": v2["id"], "target_index": 0},
        ], key="reorder-linked")
        compacted = current["timeline"]
        ordered_videos = _clips(compacted, "video")
        assert [clip["id"] for clip in ordered_videos] == [v2["id"], v1["id"]]
        assert [clip["timeline_start"] for clip in ordered_videos] == [0, 1_000_000]
        ordered_originals = _clips(compacted, "original")
        assert [(clip["linked_group_id"], clip["timeline_start"]) for clip in ordered_originals] == [
            (g2, 0), (g1, 1_000_000),
        ]
        cue_two = _cue(compacted, "Cue two")
        cue_one = _cue(compacted, "Cue one")
        assert (cue_two["timeline_start"], cue_two["source_in"], cue_two["source_out"]) == (250_000, 1_250_000, 1_750_000)
        assert (cue_one["timeline_start"], cue_one["source_in"], cue_one["source_out"]) == (1_250_000, 250_000, 750_000)
        assert cue_two["linked_group_id"] == g2 and cue_one["linked_group_id"] == g1
        assert _cue(compacted, "Detached") == detached_snapshot
        assert _clips(compacted, "music") == music_before
        assert compacted["duration_us"] == 2_000_000


# ---------------------------------------------------------------------------
# 6. Replace/delete link_mode, loop music trimming and command validation
# ---------------------------------------------------------------------------


def test_replace_linked_clears_old_source_audio_and_subtitles_current_keeps_them(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "DU04Replace")
        project = _project(client)
        project_id = project["project_id"]
        red = _upload(client, project_id, media["red"])
        blue = _upload(client, project_id, media["blue"])
        silent = _upload(client, project_id, media["silent"])
        music = _upload(client, project_id, media["music"], media_type="audio")
        _install_legacy_plan(
            app, project_id,
            _legacy_payload(
                red,
                clips=[{"source_id": "video_01", "start_us": 0, "end_us": 2_000_000, "reason": "legacy"}],
                captions=[{"source_id": "video_01", "start": 0.25, "end": 0.75, "text": "Legacy cue"}],
            ),
            export_settings={
                "subtitles": True, "keep_original": True, "fade": False,
                "music_asset_id": music["asset_id"],
            },
        )
        converted = _timeline(client, project_id)
        timeline = converted["timeline"]
        video = _clips(timeline, "video")[0]
        old_audio = _clips(timeline, "original")[0]
        cue = _cue(timeline, "Legacy cue")
        music_clip = _clips(timeline, "music")[0]
        assert cue is not None and cue["linked_group_id"] == video["linked_group_id"]
        group = video["linked_group_id"]

        linked = _command(client, project_id, converted, [
            {
                "type": "replace_clip", "clip_id": video["id"],
                "asset_id": blue["asset_id"], "source_in": 0, "source_out": 500_000,
            },
        ], key="replace-linked")
        replaced = linked["timeline"]
        new_video = _clips(replaced, "video")[0]
        assert new_video["id"] == video["id"]
        assert new_video["asset_id"] == blue["asset_id"]
        assert new_video["source"]["content_hash"] == blue["content_hash"]
        assert (new_video["source_in"], new_video["source_out"], new_video["duration_us"]) == (0, 500_000, 500_000)
        assert new_video["linked_group_id"] == group and new_video["provenance"] == "user"
        new_audio = _clips(replaced, "original")
        assert len(new_audio) == 1 and new_audio[0]["id"] != old_audio["id"]
        assert new_audio[0]["asset_id"] == blue["asset_id"]
        assert (new_audio[0]["source_in"], new_audio[0]["source_out"]) == (0, 500_000)
        assert (new_audio[0]["timeline_start"], new_audio[0]["duration_us"], new_audio[0]["linked_group_id"]) == (
            new_video["timeline_start"], 500_000, group,
        )
        assert _clips(replaced, "subtitle") == []
        assert _clips(replaced, "music") == [music_clip]
        blue_audio_snapshot = new_audio

        # Replacing only the video track leaves the previous linked original
        # audio untouched and creates no audio for a silent replacement.
        current = _command(client, project_id, linked, [
            {
                "type": "replace_clip", "clip_id": video["id"],
                "asset_id": silent["asset_id"], "link_mode": "current",
            },
        ], key="replace-current-silent")
        current_timeline = current["timeline"]
        silent_video = _clips(current_timeline, "video")[0]
        assert silent_video["asset_id"] == silent["asset_id"]
        assert silent_video["source"]["content_hash"] == silent["content_hash"]
        assert (silent_video["source_in"], silent_video["source_out"], silent_video["duration_us"]) == (0, 500_000, 500_000)
        assert _clips(current_timeline, "original") == blue_audio_snapshot
        assert _clips(current_timeline, "subtitle") == []
        assert _clips(current_timeline, "music") == [music_clip]

        before_invalid = _timeline(client, project_id)
        invalid_cases = [
            (
                "replace-video-with-audio",
                [{"type": "replace_clip", "clip_id": video["id"], "asset_id": music["asset_id"]}],
                "track_asset_mismatch",
            ),
            (
                "replace-music-with-video",
                [{"type": "replace_clip", "clip_id": music_clip["id"], "asset_id": blue["asset_id"]}],
                "track_asset_mismatch",
            ),
            (
                "replace-original-audio",
                [{"type": "replace_clip", "clip_id": blue_audio_snapshot[0]["id"], "asset_id": blue["asset_id"]}],
                "invalid_track_command",
            ),
            (
                "replace-out-of-range",
                [{
                    "type": "replace_clip", "clip_id": video["id"],
                    "asset_id": blue["asset_id"], "source_in": 900_000, "source_out": 2_000_000,
                }],
                "source_out_of_range",
            ),
        ]
        for key, commands, code in invalid_cases:
            response = _command_raw(client, project_id, before_invalid, commands, key)
            assert response.status_code == 422, (key, response.text)
            assert response.json()["code"] == code, (key, response.json())
            assert _timeline(client, project_id) == before_invalid, key


def test_delete_link_modes_loop_music_trim_and_validation_edges(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "DU04Validate")
        project = _project(client)
        project_id = project["project_id"]
        blue = _upload(client, project_id, media["blue"])
        music = _upload(client, project_id, media["music"], media_type="audio")
        timeline = _timeline(client, project_id)
        timeline = _add(client, project_id, timeline, blue, key="edge-add-video")
        timeline = _command(client, project_id, timeline, [
            {"type": "add_clip", "track_id": "audio-music", "asset_id": music["asset_id"], "loop": True},
        ], key="edge-add-loop-music")
        music_clip = _clips(timeline, "music")[0]
        assert (music_clip["timeline_start"], music_clip["duration_us"], music_clip["loop"]) == (0, 1_000_000, True)
        timeline = _command(client, project_id, timeline, [
            {"type": "subtitle", "text": "Independent", "timeline_start": 0, "timeline_end": 500_000},
        ], key="edge-subtitle")

        # Loop music can be extended by timeline_end_us without changing source range.
        trimmed_loop = _command(client, project_id, timeline, [
            {"type": "trim_clip", "clip_id": music_clip["id"], "timeline_end_us": 2_500_000},
        ], key="edge-trim-loop")
        music_after = _clips(trimmed_loop, "music")[0]
        assert music_after["duration_us"] == 2_500_000
        assert (music_after["source_in"], music_after["source_out"]) == (
            music_clip["source_in"], music_clip["source_out"],
        )
        assert music_after["loop"] is True

        # Move independent music; it must not move linked video/audio/subtitle.
        moved_music = _command(client, project_id, trimmed_loop, [
            {"type": "move_clip", "clip_id": music_clip["id"], "timeline_start": 1_000_000},
        ], key="edge-move-music")
        assert _clips(moved_music, "music")[0]["timeline_start"] == 1_000_000
        assert _clips(moved_music, "video")[0]["timeline_start"] == 0
        assert _clips(moved_music, "subtitle")[0]["timeline_start"] == 0
        snapshot = _timeline(client, project_id)
        video_clip = _clips(snapshot, "video")[0]
        original_clip = _clips(snapshot, "original")[0]
        subtitle_clip = _clips(snapshot, "subtitle")[0]

        loop_invalid = _command_raw(client, project_id, snapshot, [
            {"type": "trim_clip", "clip_id": music_clip["id"], "timeline_end_us": 1_000_000},
        ], "edge-loop-end-equal-start")
        assert loop_invalid.status_code == 422
        assert loop_invalid.json()["code"] == "invalid_time_range"
        assert _timeline(client, project_id) == snapshot

        invalid_commands: list[tuple[str, list[dict[str, Any]], str]] = [
            ("trim-video-with-end", [{"type": "trim_clip", "clip_id": video_clip["id"], "timeline_end_us": 500_000}], "invalid_time_range"),
            ("trim-empty", [{"type": "trim_clip", "clip_id": video_clip["id"]}], "empty_command"),
            ("trim-video-thru-subtitle", [{"type": "trim_clip", "clip_id": subtitle_clip["id"], "timeline_end_us": 400_000}], "invalid_track_command"),
            ("set-audio-video", [{"type": "set_audio", "clip_id": video_clip["id"], "volume": 0.5}], "invalid_track_command"),
            ("set-audio-volume-high", [{"type": "set_audio", "clip_id": original_clip["id"], "volume": 4.1}], "validation_failed"),
            ("set-audio-empty", [{"type": "set_audio", "clip_id": original_clip["id"]}], "validation_failed"),
            ("add-video-audio-asset", [{"type": "add_clip", "track_id": "video-v1", "asset_id": music["asset_id"]}], "track_asset_mismatch"),
            ("add-music-video-asset", [{"type": "add_clip", "track_id": "audio-music", "asset_id": blue["asset_id"]}], "track_asset_mismatch"),
            ("add-readonly-original", [{"type": "add_clip", "track_id": "audio-original", "asset_id": blue["asset_id"]}], "track_read_only"),
            ("add-readonly-subtitle", [{"type": "add_clip", "track_id": "subtitle-s1", "asset_id": blue["asset_id"]}], "track_read_only"),
            ("add-unknown-track", [{"type": "add_clip", "track_id": "video-v9", "asset_id": blue["asset_id"]}], "track_not_found"),
            ("add-unknown-asset", [{"type": "add_clip", "track_id": "video-v1", "asset_id": "0" * 32}], "asset_not_usable"),
            ("reorder-music", [{"type": "reorder_clip", "clip_id": music_clip["id"], "target_index": 0}], "invalid_track_command"),
            ("subtitle-whitespace", [{"type": "subtitle", "text": "   ", "timeline_start": 0, "timeline_end": 100_000}], "invalid_subtitle"),
            ("subtitle-missing-end", [{"type": "subtitle", "text": "Missing end", "timeline_start": 0}], "invalid_subtitle"),
            ("subtitle-partial-edit", [{"type": "subtitle", "clip_id": subtitle_clip["id"], "text": "Shifted", "timeline_start": 100_000}], "invalid_subtitle"),
            ("subtitle-too-long", [{"type": "subtitle", "text": "x" * 2001, "timeline_start": 0, "timeline_end": 100_000}], "validation_failed"),
            ("commands-empty", [], "validation_failed"),
            ("commands-unknown-type", [{"type": "set_effect", "clip_id": video_clip["id"]}], "validation_failed"),
        ]
        for key, commands, code in invalid_commands:
            response = _command_raw(client, project_id, snapshot, commands, key)
            assert response.status_code == 422, (key, response.status_code, response.text)
            assert response.json()["code"] == code, (key, response.json())
            assert _timeline(client, project_id) == snapshot, key

        # Valid audio controls apply to both fields and stay owner scoped.
        volume = _command(client, project_id, snapshot, [
            {"type": "set_audio", "clip_id": music_clip["id"], "volume": 0.5, "muted": True},
        ], key="edge-set-audio")
        updated_music = _clips(volume, "music")[0]
        assert updated_music["volume"] == 0.5 and updated_music["muted"] is True
        assert _clips(volume, "video") == _clips(snapshot, "video")

        # delete link_mode=current removes only the selected video; linked
        # original audio and independent tracks stay.  A linked delete removes
        # the newly added clip's linked original audio as well.
        original_id = original_clip["id"]
        current_delete = _command(client, project_id, volume, [
            {"type": "delete_clip", "clip_id": video_clip["id"], "link_mode": "current"},
        ], key="edge-delete-current")
        after_current_delete = current_delete["timeline"]
        assert _clips(after_current_delete, "video") == []
        remaining_original = _clips(after_current_delete, "original")
        assert len(remaining_original) == 1 and remaining_original[0]["id"] == original_id
        assert len(_clips(after_current_delete, "subtitle")) == 1
        assert len(_clips(after_current_delete, "music")) == 1

        readded = _add(client, project_id, current_delete, blue, key="edge-readd-video")
        readded_video = _clips(readded, "video")[0]
        assert readded_video["linked_group_id"] != video_clip["linked_group_id"]
        assert len(_clips(readded, "original")) == 2
        linked_delete = _command(client, project_id, readded, [
            {"type": "delete_clip", "clip_id": readded_video["id"]},
        ], key="edge-delete-linked")
        after_linked_delete = linked_delete["timeline"]
        assert _clips(after_linked_delete, "video") == []
        remaining_after_linked = _clips(after_linked_delete, "original")
        assert len(remaining_after_linked) == 1 and remaining_after_linked[0]["id"] == original_id
        assert len(_clips(after_linked_delete, "subtitle")) == 1
        assert len(_clips(after_linked_delete, "music")) == 1


# ---------------------------------------------------------------------------
# 7. Legacy selection publish protection against manual Timeline edits
# ---------------------------------------------------------------------------


def test_legacy_selection_publish_rejects_stale_base_and_accepts_matching_base(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "DU04LegacyPublish")
        project = _project(client)
        project_id = project["project_id"]
        asset = _upload(client, project_id, media["blue"])
        first = _timeline(client, project_id)
        assert first["timeline"]["revision"] == 1
        with app.state.database.read() as connection:
            owner_id = connection.execute(
                "SELECT owner_id FROM projects WHERE project_id = ?", (project_id,),
            ).fetchone()["owner_id"]
        stale_ref = app.state.timeline_service.current(owner_id, project_id)[1]
        assert stale_ref is not None and stale_ref["revision"] == 1

        _add(client, project_id, first, asset, key="publish-manual-edit")
        snapshot = _timeline(client, project_id)
        assert snapshot["timeline"]["revision"] == 2
        docs_before = _doc_counts(app, project_id)
        payload = _legacy_payload(
            asset,
            clips=[{"source_id": "video_01", "start_us": 0, "end_us": 500_000, "reason": "legacy publish"}],
        )
        edit_ref = app.state.plan_service._ref("edit_plan", 1, payload)

        def publish(base_ref: dict[str, Any] | None, captions: Any = ()) -> dict[str, Any]:
            with app.state.database.write(immediate=True) as connection:
                row = connection.execute(
                    "SELECT * FROM projects WHERE project_id = ? AND owner_id = ?",
                    (project_id, owner_id),
                ).fetchone()
                return app.state.timeline_service.import_legacy(
                    connection, row, edit_payload=payload, edit_ref=edit_ref,
                    base_timeline_ref=base_ref, captions=captions, warnings=[],
                )

        with pytest.raises(ServiceError) as excinfo:
            publish(stale_ref)
        conflict = excinfo.value
        assert conflict.status_code == 409 and conflict.code == "timeline_conflict"
        assert conflict.current_revision == 2
        assert _timeline(client, project_id) == snapshot
        assert _doc_counts(app, project_id) == docs_before

        current_ref = app.state.timeline_service.current(owner_id, project_id)[1]
        assert current_ref is not None and current_ref["revision"] == 2
        with app.state.database.write(immediate=True) as connection:
            row = connection.execute(
                "SELECT * FROM projects WHERE project_id = ? AND owner_id = ?",
                (project_id, owner_id),
            ).fetchone()
            now = _now_text()
            connection.execute(
                "INSERT INTO project_documents(project_id, owner_id, kind, revision, "
                "schema_version, payload_json, payload_hash, created_at, updated_at) "
                "VALUES (?, ?, 'edit_plan', 1, 1, ?, ?, ?, ?)",
                (project_id, owner_id, _json_dumps(payload), edit_ref["hash"], now, now),
            )
            changes = app.state.timeline_service.import_legacy(
                connection, row, edit_payload=payload, edit_ref=edit_ref,
                base_timeline_ref=current_ref,
                captions=[{
                    "source_id": "video_01", "start": 0.1, "end": 0.4,
                    "text": "Published legacy cue",
                }],
                warnings=["legacy warning"],
            )
            updated = app.state.project_service._commit_index_and_state(
                connection, row, name=row["name"], active_stage=row["active_stage"],
                status=row["status"], now=now,
                state_changes={
                    "edit_plan_ref": edit_ref, "workflow_stage": "cut_review",
                    "render_input_hash": None, **changes,
                },
            )
        assert updated.project_revision == snapshot["project_revision"] + 1
        final = _timeline(client, project_id)
        assert final["migrated"] is False
        assert final["timeline"]["revision"] == 3
        timeline = final["timeline"]
        assert timeline["metadata"]["legacy_edit_plan_ref"]["revision"] == 1
        assert timeline["metadata"]["warnings"] == ["legacy warning"]
        videos = _clips(timeline, "video")
        assert len(videos) == 1
        imported = videos[0]
        assert imported["asset_id"] == asset["asset_id"]
        assert (imported["source_in"], imported["source_out"], imported["duration_us"], imported["timeline_start"]) == (
            0, 500_000, 500_000, 0,
        )
        originals = _clips(timeline, "original")
        assert len(originals) == 1
        assert (originals[0]["source_in"], originals[0]["source_out"]) == (0, 500_000)
        cue = _cue(timeline, "Published legacy cue")
        assert cue is not None
        assert (cue["source_in"], cue["source_out"], cue["timeline_start"], cue["duration_us"]) == (
            100_000, 400_000, 100_000, 300_000,
        )


# ---------------------------------------------------------------------------
# 8. Same-Asset instances and edits that race a running export
# ---------------------------------------------------------------------------


def test_same_asset_instances_keep_independent_ranges_links_and_lifecycle(
    tmp_path: Path, media: dict[str, Path],
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as client:
        _register(client, "DU04SameAsset")
        project = _project(client)
        project_id = project["project_id"]
        red = _upload(client, project_id, media["red"])
        blue = _upload(client, project_id, media["blue"])
        music = _upload(client, project_id, media["music"], media_type="audio")
        timeline = _timeline(client, project_id)
        timeline = _add(client, project_id, timeline, red, key="same-red-1")
        timeline = _add(client, project_id, timeline, red, key="same-red-2")
        videos = _clips(timeline, "video")
        assert len(videos) == 2
        first, second = videos
        assert first["id"] != second["id"]
        assert first["asset_id"] == second["asset_id"] == red["asset_id"]
        g1, g2 = first["linked_group_id"], second["linked_group_id"]
        assert g1 and g2 and g1 != g2
        originals = _clips(timeline, "original")
        assert len(originals) == 2
        first_original = next(clip for clip in originals if clip["linked_group_id"] == g1)
        second_original = next(clip for clip in originals if clip["linked_group_id"] == g2)
        assert first_original["id"] != second_original["id"]
        assert (first["timeline_start"], second["timeline_start"]) == (0, 2_000_000)
        assert (first["duration_us"], second["duration_us"]) == (2_000_000, 2_000_000)
        assert (first_original["timeline_start"], second_original["timeline_start"]) == (0, 2_000_000)
        assert (first_original["duration_us"], second_original["duration_us"]) == (2_000_000, 2_000_000)

        # Two uses of the same music Asset are independent loop/non-loop clips.
        timeline = _add(
            client, project_id, timeline, music, track="audio-music",
            loop=True, key="same-music-1",
        )
        timeline = _add(
            client, project_id, timeline, music, track="audio-music",
            key="same-music-2",
        )
        music_clips = _clips(timeline, "music")
        assert len(music_clips) == 2
        music_one, music_two = music_clips
        assert music_one["id"] != music_two["id"]
        assert music_one["asset_id"] == music_two["asset_id"] == music["asset_id"]
        assert (music_one["timeline_start"], music_one["duration_us"], music_one["loop"]) == (0, 1_000_000, True)
        assert (music_two["timeline_start"], music_two["duration_us"], music_two["loop"]) == (1_000_000, 1_000_000, False)

        # Trimming one linked instance leaves the other instance and its linked
        # original audio completely unchanged.
        timeline = _command(client, project_id, timeline, [
            {"type": "trim_clip", "clip_id": first["id"], "source_out": 500_000},
        ], key="same-trim-first")
        videos = _clips(timeline, "video")
        assert (videos[0]["source_in"], videos[0]["source_out"], videos[0]["duration_us"]) == (0, 500_000, 500_000)
        assert (videos[1]["source_in"], videos[1]["source_out"], videos[1]["duration_us"]) == (0, 2_000_000, 2_000_000)
        originals = _clips(timeline, "original")
        first_original = next(clip for clip in originals if clip["linked_group_id"] == g1)
        second_original = next(clip for clip in originals if clip["linked_group_id"] == g2)
        assert (first_original["source_in"], first_original["source_out"], first_original["duration_us"]) == (0, 500_000, 500_000)
        assert (second_original["source_in"], second_original["source_out"], second_original["duration_us"]) == (0, 2_000_000, 2_000_000)

        # Moving the second linked instance moves only its own group.
        timeline = _command(client, project_id, timeline, [
            {"type": "move_clip", "clip_id": second["id"], "timeline_start": 3_000_000},
        ], key="same-move-second")
        assert _clips(timeline, "video")[0]["timeline_start"] == 0
        assert _clips(timeline, "video")[1]["timeline_start"] == 3_000_000
        assert next(c for c in _clips(timeline, "original") if c["linked_group_id"] == g1)["timeline_start"] == 0
        second_original_moved = next(
            c for c in _clips(timeline, "original") if c["linked_group_id"] == g2
        )
        assert second_original_moved["timeline_start"] == 3_000_000

        # Replacing one linked instance rebuilds only its original audio; the
        # other instance of the same original Asset still points to red.
        timeline = _command(client, project_id, timeline, [
            {
                "type": "replace_clip", "clip_id": first["id"],
                "asset_id": blue["asset_id"], "source_in": 0, "source_out": 500_000,
            },
        ], key="same-replace-first")
        replaced_videos = _clips(timeline, "video")
        assert replaced_videos[0]["asset_id"] == blue["asset_id"]
        assert replaced_videos[1]["asset_id"] == red["asset_id"]
        assert replaced_videos[1]["duration_us"] == 2_000_000
        originals = _clips(timeline, "original")
        assert len(originals) == 2
        new_first_audio = next(clip for clip in originals if clip["linked_group_id"] == g1)
        untouched_second_audio = next(clip for clip in originals if clip["linked_group_id"] == g2)
        assert new_first_audio["asset_id"] == blue["asset_id"]
        assert new_first_audio["id"] != first_original["id"]
        assert untouched_second_audio == second_original_moved

        # Loop trim and replacement of one music instance do not alter the other.
        music_one = _clips(timeline, "music")[0]
        music_two = _clips(timeline, "music")[1]
        timeline = _command(client, project_id, timeline, [
            {"type": "trim_clip", "clip_id": music_one["id"], "timeline_end_us": 2_500_000},
        ], key="same-trim-music-one")
        music_clips = _clips(timeline, "music")
        assert (music_clips[0]["duration_us"], music_clips[0]["timeline_start"]) == (2_500_000, 0)
        assert music_clips[0]["source_out"] == music_one["source_out"]
        assert music_clips[1] == music_two
        timeline = _command(client, project_id, timeline, [
            {
                "type": "replace_clip", "clip_id": music_two["id"],
                "asset_id": music["asset_id"], "source_in": 0, "source_out": 500_000,
                "link_mode": "linked",
            },
        ], key="same-replace-music-two")
        music_clips = _clips(timeline, "music")
        assert music_clips[0]["id"] == music_one["id"] and music_clips[0]["duration_us"] == 2_500_000
        assert music_clips[1]["id"] == music_two["id"]
        assert (music_clips[1]["source_in"], music_clips[1]["source_out"], music_clips[1]["duration_us"]) == (0, 500_000, 500_000)

        # Deleting the second linked video instance leaves the first instance,
        # its rebuilt original audio, both music instances and subtitle track intact.
        timeline = _command(client, project_id, timeline, [
            {"type": "delete_clip", "clip_id": second["id"]},
        ], key="same-delete-second")
        assert [clip["id"] for clip in _clips(timeline, "video")] == [first["id"]]
        assert next(
            clip for clip in _clips(timeline, "video") if clip["id"] == first["id"]
        )["asset_id"] == blue["asset_id"]
        remaining_originals = _clips(timeline, "original")
        assert len(remaining_originals) == 1
        assert remaining_originals[0]["linked_group_id"] == g1
        assert remaining_originals[0]["asset_id"] == blue["asset_id"]
        assert len(_clips(timeline, "music")) == 2
        assert _clips(timeline, "subtitle") == []


def test_edit_during_running_export_keeps_artifact_historical_and_old_success_safe(
    tmp_path: Path, media: dict[str, Path], monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    worker = _worker(app)
    with _client(app) as client:
        _register(client, "DU04RunningEdit")
        project = _project(client)
        project_id = project["project_id"]
        asset = _upload(client, project_id, media["blue"])
        timeline = _add(client, project_id, _timeline(client, project_id), asset, key="running-add")
        base_job = _export(client, project_id, timeline, "running-base")
        assert worker.run_once() is True
        workspace = _workspace(client, project_id)
        base_artifact = _artifact(workspace, base_job["job"]["job_id"])
        base_bytes = client_download(client, base_artifact)
        assert base_artifact["current"] is True

        timeline = _command(client, project_id, timeline, [
            {"type": "trim_clip", "clip_id": _clips(timeline, "video")[0]["id"], "source_out": 500_000},
        ], key="running-trim")
        running_job = _export(client, project_id, timeline, "running-export")
        started = threading.Event()
        release = threading.Event()
        original_render = TimelineRenderer._render

        def gated_render(self: Any, frozen: Any, workdir: Any, context: Any, **kwargs: Any) -> Any:
            started.set()
            if not release.wait(timeout=30):
                raise RuntimeError("test gate timed out")
            return original_render(self, frozen, workdir, context, **kwargs)

        monkeypatch.setattr(TimelineRenderer, "_render", gated_render)
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(worker.run_once)
            assert started.wait(timeout=15), "export render did not start"
            # Edit while the old revision is actually rendering.
            edited = _command(client, project_id, timeline, [
                {"type": "move_clip", "clip_id": _clips(timeline, "video")[0]["id"], "timeline_start": 1_000_000},
            ], key="running-edit")
            release.set()
            assert future.result(timeout=60) is True
        monkeypatch.setattr(TimelineRenderer, "_render", original_render)

        workspace = _workspace(client, project_id)
        rendered = _job(workspace, running_job["job"]["job_id"])
        assert rendered["status"] == "succeeded", rendered
        assert rendered["result"]["timeline_revision"] == 3
        historical = _artifact(workspace, rendered["job_id"])
        assert historical["revision"] == 3
        assert historical["current"] is False
        assert workspace["last_success_artifact_id"] == base_artifact["artifact_id"]
        refreshed_base = next(
            item for item in workspace["artifacts"]
            if item["artifact_id"] == base_artifact["artifact_id"]
        )
        assert refreshed_base["current"] is False
        preserved = client.get(base_artifact["download_url"])
        assert preserved.status_code == 200 and preserved.content == base_bytes
        historical_download = client.get(historical["download_url"])
        assert historical_download.status_code == 200
        historical_file = tmp_path / "historical.mp4"
        historical_file.write_bytes(historical_download.content)
        _decode(historical_file)
        assert _timeline(client, project_id)["timeline"] == edited["timeline"]
        assert _timeline(client, project_id)["timeline"]["revision"] == 4
