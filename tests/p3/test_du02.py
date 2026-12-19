"""DU-02 real FastAPI + SQLite tests (R003-R006; DU-01 regression preserved separately).

All application tests use isolated temporary AICLIP data directories.  No real
model/provider calls are made or claimed; cache tests exercise persistence and
invalidation primitives only, leaving real analyzer invocation counts to DU-03.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jsonschema.exceptions import SchemaError, ValidationError

from server.app import CSRF_COOKIE, SESSION_COOKIE, create_app
from server.cache import (
    AnalysisCacheService,
    build_analysis_cache_key,
    build_cache_material,
    hash_file,
    hash_stream,
)
from server.config import Settings
from server.database import (
    EXPECTED_TABLES,
    MIGRATIONS,
    SCHEMA_VERSION,
    Database,
    Migration,
    MigrationError,
)
from server.services import ResourceNotFound
from server.storage import AtomicFileStore, atomic_write_bytes
from core.filesystem import io_path

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"
ORIGIN_HEADERS = {"Origin": ORIGIN}


def _client(app: Any) -> TestClient:
    return TestClient(app, base_url=ORIGIN)


def _register(client: TestClient, username: str, password: str = PASSWORD) -> Any:
    response = client.post(
        "/api/auth/register",
        json={"username": username, "password": password},
        headers=ORIGIN_HEADERS,
    )
    assert response.status_code == 201, response.text
    return response


def _csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF_COOKIE)
    assert token
    return {**ORIGIN_HEADERS, "X-CSRF-Token": token}


def _create(
    client: TestClient,
    name: str,
    start_mode: str = "idea",
    idempotency_key: str | None = None,
) -> Any:
    response = client.post(
        "/api/projects",
        json={
            "name": name,
            "start_mode": start_mode,
            "idempotency_key": idempotency_key or uuid.uuid4().hex,
        },
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response


def _owner_id(client: TestClient) -> str:
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    return response.json()["user"]["user_id"]


def _now() -> str:
    return "2026-12-13T00:00:00.000000Z"


def _seed_asset(
    database: Database,
    project: dict[str, Any],
    owner_id: str,
    *,
    asset_id: str | None = None,
    content: bytes = b"real-content-for-hash",
) -> tuple[str, str]:
    asset_id = asset_id or str(uuid.uuid4())
    content_hash = hashlib.sha256(content).hexdigest()
    with database.write() as connection:
        connection.execute(
            "INSERT INTO assets(asset_id, project_id, owner_id, media_type, origin, "
            "display_name, storage_key, content_hash, probe_json, source_range_json, "
            "provenance_json, created_at, updated_at) VALUES (?, ?, ?, 'video', 'upload', "
            "?, ?, ?, '{}', ?, '{}', ?, ?)",
            (
                asset_id,
                project["project_id"],
                owner_id,
                f"{asset_id}.mp4",
                f"media/{asset_id}.mp4",
                content_hash,
                json.dumps({"start": 0, "end": 1_000_000}),
                _now(),
                _now(),
            ),
        )
    return asset_id, content_hash


def _seed_job(
    database: Database,
    project: dict[str, Any],
    owner_id: str,
    *,
    job_id: str | None = None,
    status: str = "running",
) -> str:
    job_id = job_id or str(uuid.uuid4())
    with database.write() as connection:
        connection.execute(
            "INSERT INTO jobs(job_id, project_id, owner_id, type, status, input_revision, "
            "input_hash, created_at, updated_at) VALUES (?, ?, ?, 'analysis', ?, ?, ?, ?, ?)",
            (
                job_id,
                project["project_id"],
                owner_id,
                status,
                project["project_revision"],
                hashlib.sha256(b"job-input").hexdigest(),
                _now(),
                _now(),
            ),
        )
    return job_id


def _seed_artifact(
    database: Database,
    project: dict[str, Any],
    owner_id: str,
    job_id: str,
    *,
    artifact_id: str | None = None,
) -> str:
    artifact_id = artifact_id or str(uuid.uuid4())
    with database.write() as connection:
        connection.execute(
            "INSERT INTO artifacts(artifact_id, project_id, owner_id, job_id, kind, revision, "
            "storage_key, content_hash, size_bytes, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'preview', ?, ?, ?, 3, 'ready', ?, ?)",
            (
                artifact_id,
                project["project_id"],
                owner_id,
                job_id,
                project["project_revision"],
                f"artifacts/{artifact_id}.mp4",
                hashlib.sha256(b"mp4").hexdigest(),
                _now(),
                _now(),
            ),
        )
    return artifact_id


def _seed_document_and_cache(
    database: Database, project: dict[str, Any], owner_id: str,
) -> None:
    with database.write() as connection:
        connection.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, "
            "schema_version, payload_json, payload_hash, created_at, updated_at) "
            "VALUES (?, ?, 'conversation', 1, 1, '{}', ?, ?, ?)",
            (project["project_id"], owner_id, "0" * 64, _now(), _now()),
        )
        connection.execute(
            "INSERT INTO analysis_cache(project_id, owner_id, cache_key, analysis_type, "
            "input_json, input_hash, model_json, prompt_hash, skill_json, parameters_json, "
            "analyzer_version, result_schema_version, result_schema_json, result_json, "
            "result_hash, status, created_at, updated_at) "
            "VALUES (?, ?, ?, 'analysis', '{}', ?, '{}', ?, '{}', '{}', 'a', 'r', "
            "'{\"type\":\"object\"}', '{\"ready\":true}', ?, 'ready', ?, ?)",
            (
                project["project_id"], owner_id, uuid.uuid4().hex, "1" * 64,
                "2" * 64, "3" * 64, _now(), _now(),
            ),
        )


@pytest.fixture
def app(tmp_path: Path) -> Any:
    return create_app(
        web_dist=tmp_path / "absent-dist",
        data_dir=tmp_path / "data",
        secure_cookies=False,
    )


@pytest.fixture
def client(app: Any) -> Any:
    with _client(app) as value:
        yield value


def test_auth_real_flow_cookie_csrf_hashes_rotation_and_expiry(app: Any) -> None:
    with _client(app) as client:
        response = _register(client, "  Alice＠Example  ")
        assert response.json().keys() == {"user", "expires_at"}
        assert response.json()["user"]["username"] == "Alice@Example"
        cookies = response.headers.get_list("set-cookie")
        session_header = next(item for item in cookies if item.startswith(SESSION_COOKIE + "="))
        csrf_header = next(item for item in cookies if item.startswith(CSRF_COOKIE + "="))
        assert "HttpOnly" in session_header
        assert "HttpOnly" not in csrf_header
        for header in (session_header, csrf_header):
            assert "SameSite=strict" in header
            assert "Path=/" in header
            assert "Secure" not in header  # explicit local-development setting
        raw_session = client.cookies.get(SESSION_COOKIE)
        raw_csrf = client.cookies.get(CSRF_COOKIE)
        assert raw_session and raw_csrf

        with app.state.database.read() as connection:
            user = connection.execute("SELECT * FROM users").fetchone()
            session = connection.execute("SELECT * FROM sessions").fetchone()
        assert user["password_algorithm"] == "argon2id"
        assert user["password_hash"].startswith("$argon2id$")
        parameters = json.loads(user["password_params_json"])
        assert parameters == {
            "time_cost": 3,
            "memory_cost": 65536,
            "parallelism": 1,
            "hash_len": 32,
            "salt_len": 16,
            "argon2_version": 19,
        }
        assert PASSWORD not in json.dumps(dict(user))
        assert raw_session not in json.dumps(dict(session))
        assert raw_csrf not in json.dumps(dict(session))
        assert len(session["token_hash"]) == len(session["csrf_hash"]) == 64
        assert session["expires_at"] - session["created_at"] == 7 * 24 * 60 * 60
        assert app.state.database.path.read_bytes().find(PASSWORD.encode()) == -1
        assert app.state.database.path.read_bytes().find(raw_session.encode()) == -1
        assert app.state.database.path.read_bytes().find(raw_csrf.encode()) == -1

        assert client.get("/api/auth/me").status_code == 200
        assert client.post("/api/auth/logout", headers=ORIGIN_HEADERS).status_code == 403
        wrong_value = raw_csrf[:-1] + ("B" if raw_csrf[-1] != "B" else "C")
        wrong = {**ORIGIN_HEADERS, "X-CSRF-Token": wrong_value}
        assert client.post("/api/auth/logout", headers=wrong).status_code == 403

        # Login rotates the session and revokes the previous token.
        login = client.post(
            "/api/auth/login",
            json={"username": "alice@example", "password": PASSWORD},
            headers=ORIGIN_HEADERS,
        )
        assert login.status_code == 200, login.text
        rotated = client.cookies.get(SESSION_COOKIE)
        rotated_csrf = client.cookies.get(CSRF_COOKIE)
        assert rotated != raw_session
        assert rotated_csrf and rotated_csrf != raw_csrf
        assert app.state.auth_service.get_session(raw_session) is None
        assert app.state.auth_service.get_session(rotated) is not None
        # Matching old cookie/header values are still rejected after rotation:
        # the persisted hash binds CSRF to the *current* session.
        client.cookies.set(CSRF_COOKIE, raw_csrf)
        rebound = client.post(
            "/api/projects",
            json={"name": "must-not-save", "start_mode": "idea"},
            headers={**ORIGIN_HEADERS, "X-CSRF-Token": raw_csrf},
        )
        assert rebound.status_code == 403
        assert rebound.json()["code"] == "csrf_failed"
        client.cookies.set(CSRF_COOKIE, rotated_csrf)

        with app.state.database.write() as connection:
            connection.execute(
                "UPDATE sessions SET created_at = 0, expires_at = 1 WHERE session_id = "
                "(SELECT session_id FROM sessions WHERE revoked_at IS NULL)"
            )
        expired = client.get("/api/auth/me")
        assert expired.status_code == 401
        assert set(expired.json()) == {"code", "message", "retryable", "trace_id"}

        # Restore a fresh valid session, then logout revokes it and clears cookies.
        client.cookies.clear()
        assert client.post(
            "/api/auth/login",
            json={"username": "Alice@Example", "password": PASSWORD},
            headers=ORIGIN_HEADERS,
        ).status_code == 200
        latest = client.cookies.get(SESSION_COOKIE)
        latest_csrf = client.cookies.get(CSRF_COOKIE)
        logout_headers = _csrf(client)
        logout = client.post("/api/auth/logout", headers=logout_headers)
        assert logout.status_code == 204 and logout.content == b""
        assert app.state.auth_service.get_session(latest) is None
        # Retry after a lost first response: old cookies must be accepted only by
        # the logout path, and the response must clear them again.
        client.cookies.set(SESSION_COOKIE, latest)
        client.cookies.set(CSRF_COOKIE, latest_csrf)
        repeated = client.post("/api/auth/logout", headers=logout_headers)
        assert repeated.status_code == 204
        assert len(repeated.headers.get_list("set-cookie")) == 2
        assert client.get("/api/auth/me").status_code == 401


def test_auth_validation_secure_cookie_origin_and_failure_throttling(tmp_path: Path) -> None:
    secure_app = create_app(
        web_dist=tmp_path / "no-dist",
        data_dir=tmp_path / "secure-data",
        secure_cookies=True,
    )
    with _client(secure_app) as secure_client:
        response = _register(secure_client, "SecureUser")
        assert all(
            "Secure" in value for value in response.headers.get_list("set-cookie")
        )

    app = create_app(
        web_dist=tmp_path / "no-dist",
        data_dir=tmp_path / "throttle-data",
        secure_cookies=False,
    )
    with _client(app) as client:
        for password in ("short1", "onlyletterslong", "123456789012", "a" * 129):
            response = client.post(
                "/api/auth/register",
                json={"username": uuid.uuid4().hex, "password": password},
                headers=ORIGIN_HEADERS,
            )
            assert response.status_code == 422
        # The next public registration failure/success is throttled after 5 failures.
        assert client.post(
            "/api/auth/register",
            json={"username": "FifthFailure", "password": "stillbad"},
            headers=ORIGIN_HEADERS,
        ).status_code == 422
        throttled = client.post(
            "/api/auth/register",
            json={"username": "BlockedByFailures", "password": PASSWORD},
            headers=ORIGIN_HEADERS,
        )
        assert throttled.status_code == 429
        assert throttled.json()["code"] == "auth_throttled"

        # A different isolated app exercises login throttling without the register key.
    login_app = create_app(
        web_dist=tmp_path / "no-dist",
        data_dir=tmp_path / "login-data",
        secure_cookies=False,
    )
    with _client(login_app) as client:
        _register(client, "LoginUser")
        assert client.post(
            "/api/auth/login",
            json={"username": "LoginUser", "password": PASSWORD},
            headers={"Origin": "https://evil.example"},
        ).status_code == 403
        assert client.post(
            "/api/auth/login",
            json={"username": "LoginUser", "password": PASSWORD},
            headers={"Sec-Fetch-Site": "cross-site"},
        ).status_code == 403
        assert client.post(
            "/api/auth/login", json={"username": "LoginUser", "password": PASSWORD}
        ).status_code == 403
        unknown = client.post(
            "/api/auth/login",
            json={"username": "NoSuchUser", "password": "wrong-password-001"},
            headers=ORIGIN_HEADERS,
        )
        assert unknown.status_code == 401
        known_failure: dict[str, Any] | None = None
        for _ in range(5):
            wrong = client.post(
                "/api/auth/login",
                json={"username": "LoginUser", "password": "wrong-password-001"},
                headers=ORIGIN_HEADERS,
            )
            assert wrong.status_code == 401
            assert wrong.json()["code"] == "invalid_credentials"
            known_failure = wrong.json()
        assert known_failure is not None
        for field in ("code", "message", "retryable"):
            assert unknown.json()[field] == known_failure[field]
        assert client.post(
            "/api/auth/login",
            json={"username": "LoginUser", "password": PASSWORD},
            headers=ORIGIN_HEADERS,
        ).status_code == 429


def test_registration_unlimited_distinct_and_same_username_races(tmp_path: Path) -> None:
    # Since 2026-12-15 the user explicitly removed the fixed ten-account cap.
    # Ten existing accounts must not prevent additional distinct registrations.
    app = create_app(
        web_dist=tmp_path / "no-dist", data_dir=tmp_path / "capacity", secure_cookies=False
    )
    with _client(app) as setup:
        for index in range(10):
            _register(setup, f"user-{index}")
        barrier = threading.Barrier(2)

        def claim(username: str) -> int:
            # Independent TestClients -> independent request connections/threads.
            with _client(app) as racer:
                barrier.wait(timeout=10)
                return racer.post(
                    "/api/auth/register",
                    json={"username": username, "password": PASSWORD},
                    headers=ORIGIN_HEADERS,
                ).status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = list(executor.map(claim, ("next-A", "next-B")))
        assert statuses == [201, 201], statuses
        with app.state.database.read() as connection:
            assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 12

    race_app = create_app(
        web_dist=tmp_path / "no-dist", data_dir=tmp_path / "username", secure_cookies=False
    )
    with _client(race_app) as setup:
        barrier = threading.Barrier(2)

        def same_name(name: str) -> int:
            with _client(race_app) as racer:
                barrier.wait(timeout=10)
                return racer.post(
                    "/api/auth/register",
                    json={"username": name, "password": PASSWORD},
                    headers=ORIGIN_HEADERS,
                ).status_code

        with ThreadPoolExecutor(max_workers=2) as executor:
            statuses = list(executor.map(same_name, ("SameＮame", "samename")))
        assert sorted(statuses) == [201, 409], statuses
        with race_app.state.database.read() as connection:
            assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1


def test_project_crud_both_entry_points_idempotency_cas_and_restart(tmp_path: Path) -> None:
    data_dir = tmp_path / "projects"
    first_app = create_app(
        web_dist=tmp_path / "no-dist", data_dir=data_dir, secure_cookies=False
    )
    with _client(first_app) as client:
        _register(client, "ProjectOwner")
        idea = _create(client, "同名项目", "idea", "double-click-1").json()
        assets = _create(client, "同名项目", "assets", "double-click-2").json()
        assert idea["project_id"] != assets["project_id"]
        assert idea["active_stage"] == "planning"
        assert assets["active_stage"] == "assets"
        assert idea["project_revision"] == assets["project_revision"] == 1

        replay = client.post(
            "/api/projects",
            json={"name": "同名项目", "start_mode": "idea", "idempotency_key": "double-click-1"},
            headers=_csrf(client),
        )
        assert replay.status_code == 200
        assert replay.json()["project_id"] == idea["project_id"]
        conflict = client.post(
            "/api/projects",
            json={"name": "不同请求", "start_mode": "idea", "idempotency_key": "double-click-1"},
            headers=_csrf(client),
        )
        assert conflict.status_code == 409
        assert conflict.json()["code"] == "idempotency_conflict"

        patched = client.patch(
            f"/api/projects/{idea['project_id']}",
            json={"name": "改名后的项目", "active_stage": "editing", "expected_revision": 1},
            headers=_csrf(client),
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["project_revision"] == 2
        stale = client.patch(
            f"/api/projects/{idea['project_id']}",
            json={"name": "陈旧覆盖", "expected_revision": 1},
            headers=_csrf(client),
        )
        assert stale.status_code == 409
        assert stale.json()["current_revision"] == 2
        assert client.patch(
            f"/api/projects/{idea['project_id']}",
            json={"name": "x", "expected_revision": 2, "owner_id": "untrusted"},
            headers=_csrf(client),
        ).status_code == 422
        assert client.patch(
            f"/api/projects/{idea['project_id']}",
            json={"expected_revision": 2},
            headers=_csrf(client),
        ).status_code == 422
        assert len(client.get("/api/projects").json()["projects"]) == 2
        saved_idea = client.get(f"/api/projects/{idea['project_id']}").json()

    # Actual new app/lifespan against the same isolated SQLite path.
    second_app = create_app(
        web_dist=tmp_path / "no-dist", data_dir=data_dir, secure_cookies=False
    )
    with _client(second_app) as reopened:
        login = reopened.post(
            "/api/auth/login",
            json={"username": "ProjectOwner", "password": PASSWORD},
            headers=ORIGIN_HEADERS,
        )
        assert login.status_code == 200
        restored = reopened.get(f"/api/projects/{idea['project_id']}")
        assert restored.status_code == 200
        assert restored.json() == saved_idea
        assert restored.json()["name"] == "改名后的项目"
        assert restored.json()["active_stage"] == "editing"
        with second_app.state.database.read() as connection:
            row = connection.execute(
                "SELECT * FROM projects WHERE project_id = ?", (idea["project_id"],)
            ).fetchone()
        state = json.loads(row["state_json"])
        for field in (
            "name",
            "active_stage",
            "project_revision",
            "status",
            "schema_version",
            "updated_at",
        ):
            assert state[field] == row[field]


def test_project_ownership_delete_isolation_and_active_job_coordination(app: Any) -> None:
    with _client(app) as alice:
        _register(alice, "Alice")
        owner_a = _owner_id(alice)
        first = _create(alice, "A-first").json()
        second = _create(alice, "A-second").json()
        asset_id, _ = _seed_asset(app.state.database, first, owner_a)
        job_id = _seed_job(app.state.database, first, owner_a, status="running")
        artifact_id = _seed_artifact(app.state.database, first, owner_a, job_id)
        _seed_document_and_cache(app.state.database, first, owner_a)
        second_asset = _seed_asset(app.state.database, second, owner_a)[0]
        second_job = _seed_job(app.state.database, second, owner_a, status="succeeded")
        _seed_artifact(app.state.database, second, owner_a, second_job)
        _seed_document_and_cache(app.state.database, second, owner_a)
        unknown = str(uuid.uuid4())
        with _client(app) as bob:
            _register(bob, "Bob")
            bob_project = _create(bob, "B-project").json()
            owner_b = _owner_id(bob)
            other = bob.get(f"/api/projects/{first['project_id']}")
            missing = bob.get(f"/api/projects/{unknown}")
            assert other.status_code == missing.status_code == 404
            for value in ("code", "message", "retryable"):
                assert other.json()[value] == missing.json()[value]
            assert other.json()["trace_id"] != missing.json()["trace_id"]
            assert bob.patch(
                f"/api/projects/{first['project_id']}",
                json={"name": "stolen", "expected_revision": 1},
                headers=_csrf(bob),
            ).status_code == 404
            assert bob.delete(
                f"/api/projects/{first['project_id']}?expected_revision=1",
                headers=_csrf(bob),
            ).status_code == 404

            resources = app.state.resource_service
            assert resources.get_asset(owner_a, first["project_id"], asset_id)["asset_id"] == asset_id
            assert resources.get_job(owner_a, first["project_id"], job_id)["job_id"] == job_id
            assert resources.get_artifact(owner_a, first["project_id"], artifact_id)["artifact_id"] == artifact_id
            for method, resource_id in (
                (resources.get_asset, asset_id),
                (resources.get_job, job_id),
                (resources.get_artifact, artifact_id),
            ):
                # Other owner, same-owner wrong project, and unknown ID all fail closed.
                with pytest.raises(ResourceNotFound):
                    method(owner_b, first["project_id"], resource_id)
                with pytest.raises(ResourceNotFound):
                    method(owner_a, second["project_id"], resource_id)
                with pytest.raises(ResourceNotFound):
                    method(owner_b, bob_project["project_id"], resource_id)

            # Composite FK rejects even direct malicious owner/project mixing.
            with pytest.raises(sqlite3.IntegrityError):
                with app.state.database.write() as connection:
                    connection.execute(
                        "INSERT INTO assets(asset_id, project_id, owner_id, media_type, origin, "
                        "display_name, storage_key, content_hash, probe_json, source_range_json, "
                        "provenance_json, created_at, updated_at) VALUES (?, ?, ?, 'video', 'upload', "
                        "'bad', ?, ?, '{}', '{}', '{}', ?, ?)",
                        (
                            str(uuid.uuid4()),
                            first["project_id"],
                            owner_b,
                            f"media/{uuid.uuid4().hex}",
                            "0" * 64,
                            _now(),
                            _now(),
                        ),
                    )

        # Future HTTP endpoints remain absent; service-level checks above are not
        # misrepresented as DU-03 media/Job/download API acceptance.
        assert alice.get(f"/api/assets/{asset_id}/media").status_code == 404
        assert alice.get(f"/api/jobs/{job_id}").status_code == 404
        assert alice.get(f"/api/artifacts/{artifact_id}/download").status_code == 404

        marker = app.state.settings.data_dir / "original-media-do-not-delete.bin"
        marker.write_bytes(b"original")
        accepted = alice.delete(
            f"/api/projects/{first['project_id']}?expected_revision=1", headers=_csrf(alice)
        )
        assert accepted.status_code == 202, accepted.text
        assert accepted.json()["status"] == "deleting"
        assert accepted.json()["project_revision"] == 2
        assert marker.read_bytes() == b"original"
        with app.state.database.read() as connection:
            job = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            other = connection.execute(
                "SELECT * FROM projects WHERE project_id = ?", (second["project_id"],)
            ).fetchone()
        assert job["status"] == "running" and job["cancel_requested"] == 1
        assert other["status"] == "active" and other["project_revision"] == 1
        assert alice.delete(
            f"/api/projects/{first['project_id']}?expected_revision=1", headers=_csrf(alice)
        ).status_code == 409

        # Simulate DU-03's future real worker recording cancellation, then allow
        # final deletion.  This does not claim a real worker stop was performed.
        with app.state.database.write() as connection:
            connection.execute("UPDATE jobs SET status = 'cancelled' WHERE job_id = ?", (job_id,))
        deleted = alice.delete(
            f"/api/projects/{first['project_id']}?expected_revision=2", headers=_csrf(alice)
        )
        assert deleted.status_code == 204
        assert alice.get(f"/api/projects/{first['project_id']}").status_code == 404
        remaining = alice.get(f"/api/projects/{second['project_id']}")
        assert remaining.status_code == 200 and remaining.json()["name"] == "A-second"
        with app.state.database.read() as connection:
            tombstone = connection.execute(
                "SELECT * FROM projects WHERE project_id = ?", (first["project_id"],)
            ).fetchone()
        assert tombstone["status"] == "deleted"
        assert json.loads(tombstone["state_json"])["status"] == "deleted"
        with app.state.database.read() as connection:
            for table in ("assets", "jobs", "artifacts", "project_documents", "analysis_cache"):
                assert connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE project_id = ?",
                    (first["project_id"],),
                ).fetchone()[0] == 0, table
                assert connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE project_id = ?",
                    (second["project_id"],),
                ).fetchone()[0] == 1, table

        # Inject a failure after earlier DELETE statements have run. Everything,
        # including the tombstone transition, must roll back as one transaction.
        rollback = _create(alice, "delete-rollback").json()
        _seed_asset(app.state.database, rollback, owner_a)
        rollback_job = _seed_job(app.state.database, rollback, owner_a, status="succeeded")
        _seed_artifact(app.state.database, rollback, owner_a, rollback_job)
        _seed_document_and_cache(app.state.database, rollback, owner_a)
        with app.state.database.write() as connection:
            connection.execute(
                "CREATE TRIGGER reject_document_delete BEFORE DELETE ON project_documents "
                "BEGIN SELECT RAISE(ABORT, 'injected delete failure'); END"
            )
        try:
            with pytest.raises(sqlite3.IntegrityError, match="injected delete failure"):
                app.state.project_service.delete(
                    owner_a, rollback["project_id"], expected_revision=1,
                )
        finally:
            with app.state.database.write() as connection:
                connection.execute("DROP TRIGGER reject_document_delete")
        with app.state.database.read() as connection:
            assert connection.execute(
                "SELECT status FROM projects WHERE project_id = ?", (rollback["project_id"],),
            ).fetchone()[0] == "active"
            for table in ("assets", "jobs", "artifacts", "project_documents", "analysis_cache"):
                assert connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE project_id = ?",
                    (rollback["project_id"],),
                ).fetchone()[0] == 1, table


def test_analysis_cache_complete_key_hit_isolation_invalidation_and_schema(app: Any) -> None:
    with _client(app) as client:
        _register(client, "CacheUser")
        owner = _owner_id(client)
        project_a = _create(client, "Cache-A").json()
        project_b = _create(client, "Cache-B").json()
        media_path = app.state.settings.data_dir / "hash-me.bin"
        payload = bytes(range(256)) * 10000
        media_path.write_bytes(payload)
        assert hash_file(media_path, chunk_size=997) == hash_stream(
            io.BytesIO(payload), chunk_size=331
        ) == hashlib.sha256(payload).hexdigest()

        asset_a, hash_a = _seed_asset(app.state.database, project_a, owner, content=payload)
        asset_b, hash_b = _seed_asset(app.state.database, project_b, owner, content=payload)
        assert hash_a == hash_b

        def material(asset_id: str, content_hash: str = hash_a, **overrides: Any) -> dict[str, Any]:
            values: dict[str, Any] = {
                "analysis_type": "media-assessment",
                "media": [
                    {
                        "asset_id": asset_id,
                        "content_hash": content_hash,
                        "selected_streams": [{"type": "video", "index": 0}],
                        "source_range": {"start": 0, "end": 1_000_000},
                    }
                ],
                "model": {"id": "qwen-vl", "revision": "2026-12"},
                "prompt": "完整提示词：分析每一个镜头，不能截断或替换。",
                "skill": {"id": "campus", "version": "v3", "snapshot": {"must": ["真实素材"]}},
                "parameters": {"target_duration": 30, "threshold": 0.25},
                "analyzer_version": "analyzer-1.0.0",
                "result_schema_version": "assessment-v1",
                "target": {"language": "zh-CN"},
            }
            values.update(overrides)
            return build_cache_material(**values)

        base = material(asset_a)
        key = build_analysis_cache_key(**{
            "analysis_type": "media-assessment",
            "media": base["media"],
            "model": {"id": "qwen-vl", "revision": "2026-12"},
            "prompt": "完整提示词：分析每一个镜头，不能截断或替换。",
            "skill": {"id": "campus", "version": "v3", "snapshot_sha256": base["skill"]["snapshot_sha256"]},
            "parameters": {"target_duration": 30, "threshold": 0.25},
            "analyzer_version": "analyzer-1.0.0",
            "result_schema_version": "assessment-v1",
            "target": {"language": "zh-CN"},
        })
        from server.cache import cache_key_from_material

        assert key == cache_key_from_material(base)
        assert len(key) == 64
        variants = [
            material(asset_a, content_hash="0" * 64),
            material(asset_a, model={"id": "qwen-vl", "revision": "different"}),
            material(asset_a, prompt="完整提示词发生变化"),
            material(asset_a, skill={"id": "campus", "version": "v4", "snapshot": {"must": ["真实素材"]}}),
            material(asset_a, parameters={"target_duration": 31, "threshold": 0.25}),
            material(asset_a, analyzer_version="analyzer-2.0.0"),
            material(asset_a, result_schema_version="assessment-v2"),
            material(asset_a, media=[{
                **base["media"][0], "selected_streams": [{"type": "video", "index": 1}]
            }]),
            material(asset_a, media=[{
                **base["media"][0], "source_range": {"start": 1, "end": 1_000_000}
            }]),
        ]
        assert len({cache_key_from_material(item) for item in [base, *variants]}) == 10
        reversed_media = [base["media"][0], {**base["media"][0], "asset_id": "second", "content_hash": "1" * 64}]
        ordered = build_cache_material(
            analysis_type="media-assessment",
            media=reversed_media,
            model="qwen-vl",
            prompt="p",
            skill={"id": "s", "version": "1", "snapshot": {}},
            parameters={},
            analyzer_version="a",
            result_schema_version="r",
        )
        swapped = dict(ordered)
        swapped["media"] = list(reversed(ordered["media"]))
        assert cache_key_from_material(ordered) != cache_key_from_material(swapped)

        cache = AnalysisCacheService(app.state.database)
        schema = {
            "type": "object",
            "properties": {"segments": {"type": "array", "items": {"type": "integer"}}},
            "required": ["segments"],
            "additionalProperties": False,
        }
        assert cache.lookup_ready(owner_id=owner, project_id=project_a["project_id"], material=base) is None
        stored_key = cache.store_ready(
            owner_id=owner, project_id=project_a["project_id"], material=base,
            result={"segments": [1, 2]}, result_schema=schema,
        )
        assert stored_key == key
        hit = cache.lookup_ready(owner_id=owner, project_id=project_a["project_id"], material=base)
        assert hit and hit["result"] == {"segments": [1, 2]}
        # Project rename/navigation are unrelated to analysis semantics.
        assert client.patch(
            f"/api/projects/{project_a['project_id']}",
            json={"name": "Cache-renamed", "active_stage": "editing", "expected_revision": 1},
            headers=_csrf(client),
        ).status_code == 200
        assert cache.lookup_ready(owner_id=owner, project_id=project_a["project_id"], material=base)

        # Same content key in another project is a distinct, initially absent row.
        material_b = material(asset_b)
        assert cache_key_from_material(material_b) == key
        assert cache.lookup_ready(owner_id=owner, project_id=project_b["project_id"], material=material_b) is None
        cache.store_ready(
            owner_id=owner, project_id=project_b["project_id"], material=material_b,
            result={"segments": [9]}, result_schema=schema,
        )
        with app.state.database.read() as connection:
            rows = connection.execute("SELECT * FROM analysis_cache ORDER BY project_id").fetchall()
        assert len(rows) == 2
        assert {row["cache_key"] for row in rows} == {key}
        assert {row["project_id"] for row in rows} == {project_a["project_id"], project_b["project_id"]}

        # Replacing current media content both changes the key and makes old rows miss.
        replacement_hash = hashlib.sha256(b"replacement").hexdigest()
        with app.state.database.write() as connection:
            connection.execute("UPDATE assets SET content_hash = ? WHERE asset_id = ?", (replacement_hash, asset_a))
        assert cache.lookup_ready(owner_id=owner, project_id=project_a["project_id"], material=base) is None
        replacement = material(asset_a, content_hash=replacement_hash)
        assert cache_key_from_material(replacement) != key
        cache.store_ready(
            owner_id=owner, project_id=project_a["project_id"], material=replacement,
            result={"segments": [3]}, result_schema=schema,
        )
        assert cache.lookup_ready(owner_id=owner, project_id=project_a["project_id"], material=replacement)

        invalid_material = material(asset_b, prompt="NaN must not enter persistent JSON")
        with pytest.raises(ValueError):
            cache.store_ready(
                owner_id=owner, project_id=project_b["project_id"], material=invalid_material,
                result={"segments": [float("nan")]}, result_schema=schema,
            )
        with pytest.raises(ValidationError):
            cache.store_ready(
                owner_id=owner, project_id=project_b["project_id"], material=invalid_material,
                result={"segments": ["not-an-integer"]}, result_schema=schema,
            )
        with pytest.raises(SchemaError):
            cache.store_ready(
                owner_id=owner, project_id=project_b["project_id"], material=invalid_material,
                result={"segments": []}, result_schema={"type": "not-a-schema-type"},
            )
        # Corrupt a ready result without relaxing any test assertion: lookup must miss.
        with app.state.database.write() as connection:
            connection.execute(
                "UPDATE analysis_cache SET result_json = ?, result_hash = ? "
                "WHERE project_id = ? AND cache_key = ?",
                ('{"segments":["bad"]}', "0" * 64, project_b["project_id"], key),
            )
        assert cache.lookup_ready(owner_id=owner, project_id=project_b["project_id"], material=material_b) is None


def test_analysis_cache_nonascii_material_and_result_repeatedly_hit(app: Any) -> None:
    with _client(app) as client:
        _register(client, "LocalizedCacheUser")
        owner = _owner_id(client)
        project = _create(client, "中文缓存").json()
        asset_id, content_hash = _seed_asset(
            app.state.database, project, owner, content=b"localized-cache",
        )
        material = build_cache_material(
            analysis_type="media-assessment",
            media=[{
                "asset_id": asset_id,
                "content_hash": content_hash,
                "selected_streams": [{"type": "video", "index": 0}],
                "source_range": {"start": 0, "end": 1_000_000},
            }],
            model={"id": "qwen-vl", "revision": "2026-12"},
            prompt="完整提示词：分析每一个镜头。",
            skill={"id": "campus", "version": "v3", "snapshot": {"must": ["真实素材"]}},
            parameters={"target_duration": 30},
            analyzer_version="analyzer-1.0.0",
            result_schema_version="assessment-v1",
            target={"language": "zh-CN", "note": "中文目标"},
        )
        schema = {
            "type": "object",
            "properties": {"理由": {"type": "string"}},
            "required": ["理由"],
            "additionalProperties": False,
        }
        result = {"理由": "画面过暗，建议提亮"}
        cache = AnalysisCacheService(app.state.database)
        key = cache.store_ready(
            owner_id=owner, project_id=project["project_id"], material=material,
            result=result, result_schema=schema,
        )

        # ensure_ascii=False intentionally persists readable Chinese. Both input
        # and result comparisons must nevertheless hit on every reopen.
        with app.state.database.read() as connection:
            row = connection.execute(
                "SELECT input_json, result_json FROM analysis_cache WHERE cache_key = ?",
                (key,),
            ).fetchone()
        assert "中文目标" in row["input_json"]
        assert "画面过暗" in row["result_json"]
        for _ in range(2):
            hit = cache.lookup_ready(
                owner_id=owner, project_id=project["project_id"], material=material,
            )
            assert hit and hit["cache_key"] == key and hit["result"] == result


def test_import_openapi_has_no_database_side_effect(tmp_path: Path) -> None:
    data_dir = tmp_path / "must-not-exist"
    environment = os.environ.copy()
    environment["AICLIP_DATA_DIR"] = str(data_dir)
    environment["AICLIP_SECURE_COOKIES"] = "0"
    root = Path(__file__).resolve().parents[2]
    code = "import server.app; assert server.app.app.openapi()['info']['version'] == '3.0.0-du11'"
    subprocess.run(
        [sys.executable, "-c", code], cwd=root, env=environment, check=True, timeout=30
    )
    assert not data_dir.exists(), "import/OpenAPI must not create the production data directory"


def test_migration_checksum_future_version_partial_rollback_and_backup_failure(tmp_path: Path) -> None:
    settings = Settings.from_env(data_dir=tmp_path / "new", secure_cookies=False)
    database = Database(settings)
    database.initialize()
    with database.read() as connection:
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        migrations = connection.execute(
            "SELECT * FROM schema_migrations ORDER BY version"
        ).fetchall()
        assert int(connection.execute("PRAGMA user_version").fetchone()[0]) == SCHEMA_VERSION
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert EXPECTED_TABLES <= tables
    assert [row["version"] for row in migrations] == [1, 2]
    assert [row["checksum"] for row in migrations] == [
        MIGRATIONS[1].checksum, MIGRATIONS[2].checksum,
    ]
    database.initialize()  # restart/idempotent validation

    # Inject invalid DDL after users would have been created.  Transactional DDL
    # must leave no half registry/users, then the same path must recover.
    failing_settings = Settings.from_env(data_dir=tmp_path / "partial", secure_cookies=False)
    failing = Database(failing_settings)
    original = MIGRATIONS[1]
    statements = list(original.statements)
    statements[3] = "CREATE TABLE sessions ("
    broken = Migration(version=1, statements=tuple(statements))
    MIGRATIONS[1] = broken
    try:
        with pytest.raises(MigrationError):
            failing.initialize()
    finally:
        MIGRATIONS[1] = original
    with sqlite3.connect(failing.path) as connection:
        names = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        assert int(connection.execute("PRAGMA user_version").fetchone()[0]) == 0
    assert not names, f"partial migration leaked tables: {names}"
    failing.initialize()
    with failing.read() as connection:
        assert [row[0] for row in connection.execute(
            "SELECT version FROM schema_migrations ORDER BY version"
        )] == [1, 2]

    # Existing registry-only v0 gives us a real pre-migration object to back up.
    backup_settings = Settings.from_env(data_dir=tmp_path / "backup", secure_cookies=False)
    backup_settings.data_dir.mkdir(parents=True)
    with sqlite3.connect(backup_settings.database_path) as connection:
        connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, checksum TEXT NOT NULL, "
            "applied_at TEXT NOT NULL, app_build TEXT NOT NULL)"
        )
    backup_db = Database(backup_settings)
    real_backup = Database._backup_locked

    def fail_backup(self: Database, source: sqlite3.Connection, *, target_version: int) -> Path:
        raise MigrationError("injected backup failure")

    Database._backup_locked = fail_backup  # type: ignore[method-assign]
    try:
        with pytest.raises(MigrationError, match="injected backup failure"):
            backup_db.initialize()
    finally:
        Database._backup_locked = real_backup  # type: ignore[method-assign]
    with sqlite3.connect(backup_db.path) as connection:
        assert int(connection.execute("PRAGMA user_version").fetchone()[0]) == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE name='users'"
        ).fetchone()[0] == 0
    backup_db.initialize()
    backups = list(io_path(backup_settings.backups_dir, force_extended=True).glob("*.sqlite3"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert int(connection.execute("PRAGMA user_version").fetchone()[0]) == 0

    future_settings = Settings.from_env(data_dir=tmp_path / "future", secure_cookies=False)
    future_settings.data_dir.mkdir(parents=True)
    with sqlite3.connect(future_settings.database_path) as connection:
        connection.execute(
            "CREATE TABLE schema_migrations(version INTEGER PRIMARY KEY, checksum TEXT NOT NULL, "
            "applied_at TEXT NOT NULL, app_build TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO schema_migrations VALUES (99, 'future', 'now', 'future-build')"
        )
        connection.execute("PRAGMA user_version = 99")
    before = future_settings.database_path.read_bytes()
    with pytest.raises(MigrationError):
        Database(future_settings).initialize()
    assert future_settings.database_path.read_bytes() == before
    assert not future_settings.backups_dir.exists()

    # A historical checksum is immutable and checked before enabling WAL/writes.
    checksum_settings = Settings.from_env(data_dir=tmp_path / "checksum", secure_cookies=False)
    checksum_db = Database(checksum_settings)
    checksum_db.initialize()
    with sqlite3.connect(checksum_db.path) as connection:
        connection.execute("UPDATE schema_migrations SET checksum = 'tampered'")
        connection.commit()
        connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    before = checksum_db.path.read_bytes()
    with pytest.raises(MigrationError, match="checksum"):
        Database(checksum_settings).initialize()
    assert checksum_db.path.read_bytes() == before


def test_consistent_backup_atomic_write_and_immutable_publication(tmp_path: Path) -> None:
    settings = Settings.from_env(data_dir=tmp_path / "data", secure_cookies=False)
    database = Database(settings)
    database.initialize()
    now = _now()
    with database.write() as connection:
        connection.execute(
            "INSERT INTO users(user_id, username, username_normalized, password_hash, "
            "password_algorithm, password_params_json, created_at, updated_at) "
            "VALUES ('u1', 'Backup', 'backup', '$argon2id$test', 'argon2id', '{}', ?, ?)",
            (now, now),
        )
    backup = io_path(database.create_backup())
    with sqlite3.connect(backup) as connection:
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"

    target = tmp_path / "atomic.json"
    atomic_write_bytes(target, b'{"revision":1}')
    original_replace = os.replace

    def fail_replace(source: str | Path, destination: str | Path) -> None:
        if Path(destination) == target:
            raise OSError("injected atomic replace failure")
        original_replace(source, destination)

    os.replace = fail_replace  # type: ignore[assignment]
    try:
        with pytest.raises(OSError, match="injected"):
            atomic_write_bytes(target, b'{"revision":2}')
    finally:
        os.replace = original_replace  # type: ignore[assignment]
    assert target.read_bytes() == b'{"revision":1}'
    assert not list(tmp_path.glob(".atomic.json.tmp-*"))

    store = AtomicFileStore(tmp_path / "store")
    payload = b"immutable artifact"

    class BrokenStream(io.BytesIO):
        def read(self, size: int = -1) -> bytes:
            raise OSError("injected stream interruption")

    with pytest.raises(OSError, match="stream interruption"):
        store.publish(
            "project/a.mp4", BrokenStream(payload),
            expected_sha256=hashlib.sha256(payload).hexdigest(), expected_size=len(payload),
        )
    assert not store.resolve("project/a.mp4").exists()
    published, created = store.publish(
        "project/a.mp4", io.BytesIO(payload),
        expected_sha256=hashlib.sha256(payload).hexdigest(), expected_size=len(payload),
    )
    assert created and published.read_bytes() == payload
    same, created_again = store.publish(
        "project/a.mp4", io.BytesIO(payload),
        expected_sha256=hashlib.sha256(payload).hexdigest(), expected_size=len(payload),
    )
    assert not created_again and same.read_bytes() == payload
    for unsafe in ("../outside", "/absolute", "project/../../outside", "C:/drive", "project\\x"):
        with pytest.raises(ValueError):
            store.resolve(unsafe)
    assert not list((tmp_path / "store").rglob("*.pending-*"))


def test_openapi_exposes_du06_routes_and_unknown_api_error_shape(app: Any) -> None:
    schema = app.openapi()
    assert schema["info"]["version"] == "3.0.0-du11"
    expected = {
        "/api/health",
        "/api/meta",
        "/api/auth/register",
        "/api/auth/login",
        "/api/auth/logout",
        "/api/auth/me",
        "/api/projects",
        "/api/projects/{project_id}",
        "/api/projects/{project_id}/assets",
        "/api/projects/{project_id}/assets/{asset_id}/media",
        "/api/projects/{project_id}/workspace",
        "/api/projects/{project_id}/timeline",
        "/api/projects/{project_id}/timeline/history",
        "/api/projects/{project_id}/commands",
        "/api/projects/{project_id}/command-previews",
        "/api/projects/{project_id}/preview-jobs",
        "/api/effects",
        "/api/projects/{project_id}/agent-tasks",
        "/api/projects/{project_id}/authorizations",
        "/api/projects/{project_id}/normalization-authorizations",
        "/api/projects/{project_id}/normalization-scope-previews",
        "/api/projects/{project_id}/export-jobs",
        "/api/projects/{project_id}/subtitle-recovery-jobs",
        # DU-09 extends the cumulative contract. Keep this a closed route set
        # so missing legacy endpoints and unexpected API additions still fail.
        "/api/projects/{project_id}/plans",
        "/api/projects/{project_id}/plan-commands",
        "/api/projects/{project_id}/shot-matches",
        "/api/projects/{project_id}/match-commands",
        "/api/projects/{project_id}/match-render",
        "/api/projects/{project_id}/assessment-jobs",
        "/api/projects/{project_id}/plan-approvals",
        "/api/projects/{project_id}/jobs",
        "/api/projects/{project_id}/jobs/{job_id}",
        "/api/projects/{project_id}/jobs/{job_id}/cancel",
        "/api/projects/{project_id}/jobs/{job_id}/retry",
        "/api/projects/{project_id}/artifacts",
        "/api/projects/{project_id}/artifacts/{artifact_id}/download",
        # DU-11 controlled generation is an explicit additive closed-route set.
        "/api/generation/providers",
        "/api/projects/{project_id}/generation",
        "/api/projects/{project_id}/generation/policy",
        "/api/projects/{project_id}/generation/suggestion-jobs",
        "/api/projects/{project_id}/generation/requests",
        "/api/projects/{project_id}/generation/requests/{request_id}/authorize",
        "/api/projects/{project_id}/generation/requests/{request_id}/reconcile",
        "/api/projects/{project_id}/generation/requests/{request_id}/cancel",
        "/api/projects/{project_id}/generation/requests/{request_id}/discard",
        "/api/projects/{project_id}/generation/requests/{request_id}/adopt",
    }
    assert set(schema["paths"]) == expected
    planning = schema["paths"]["/api/projects/{project_id}/plans"]
    commands = schema["paths"]["/api/projects/{project_id}/plan-commands"]
    assert set(planning) == {"get"}
    assert set(commands) == {"post"}
    assert planning["get"]["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/PlanningResponse",
    }
    assert commands["post"]["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/PlanCommand",
    }
    assert commands["post"]["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/PlanningCommandResponse",
    }
    assert commands["post"]["responses"]["409"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/PlanningConflictResponse",
    }
    assert {"401", "403", "404", "409", "422", "429"} <= set(commands["post"]["responses"])
    with _client(app) as client:
        unknown = client.get("/api/not-implemented")
        assert unknown.status_code == 404
        assert unknown.json()["code"] == unknown.json()["error"] == "api_not_found"
        assert unknown.json()["retryable"] is False
        assert unknown.json()["trace_id"]
        unauthorized = client.get("/api/projects")
        assert unauthorized.status_code == 401
        assert unauthorized.json()["code"] == "authentication_required"
        malformed = client.post(
            "/api/projects",
            content="{not-json",
            headers={**ORIGIN_HEADERS, "Content-Type": "application/json"},
        )
        # FastAPI parses malformed JSON before dependencies; no project write occurs.
        assert malformed.status_code == 422
        assert malformed.json()["code"] == "validation_failed"
        assert set(malformed.json()) == {"code", "message", "retryable", "trace_id"}


@pytest.mark.parametrize("built", [False, True])
def test_bare_and_unknown_api_never_fall_back_to_spa(
    tmp_path: Path, built: bool,
) -> None:
    dist = tmp_path / "dist"
    if built:
        dist.mkdir()
        (dist / "index.html").write_text("<html>SPA</html>", encoding="utf-8")
    app = create_app(
        web_dist=dist,
        data_dir=tmp_path / "private-data",
        secure_cookies=False,
    )
    with _client(app) as client:
        for path in ("/api", "/api/", "/api/not-implemented"):
            for method in ("GET", "POST"):
                response = client.request(method, path, follow_redirects=False)
                assert response.status_code == 404, (built, method, path, response.text)
                assert response.headers["content-type"].startswith("application/json")
                assert response.json()["code"] == response.json()["error"] == "api_not_found"
                assert "text/html" not in response.headers["content-type"]
