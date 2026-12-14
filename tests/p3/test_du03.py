"""DU-03 schema migration and real media/API tests.

The first slice proves that existing DU-02 v1 data survives the v2 upgrade.
No model/provider call is made by these tests.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from server.config import Settings
from server.database import (
    EXPECTED_TABLES,
    MIGRATIONS,
    SCHEMA_VERSION,
    Database,
    Migration,
    MigrationError,
)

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
            "SELECT asset_id, content_hash, size_bytes, mime_type FROM assets"
        ).fetchone()
        assert tuple(asset) == ("a1", HASH_A, None, None)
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
    backups = list(settings.backups_dir.glob("pre-v2-*.sqlite3"))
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
