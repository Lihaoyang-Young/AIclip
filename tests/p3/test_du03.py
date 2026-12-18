"""DU-03 schema migration and real media/API tests.

The first slice proves that existing DU-02 v1 data survives the v2 upgrade.
No model/provider call is made by these tests.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from core.filesystem import io_path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, SESSION_COOKIE, create_app
from server.assets import AssetService
from server.config import Settings
from server.database import (
    EXPECTED_TABLES,
    MIGRATIONS,
    SCHEMA_VERSION,
    Database,
    Migration,
    MigrationError,
)
from server.services import ProjectService, ServiceError

V1_CHECKSUM = "feded6ffd5d5b5a3060d4757a0cdde1b2f323ce5589fb2b22cfafc12c70723cf"
NOW = "2026-12-14T08:00:00Z"
HASH_A = "a" * 64
HASH_B = "b" * 64


def _create_v1_with_related_data(path: Path) -> None:
    """Create the unchanged v1 schema and one row in every media-related table."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path, isolation_level=None) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("BEGIN IMMEDIATE")
        for statement in MIGRATIONS[1].statements:
            connection.execute(statement)
        connection.execute("PRAGMA user_version = 1")
        connection.execute(
            "INSERT INTO schema_migrations(version, checksum, applied_at, app_build) "
            "VALUES (1, ?, ?, '3.0.0-du02')",
            (MIGRATIONS[1].checksum, NOW),
        )
        connection.execute(
            "INSERT INTO users(user_id, username, username_normalized, password_hash, "
            "password_algorithm, password_params_json, created_at, updated_at) "
            "VALUES ('u1', 'Owner', 'owner', '$argon2id$test', 'argon2id', '{}', ?, ?)",
            (NOW, NOW),
        )
        connection.execute(
            "INSERT INTO projects(project_id, owner_id, name, start_mode, status, "
            "active_stage, project_revision, schema_version, state_json, idempotency_key, "
            "create_request_hash, created_at, updated_at) "
            "VALUES ('p1', 'u1', 'Existing', 'assets', 'active', 'assets', 1, 1, "
            "'{\"project_revision\":1}', 'create-p1', 'request-p1', ?, ?)",
            (NOW, NOW),
        )
        connection.execute(
            "INSERT INTO assets(asset_id, project_id, owner_id, media_type, origin, "
            "display_name, storage_key, content_hash, probe_json, source_range_json, "
            "provenance_json, created_at, updated_at) "
            "VALUES ('a1', 'p1', 'u1', 'video', 'upload', 'same.mp4', "
            "'media/p1/a1.mp4', ?, '{}', '{}', '{}', ?, ?)",
            (HASH_A, NOW, NOW),
        )
        connection.execute(
            "INSERT INTO jobs(job_id, project_id, owner_id, type, status, input_revision, "
            "input_hash, attempt, progress, cancel_requested, created_at, updated_at) "
            "VALUES ('j1', 'p1', 'u1', 'render', 'succeeded', 1, 'old-input', "
            "1, 1, 0, ?, ?)",
            (NOW, NOW),
        )
        connection.execute(
            "INSERT INTO artifacts(artifact_id, project_id, owner_id, job_id, kind, "
            "revision, storage_key, content_hash, size_bytes, status, created_at, updated_at) "
            "VALUES ('out1', 'p1', 'u1', 'j1', 'render', 1, 'artifacts/p1/out1.mp4', "
            "?, 123, 'ready', ?, ?)",
            (HASH_B, NOW, NOW),
        )
        connection.commit()


def _column_names(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def _assert_v1_data_survives(database: Database) -> None:
    with database.read() as connection:
        assert int(connection.execute("PRAGMA user_version").fetchone()[0]) == 2
        assert [row[0] for row in connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        )] == [1, 2]
        assert EXPECTED_TABLES <= {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert connection.execute(
            "SELECT name, project_revision FROM projects WHERE project_id = 'p1'"
        ).fetchone()[:] == ("Existing", 1)
        asset = connection.execute(
            "SELECT asset_id, content_hash, size_bytes, mime_type, idempotency_key "
            "FROM assets"
        ).fetchone()
        assert tuple(asset) == ("a1", HASH_A, None, None, None)
        job = connection.execute(
            "SELECT status, lease_generation, idempotency_key FROM jobs WHERE job_id = 'j1'"
        ).fetchone()
        assert tuple(job) == ("succeeded", 0, None)
        artifact = connection.execute(
            "SELECT status, size_bytes, metadata_json FROM artifacts WHERE artifact_id = 'out1'"
        ).fetchone()
        assert tuple(artifact) == ("ready", 123, "{}")
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_v1_to_v2_preserves_related_data_backup_and_failed_upgrade_rolls_back(
    tmp_path: Path,
) -> None:
    assert MIGRATIONS[1].checksum == V1_CHECKSUM
    assert SCHEMA_VERSION == 2
    settings = Settings.from_env(data_dir=tmp_path / "upgrade", secure_cookies=False)
    _create_v1_with_related_data(settings.database_path)
    database = Database(settings)
    database.initialize()
    _assert_v1_data_survives(database)
    # Legacy rows survive the migration, but missing probe/size/MIME are an
    # explicit re-upload boundary rather than fabricated successful metadata.
    assets = AssetService(database, settings, ProjectService(database))
    with pytest.raises(ServiceError) as incomplete:
        assets.list("u1", "p1")
    assert incomplete.value.status_code == 409
    assert incomplete.value.code == "asset_metadata_incomplete"
    backups = list(io_path(settings.backups_dir, force_extended=True).glob("pre-v2-*.sqlite3"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as backup:
        assert int(backup.execute("PRAGMA user_version").fetchone()[0]) == 1
        assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert backup.execute("SELECT COUNT(*) FROM projects").fetchone()[0] == 1
        assert "idempotency_key" not in _column_names(backup, "jobs")
    database.initialize()
    assert len(list(settings.backups_dir.glob("pre-v2-*.sqlite3"))) == 1

    failed_settings = Settings.from_env(data_dir=tmp_path / "failed", secure_cookies=False)
    _create_v1_with_related_data(failed_settings.database_path)
    failed = Database(failed_settings)
    original = MIGRATIONS[2]
    statements = list(original.statements)
    # The first ALTER is valid; the second fails, proving transactional rollback.
    statements[1] = "ALTER TABLE assets ADD COLUMN mime_type TEXT,"
    MIGRATIONS[2] = Migration(version=2, statements=tuple(statements))
    try:
        with pytest.raises(MigrationError, match="migration to v2 failed"):
            failed.initialize()
    finally:
        MIGRATIONS[2] = original
    with sqlite3.connect(failed.path) as connection:
        assert int(connection.execute("PRAGMA user_version").fetchone()[0]) == 1
        assert "size_bytes" not in _column_names(connection, "assets")
        assert "mime_type" not in _column_names(connection, "assets")
        assert connection.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version = 2"
        ).fetchone()[0] == 0
    assert len(list(failed_settings.backups_dir.glob("pre-v2-*.sqlite3"))) == 1
    failed.initialize()
    _assert_v1_data_survives(failed)


# ---------------------------------------------------------------------------
# Real FFmpeg asset/API tests (offline; no model/provider call)
# ---------------------------------------------------------------------------

ORIGIN = "http://testserver"
PASSWORD = "Correct-horse-12345"


def _client(app: Any) -> TestClient:
    return TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)


def _csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF_COOKIE)
    assert token
    return {"Origin": ORIGIN, "X-CSRF-Token": token}


def _register(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/register",
        json={"username": username, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 201, response.text


def _create_project(client: TestClient, name: str = "Assets") -> dict[str, Any]:
    response = client.post(
        "/api/projects",
        json={"name": name, "start_mode": "assets", "idempotency_key": name},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _make_video(
    path: Path,
    *,
    color: str = "red",
    duration: float = 1,
    audio_duration: float | None = 1,
    second_video: bool = False,
) -> Path:
    """Create a small real MP4, optionally with two video streams or long audio."""
    path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={duration}",
    ]
    if second_video:
        command += ["-f", "lavfi", "-i", "color=c=blue:s=320x180:r=30:d=4"]
    if audio_duration is not None:
        command += [
            "-f", "lavfi", "-i",
            f"sine=frequency=1000:sample_rate=48000:duration={audio_duration}",
        ]
    command += ["-map", "0:v:0"]
    if second_video:
        command += ["-map", "1:v:0"]
    if audio_duration is not None:
        command += ["-map", "2:a:0" if second_video else "1:a:0"]
    command += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if audio_duration is not None:
        command += ["-c:a", "aac"]
    if second_video:
        command += ["-disposition:v:0", "none", "-disposition:v:1", "default"]
    command.append(str(path))
    result = subprocess.run(command, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    return path


def _upload(
    client: TestClient,
    project_id: str,
    path: Path,
    *,
    expected_revision: int,
    key: str,
    filename: str = "same.mp4",
) -> Any:
    return client.post(
        f"/api/projects/{project_id}/assets",
        data={
            "expected_revision": str(expected_revision),
            "idempotency_key": key,
        },
        files={"file": (filename, path.read_bytes(), "video/mp4")},
        headers=_csrf(client),
    )


@pytest.fixture
def media_app(tmp_path: Path) -> Any:
    return create_app(
        web_dist=tmp_path / "no-dist",
        data_dir=tmp_path / "asset-data",
        secure_cookies=False,
    )


def test_asset_upload_idempotency_stable_append_range_and_permissions(
    media_app: Any, tmp_path: Path,
) -> None:
    first_path = _make_video(tmp_path / "media" / "first.mp4")
    different_path = _make_video(tmp_path / "media" / "different.mp4", color="green")
    third_path = _make_video(tmp_path / "media" / "third.mp4", color="blue")
    with _client(media_app) as alice, _client(media_app) as bob:
        _register(alice, "AssetAlice")
        project = _create_project(alice)
        project_id = project["project_id"]
        first = _upload(
            alice, project_id, first_path, expected_revision=1, key="upload-1",
        )
        assert first.status_code == 201, first.text
        asset = first.json()
        assert asset["display_name"] == "same.mp4"
        assert asset["size_bytes"] == first_path.stat().st_size
        assert asset["content_hash"] == hashlib.sha256(first_path.read_bytes()).hexdigest()
        assert asset["probe"]["has_audio"] is True
        assert asset["probe"]["video_stream_index"] == 0
        assert asset["source_range"]["end_us"] > asset["source_range"]["start_us"]
        assert "storage_key" not in asset and "owner_id" not in asset
        assert "D:" not in json.dumps(asset)

        replay = _upload(
            alice, project_id, first_path, expected_revision=1, key="upload-1",
        )
        assert replay.status_code == 200, replay.text
        assert replay.json()["asset_id"] == asset["asset_id"]
        conflict = _upload(
            alice, project_id, different_path, expected_revision=1, key="upload-1",
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "idempotency_conflict"

        second = _upload(
            alice, project_id, different_path, expected_revision=2, key="upload-2",
        )
        third = _upload(
            alice, project_id, third_path, expected_revision=3, key="upload-3",
        )
        assert second.status_code == third.status_code == 201
        assert second.json()["asset_id"] != asset["asset_id"]
        assert third.json()["asset_id"] not in {asset["asset_id"], second.json()["asset_id"]}
        assets = alice.get(f"/api/projects/{project_id}/assets")
        assert assets.status_code == 200
        rows = assets.json()["assets"]
        assert [row["asset_id"] for row in rows] == [
            asset["asset_id"], second.json()["asset_id"], third.json()["asset_id"],
        ]
        assert [row["content_hash"] for row in rows[:2]] == [
            asset["content_hash"], second.json()["content_hash"],
        ]
        latest = alice.get(f"/api/projects/{project_id}").json()
        assert latest["project_revision"] == 4

        media = alice.get(asset["media_url"])
        assert media.status_code == 200
        assert media.content == first_path.read_bytes()
        assert media.headers["accept-ranges"] == "bytes"
        assert media.headers["cache-control"] == "private, no-store"
        assert media.headers["content-type"].startswith("video/mp4")
        assert "inline" in media.headers["content-disposition"]
        partial = alice.get(asset["media_url"], headers={"Range": "bytes=0-99"})
        assert partial.status_code == 206
        assert partial.content == first_path.read_bytes()[:100]
        assert partial.headers["content-range"] == f"bytes 0-99/{len(media.content)}"
        head = alice.head(asset["media_url"])
        assert head.status_code == 200 and head.content == b""
        assert int(head.headers["content-length"]) == len(media.content)
        outside = alice.get(
            asset["media_url"], headers={"Range": f"bytes={len(media.content)}-"},
        )
        assert outside.status_code == 416
        assert outside.headers["content-range"] == f"bytes */{len(media.content)}"
        assert "text/html" not in outside.headers["content-type"]
        attachment = alice.get(asset["media_url"], params={"download": "true"})
        assert "attachment" in attachment.headers["content-disposition"]

        _register(bob, "AssetBob")
        bob_project = _create_project(bob, "BobAssets")
        for path in (
            f"/api/projects/{project_id}/assets",
            asset["media_url"],
        ):
            denied = bob.get(path)
            assert denied.status_code == 404, (path, denied.text)
        cross_project = bob.get(
            f"/api/projects/{bob_project['project_id']}/assets/{asset['asset_id']}/media",
            headers={"Range": "bytes=0-10"},
        )
        assert cross_project.status_code == 404
        denied_upload = _upload(
            bob, project_id, third_path, expected_revision=1, key="bob-attack",
        )
        assert denied_upload.status_code == 404
        missing_csrf = alice.post(
            f"/api/projects/{project_id}/assets",
            data={"expected_revision": "4"},
            files={"file": ("same.mp4", third_path.read_bytes(), "video/mp4")},
            headers={"Origin": ORIGIN},
        )
        assert missing_csrf.status_code == 403
        assert missing_csrf.json()["code"] == "csrf_failed"
        with _client(media_app) as anonymous:
            assert anonymous.get(asset["media_url"]).status_code == 401


def test_asset_upload_rejects_bad_input_and_rolls_back_orphan_file(
    media_app: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    valid = _make_video(tmp_path / "valid.mp4")
    with _client(media_app) as client:
        _register(client, "BadInput")
        project = _create_project(client, "BadInputProject")
        project_id = project["project_id"]
        empty = tmp_path / "empty.mp4"
        empty.write_bytes(b"")
        empty_response = _upload(
            client, project_id, empty, expected_revision=1, key="empty",
        )
        assert empty_response.status_code == 422
        assert empty_response.json()["code"] == "invalid_media"
        bad = tmp_path / "bad.mp4"
        bad.write_bytes(b"not an mp4")
        bad_response = _upload(
            client, project_id, bad, expected_revision=1, key="bad",
        )
        assert bad_response.status_code == 422
        assert bad_response.json()["code"] == "invalid_media"
        assert client.get(f"/api/projects/{project_id}/assets").json()["assets"] == []

        original = media_app.state.project_service._commit_index_and_state

        def fail_commit(*args: Any, **kwargs: Any) -> None:
            raise sqlite3.IntegrityError("injected commit failure")

        monkeypatch.setattr(
            media_app.state.project_service, "_commit_index_and_state", fail_commit,
        )
        failed = _upload(
            client, project_id, valid, expected_revision=1, key="db-failure",
        )
        assert failed.status_code == 500
        assert failed.json()["code"] == "internal_error"
        monkeypatch.setattr(
            media_app.state.project_service, "_commit_index_and_state", original,
        )
        assert list(media_app.state.settings.media_root.rglob("*.mp4")) == []
        assert list(media_app.state.settings.work_root.rglob("*.upload")) == []
        recovered = _upload(
            client, project_id, valid, expected_revision=1, key="recovered",
        )
        assert recovered.status_code == 201, recovered.text

        # A changed immutable file must never be served as the original asset.
        with media_app.state.database.read() as connection:
            row = connection.execute("SELECT storage_key FROM assets").fetchone()
        stored = io_path(media_app.state.asset_service.store.resolve(row["storage_key"]))
        stored.write_bytes(b"corrupted")
        corrupt = client.get(recovered.json()["media_url"])
        assert corrupt.status_code == 410
        assert corrupt.json()["code"] == "media_corrupt"

    monkeypatch.setenv("AICLIP_MAX_UPLOAD_BYTES", "16")
    limited_app = create_app(
        web_dist=tmp_path / "no-dist",
        data_dir=tmp_path / "limited-data",
        secure_cookies=False,
    )
    with _client(limited_app) as client:
        _register(client, "Limited")
        project = _create_project(client, "LimitedProject")
        response = _upload(
            client,
            project["project_id"],
            valid,
            expected_revision=1,
            key="too-large",
        )
        assert response.status_code == 413
        assert response.json()["code"] == "upload_too_large"
        oversized_body = tmp_path / "oversized-body.mp4"
        oversized_body.write_bytes(b"x" * (16 + 1024 * 1024 + 1))
        raw_limited = _upload(
            client,
            project["project_id"],
            oversized_body,
            expected_revision=1,
            key="raw-too-large",
        )
        assert raw_limited.status_code == 413, raw_limited.text
        assert client.get(
            f"/api/projects/{project['project_id']}/assets"
        ).json()["assets"] == []


def test_asset_probe_preserves_short_video_dual_stream_and_no_audio(
    media_app: Any, tmp_path: Path,
) -> None:
    long_audio = _make_video(
        tmp_path / "long-audio.mp4", duration=1, audio_duration=4,
    )
    dual = _make_video(
        tmp_path / "dual.mp4", duration=1, audio_duration=4, second_video=True,
    )
    silent = _make_video(tmp_path / "silent.mp4", audio_duration=None)
    with _client(media_app) as client:
        _register(client, "ProbeOwner")
        project = _create_project(client, "ProbeProject")
        long_response = _upload(
            client, project["project_id"], long_audio, expected_revision=1, key="long",
        )
        dual_response = _upload(
            client, project["project_id"], dual, expected_revision=2, key="dual",
        )
        silent_response = _upload(
            client, project["project_id"], silent, expected_revision=3, key="silent",
        )
        assert long_response.status_code == dual_response.status_code == silent_response.status_code == 201
        long_probe = long_response.json()["probe"]
        assert 900_000 <= long_probe["video_end_us"] <= 1_100_000
        assert long_probe["container_duration_us"] >= 3_900_000
        dual_probe = dual_response.json()["probe"]
        assert dual_probe["video_stream_index"] == 0
        assert 900_000 <= dual_probe["video_end_us"] <= 1_100_000
        assert dual_probe["container_duration_us"] >= 3_900_000
        silent_probe = silent_response.json()["probe"]
        assert silent_probe["has_audio"] is False
        assert silent_probe["audio_stream_index"] is None
        assert silent_probe["audio_codec"] is None


def test_asset_upload_concurrent_idempotency_and_cas_retry(
    media_app: Any, tmp_path: Path,
) -> None:
    first_path = _make_video(tmp_path / "race" / "first.mp4")
    second_path = _make_video(tmp_path / "race" / "second.mp4", color="green")
    third_path = _make_video(tmp_path / "race" / "third.mp4", color="blue")
    with _client(media_app) as owner:
        _register(owner, "ConcurrentUpload")
        project = _create_project(owner, "ConcurrentProject")
        session = owner.cookies.get(SESSION_COOKIE)
        csrf = owner.cookies.get(CSRF_COOKIE)
        assert session and csrf
        with _client(media_app) as first, _client(media_app) as second:
            for client in (first, second):
                client.cookies.set(SESSION_COOKIE, session)
                client.cookies.set(CSRF_COOKIE, csrf)
            with ThreadPoolExecutor(max_workers=2) as executor:
                responses = list(executor.map(
                    lambda client: _upload(
                        client,
                        project["project_id"],
                        first_path,
                        expected_revision=1,
                        key="same-race",
                    ),
                    (first, second),
                ))
            assert sorted(response.status_code for response in responses) == [200, 201], [
                (response.status_code, response.text) for response in responses
            ]
            assert len({response.json()["asset_id"] for response in responses}) == 1
            rows = first.get(f"/api/projects/{project['project_id']}/assets").json()["assets"]
            assert len(rows) == 1
            assert first.get(
                f"/api/projects/{project['project_id']}"
            ).json()["project_revision"] == 2

            # Different files/keys sharing one revision cannot both commit.  The
            # loser retains its idempotency key and can retry against the latest.
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [
                    executor.submit(
                        _upload,
                        client,
                        project["project_id"],
                        path,
                        expected_revision=2,
                        key=key,
                    )
                    for client, path, key in (
                        (first, second_path, "race-second"),
                        (second, third_path, "race-third"),
                    )
                ]
                racing = [future.result() for future in futures]
            assert sorted(response.status_code for response in racing) == [201, 409]
            loser = next(response for response in racing if response.status_code == 409)
            loser_index = racing.index(loser)
            loser_key = ("race-second", "race-third")[loser_index]
            loser_path = (second_path, third_path)[loser_index]
            assert loser.json()["code"] == "revision_conflict"
            assert loser.json()["current_revision"] == 3
            retry = _upload(
                first,
                project["project_id"],
                loser_path,
                expected_revision=3,
                key=loser_key,
            )
            assert retry.status_code == 201, retry.text
            rows = first.get(f"/api/projects/{project['project_id']}/assets").json()["assets"]
            assert len(rows) == 3
            assert len({row["asset_id"] for row in rows}) == 3
            assert len(list(media_app.state.settings.media_root.rglob("*.mp4"))) == 3


def test_audio_asset_upload_probe_and_media_download(media_app: Any, tmp_path: Path) -> None:
    music = tmp_path / "music.wav"
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=1",
        str(music),
    ], check=True, capture_output=True, timeout=60)
    with _client(media_app) as client:
        _register(client, "AudioOwner")
        project = _create_project(client, "AudioProject")
        response = client.post(
            f"/api/projects/{project['project_id']}/assets",
            data={
                "expected_revision": "1",
                "idempotency_key": "music-1",
                "media_type": "audio",
            },
            files={"file": ("music.wav", music.read_bytes(), "audio/wav")},
            headers=_csrf(client),
        )
        assert response.status_code == 201, response.text
        asset = response.json()
        assert asset["media_type"] == "audio"
        assert asset["probe"]["video_stream_index"] is None
        assert asset["probe"]["video_codec"] is None
        assert asset["probe"]["has_audio"] is True
        assert asset["probe"]["audio_stream_index"] == 0
        assert asset["probe"]["audio_sample_rate"] == 48_000
        assert asset["source_range"]["end_us"] >= 900_000
        media = client.get(asset["media_url"])
        assert media.status_code == 200
        assert media.content == music.read_bytes()
        assert media.headers["content-type"].startswith("audio/wav")

        bad = client.post(
            f"/api/projects/{project['project_id']}/assets",
            data={
                "expected_revision": "2",
                "idempotency_key": "bad-audio",
                "media_type": "audio",
            },
            files={"file": ("bad.wav", b"not audio", "audio/wav")},
            headers=_csrf(client),
        )
        assert bad.status_code == 422
        assert len(client.get(f"/api/projects/{project['project_id']}/assets").json()["assets"]) == 1


def test_worker_recovers_stale_upload_and_media_orphans_with_live_grace(
    media_app: Any, tmp_path: Path,
) -> None:
    from server.worker import Worker

    valid = _make_video(tmp_path / "valid-recovery.mp4")
    with _client(media_app) as client:
        _register(client, "RecoveryOwner")
        project = _create_project(client, "RecoveryProject")
        response = _upload(client, project["project_id"], valid, expected_revision=1, key="recovery")
        assert response.status_code == 201
        asset = response.json()
        with media_app.state.database.read() as connection:
            key = connection.execute(
                "SELECT storage_key FROM assets WHERE asset_id = ?", (asset["asset_id"],),
            ).fetchone()[0]
        committed = io_path(media_app.state.asset_service.store.resolve(key))
        old_media = io_path(media_app.state.settings.media_root / project["project_id"] / "old-orphan.mp4")
        recent_media = io_path(media_app.state.settings.media_root / project["project_id"] / "recent-orphan.mp4")
        old_media.write_bytes(b"old orphan")
        recent_media.write_bytes(b"recent orphan")
        uploads = io_path(media_app.state.settings.work_root / "uploads", force_extended=True)
        uploads.mkdir(parents=True, exist_ok=True)
        old_staging = uploads / "old.upload"
        recent_staging = uploads / "recent.upload"
        old_staging.write_bytes(b"old staging")
        recent_staging.write_bytes(b"recent staging")
        old = time.time() - 3600
        for path in (old_media, old_staging):
            os.utime(path, (old, old))

        worker = Worker(
            media_app.state.settings, media_app.state.database, media_app.state.project_service,
        )
        recovered = worker.recover()
        assert recovered["media_orphans_removed"] == 1
        assert recovered["upload_staging_removed"] == 1
        assert committed.is_file() and client.get(asset["media_url"]).status_code == 200
        assert not old_media.exists() and not old_staging.exists()
        assert recent_media.is_file() and recent_staging.is_file()
        assert valid.exists()
