"""SQLite persistence and transactional schema migrations for DU-02.

Only Python's :mod:`sqlite3` is used.  Every request gets a short-lived
connection; no Python object lock is treated as a cross-process consistency
mechanism.  Writes use ``BEGIN IMMEDIATE`` where uniqueness, quotas or CAS must
be atomic.
"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Sequence

from server.config import Settings

SCHEMA_VERSION = 1
APP_BUILD = "3.0.0-du02"


class MigrationError(RuntimeError):
    """The database cannot be safely opened/upgraded without manual recovery."""


# Keep statements separate instead of sqlite3.executescript(), whose implicit
# COMMIT would break all-or-nothing DDL.  Checksums cover this exact ordered list.
_V1_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE schema_migrations (
        version INTEGER PRIMARY KEY,
        checksum TEXT NOT NULL,
        applied_at TEXT NOT NULL,
        app_build TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE users (
        user_id TEXT PRIMARY KEY,
        username TEXT NOT NULL,
        username_normalized TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        password_algorithm TEXT NOT NULL CHECK (password_algorithm = 'argon2id'),
        password_params_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE sessions (
        session_id TEXT PRIMARY KEY,
        token_hash TEXT NOT NULL UNIQUE,
        csrf_hash TEXT NOT NULL,
        user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
        created_at INTEGER NOT NULL,
        expires_at INTEGER NOT NULL,
        revoked_at INTEGER,
        CHECK (expires_at > created_at)
    )
    """,
    "CREATE INDEX sessions_user_idx ON sessions(user_id)",
    "CREATE INDEX sessions_expiry_idx ON sessions(expires_at, revoked_at)",
    """
    CREATE TABLE projects (
        project_id TEXT PRIMARY KEY,
        owner_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
        name TEXT NOT NULL,
        start_mode TEXT NOT NULL CHECK (start_mode IN ('idea', 'assets')),
        status TEXT NOT NULL CHECK (status IN ('active', 'deleting', 'deleted')),
        active_stage TEXT NOT NULL CHECK (
            active_stage IN ('planning', 'assets', 'editing', 'delivery')
        ),
        project_revision INTEGER NOT NULL CHECK (project_revision >= 1),
        schema_version INTEGER NOT NULL CHECK (schema_version >= 1),
        state_json TEXT NOT NULL CHECK (json_valid(state_json)),
        idempotency_key TEXT,
        create_request_hash TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (project_id, owner_id),
        UNIQUE (owner_id, idempotency_key)
    )
    """,
    "CREATE INDEX projects_owner_idx ON projects(owner_id, status, created_at)",
    """
    CREATE TABLE project_documents (
        project_id TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK (revision >= 1),
        schema_version INTEGER NOT NULL CHECK (schema_version >= 1),
        payload_json TEXT NOT NULL CHECK (json_valid(payload_json)),
        payload_hash TEXT NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (project_id, kind, revision),
        FOREIGN KEY (project_id, owner_id)
            REFERENCES projects(project_id, owner_id) ON DELETE CASCADE
    )
    """,
    """
    CREATE TABLE assets (
        asset_id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        media_type TEXT NOT NULL CHECK (media_type IN ('video', 'audio', 'image')),
        origin TEXT NOT NULL CHECK (origin IN ('upload', 'generated')),
        display_name TEXT NOT NULL,
        storage_key TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        probe_json TEXT NOT NULL CHECK (json_valid(probe_json)),
        source_range_json TEXT NOT NULL CHECK (json_valid(source_range_json)),
        provenance_json TEXT NOT NULL CHECK (json_valid(provenance_json)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (asset_id, project_id, owner_id),
        UNIQUE (project_id, storage_key),
        FOREIGN KEY (project_id, owner_id)
            REFERENCES projects(project_id, owner_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX assets_project_idx ON assets(project_id, owner_id, created_at)",
    """
    CREATE TABLE jobs (
        job_id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        type TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN (
            'queued', 'running', 'waiting_approval', 'succeeded', 'failed',
            'cancelled', 'interrupted'
        )),
        input_revision INTEGER NOT NULL CHECK (input_revision >= 1),
        input_hash TEXT NOT NULL,
        attempt INTEGER NOT NULL DEFAULT 1 CHECK (attempt >= 1),
        progress REAL NOT NULL DEFAULT 0 CHECK (progress >= 0 AND progress <= 1),
        cancel_requested INTEGER NOT NULL DEFAULT 0 CHECK (cancel_requested IN (0, 1)),
        provider_job_id TEXT,
        lease_owner TEXT,
        lease_expires_at INTEGER,
        heartbeat_at INTEGER,
        error_code TEXT,
        cost_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(cost_json)),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (job_id, project_id, owner_id),
        FOREIGN KEY (project_id, owner_id)
            REFERENCES projects(project_id, owner_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX jobs_project_status_idx ON jobs(project_id, owner_id, status)",
    """
    CREATE TABLE artifacts (
        artifact_id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        job_id TEXT,
        kind TEXT NOT NULL,
        revision INTEGER NOT NULL CHECK (revision >= 1),
        storage_key TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
        status TEXT NOT NULL CHECK (status IN ('pending', 'ready', 'failed', 'deleted')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (project_id, storage_key),
        UNIQUE (artifact_id, project_id, owner_id),
        FOREIGN KEY (project_id, owner_id)
            REFERENCES projects(project_id, owner_id) ON DELETE CASCADE,
        FOREIGN KEY (job_id, project_id, owner_id)
            REFERENCES jobs(job_id, project_id, owner_id) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX artifacts_project_idx ON artifacts(project_id, owner_id, revision)",
    """
    CREATE TABLE analysis_cache (
        project_id TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        cache_key TEXT NOT NULL,
        analysis_type TEXT NOT NULL,
        input_json TEXT NOT NULL CHECK (json_valid(input_json)),
        input_hash TEXT NOT NULL,
        model_json TEXT NOT NULL CHECK (json_valid(model_json)),
        prompt_hash TEXT NOT NULL,
        skill_json TEXT NOT NULL CHECK (json_valid(skill_json)),
        parameters_json TEXT NOT NULL CHECK (json_valid(parameters_json)),
        analyzer_version TEXT NOT NULL,
        result_schema_version TEXT NOT NULL,
        result_schema_json TEXT NOT NULL CHECK (json_valid(result_schema_json)),
        result_json TEXT CHECK (result_json IS NULL OR json_valid(result_json)),
        result_hash TEXT,
        status TEXT NOT NULL CHECK (status IN ('pending', 'ready', 'failed')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        PRIMARY KEY (project_id, cache_key),
        FOREIGN KEY (project_id, owner_id)
            REFERENCES projects(project_id, owner_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX analysis_cache_owner_idx ON analysis_cache(owner_id, project_id, cache_key)",
)


def _utc_now_text() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _checksum(statements: Sequence[str]) -> str:
    digest = hashlib.sha256()
    for statement in statements:
        normalized = " ".join(statement.split())
        digest.update(normalized.encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class Migration:
    version: int
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        return _checksum(self.statements)


MIGRATIONS: dict[int, Migration] = {
    1: Migration(version=1, statements=_V1_STATEMENTS),
}
EXPECTED_TABLES = frozenset(
    {
        "schema_migrations",
        "users",
        "sessions",
        "projects",
        "project_documents",
        "assets",
        "analysis_cache",
        "jobs",
        "artifacts",
    }
)


class Database:
    """Own a SQLite path, migration state and connection factory."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.path = settings.database_path
        self._init_lock = threading.RLock()
        self._initialized = False

    def _connect_raw(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            self.path,
            timeout=5.0,
            isolation_level=None,
            check_same_thread=False,
        )
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 5000")
        return connection

    def connect(self) -> sqlite3.Connection:
        """Open a request connection, initializing explicitly on first use."""
        self.initialize()
        return self._connect_raw()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def write(self, *, immediate: bool = True) -> Iterator[sqlite3.Connection]:
        connection = self.connect()
        try:
            connection.execute("BEGIN IMMEDIATE" if immediate else "BEGIN")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _table_names(connection: sqlite3.Connection) -> set[str]:
        return {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }

    def _inspect(self, connection: sqlite3.Connection) -> tuple[int, str | None, set[str]]:
        tables = self._table_names(connection)
        user_version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if user_version > SCHEMA_VERSION:
            raise MigrationError(
                f"Database schema {user_version} is newer than supported {SCHEMA_VERSION}"
            )
        if "schema_migrations" not in tables:
            if user_version != 0:
                raise MigrationError("user_version is set without schema_migrations")
            # Refuse to adopt an arbitrary/old Streamlit or partially hand-made DB.
            if tables:
                raise MigrationError("Unmanaged SQLite tables found; no automatic import is allowed")
            return 0, None, tables
        rows = connection.execute(
            "SELECT version, checksum FROM schema_migrations ORDER BY version"
        ).fetchall()
        versions = [int(row["version"]) for row in rows]
        if any(version > SCHEMA_VERSION for version in versions):
            raise MigrationError("Database contains a future schema migration")
        if not rows:
            if user_version != 0 or tables != {"schema_migrations"}:
                raise MigrationError("Incomplete migration registry")
            return 0, None, tables
        if versions != [SCHEMA_VERSION] or user_version != SCHEMA_VERSION:
            raise MigrationError("Unsupported or incomplete schema migration history")
        row = rows[-1]
        if row["checksum"] != MIGRATIONS[SCHEMA_VERSION].checksum:
            raise MigrationError("Applied migration checksum does not match this build")
        if not EXPECTED_TABLES.issubset(tables):
            raise MigrationError("Schema registry is present but required tables are missing")
        return SCHEMA_VERSION, str(row["checksum"]), tables

    def initialize(self) -> None:
        """Validate/migrate the DB and create a consistent pre-v1 backup.

        No method on this class is called by module import or ``app.openapi()``.
        A future version/checksum mismatch is rejected before WAL or migration
        writes are attempted.
        """
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            self.settings.data_dir.mkdir(parents=True, exist_ok=True)
            connection = self._connect_raw()
            try:
                version, _, _ = self._inspect(connection)
                if version == 0:
                    self._migrate_v1(connection)
                # Enable WAL only after version validation and successful migration.
                connection.execute("PRAGMA journal_mode = WAL")
                connection.execute("PRAGMA synchronous = NORMAL")
                self._initialized = True
            finally:
                connection.close()

    def _migrate_v1(self, connection: sqlite3.Connection) -> None:
        migration = MIGRATIONS[1]
        connection.execute("BEGIN IMMEDIATE")
        backup_path: Path | None = None
        try:
            # Recheck under the write lock so two startup racers cannot both migrate.
            version, _, tables = self._inspect(connection)
            if version == SCHEMA_VERSION:
                connection.rollback()
                return
            if tables:  # an existing, registry-only v0 database must be backed up
                backup_path = self._backup_locked(connection, target_version=1)
            for index, statement in enumerate(migration.statements):
                if index == 0 and "schema_migrations" in tables:
                    # A registry-only v0 is a supported recoverable starting point.
                    continue
                connection.execute(statement)
            connection.execute("PRAGMA user_version = 1")
            connection.execute(
                "INSERT INTO schema_migrations(version, checksum, applied_at, app_build) "
                "VALUES (?, ?, ?, ?)",
                (1, migration.checksum, _utc_now_text(), APP_BUILD),
            )
            connection.commit()
        except BaseException as exc:
            connection.rollback()
            if isinstance(exc, MigrationError):
                raise
            raise MigrationError(
                "Schema migration failed and was rolled back; "
                f"backup={str(backup_path) if backup_path else 'not-required'}"
            ) from exc

    def _backup_locked(
        self, source: sqlite3.Connection, *, target_version: int
    ) -> Path:
        """Create and verify a WAL-aware backup using SQLite's backup API.

        The source transaction remains open.  A temporary backup is never exposed
        as a completed restore point, and a failed backup aborts before any DDL.
        """
        self.settings.backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        final = self.settings.backups_dir / (
            f"pre-v{target_version}-{stamp}-{uuid.uuid4().hex}.sqlite3"
        )
        temporary = final.with_name(final.name + f".tmp-{uuid.uuid4().hex}")
        destination: sqlite3.Connection | None = None
        snapshot: sqlite3.Connection | None = None
        try:
            destination = sqlite3.connect(temporary, isolation_level=None)
            # sqlite3.Connection.backup() on the same connection that holds an
            # open write transaction can wait indefinitely.  Keep ``source`` as
            # the BEGIN IMMEDIATE writer guard, and take the consistent snapshot
            # through a separate read connection; committed WAL pages are included.
            snapshot = self._connect_raw()
            snapshot.execute("PRAGMA query_only = ON")
            snapshot.backup(destination)
            result = destination.execute("PRAGMA integrity_check").fetchone()[0]
            if result != "ok":
                raise MigrationError(f"Backup integrity check failed: {result}")
            snapshot.close()
            snapshot = None
            destination.close()
            destination = None
            os.replace(temporary, final)
            return final
        except BaseException as exc:
            if snapshot is not None:
                snapshot.close()
            if destination is not None:
                destination.close()
            temporary.unlink(missing_ok=True)
            if isinstance(exc, MigrationError):
                raise
            raise MigrationError("Consistent pre-migration backup failed") from exc

    def create_backup(self) -> Path:
        """Create an on-demand consistent backup without modifying live data."""
        with self._init_lock:
            connection = self.connect()
            try:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    backup = self._backup_locked(connection, target_version=SCHEMA_VERSION + 1)
                finally:
                    connection.rollback()
                return backup
            finally:
                connection.close()
