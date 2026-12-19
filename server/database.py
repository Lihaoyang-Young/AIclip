"""SQLite persistence and transactional schema migrations for DU-02/03.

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

from core.filesystem import io_path
from server.config import Settings

SCHEMA_VERSION = 2
APP_BUILD = "3.0.0-du11"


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

# DU-03 adds only forward-compatible fields and new tables.  Never edit v1 above:
# existing installations authenticate its exact ordered statements by checksum.
_V2_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE assets ADD COLUMN size_bytes INTEGER",
    "ALTER TABLE assets ADD COLUMN mime_type TEXT",
    "ALTER TABLE assets ADD COLUMN idempotency_key TEXT",
    "ALTER TABLE assets ADD COLUMN request_hash TEXT",
    """
    CREATE UNIQUE INDEX assets_idempotency_idx
    ON assets(project_id, owner_id, idempotency_key)
    WHERE idempotency_key IS NOT NULL
    """,
    "ALTER TABLE jobs ADD COLUMN idempotency_key TEXT",
    "ALTER TABLE jobs ADD COLUMN request_hash TEXT",
    "ALTER TABLE jobs ADD COLUMN input_json TEXT CHECK (input_json IS NULL OR json_valid(input_json))",
    "ALTER TABLE jobs ADD COLUMN result_json TEXT CHECK (result_json IS NULL OR json_valid(result_json))",
    "ALTER TABLE jobs ADD COLUMN error_message TEXT",
    "ALTER TABLE jobs ADD COLUMN retry_of_job_id TEXT",
    "ALTER TABLE jobs ADD COLUMN finished_at TEXT",
    "ALTER TABLE jobs ADD COLUMN lease_generation INTEGER NOT NULL DEFAULT 0",
    """
    CREATE UNIQUE INDEX jobs_idempotency_idx
    ON jobs(project_id, owner_id, type, idempotency_key)
    WHERE idempotency_key IS NOT NULL
    """,
    """
    CREATE UNIQUE INDEX jobs_active_input_idx
    ON jobs(project_id, type, input_hash)
    WHERE status IN ('queued', 'running', 'waiting_approval')
    """,
    "CREATE INDEX jobs_claim_idx ON jobs(status, created_at)",
    "ALTER TABLE artifacts ADD COLUMN mime_type TEXT",
    "ALTER TABLE artifacts ADD COLUMN metadata_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(metadata_json))",
    """
    CREATE UNIQUE INDEX artifacts_job_kind_idx
    ON artifacts(job_id, kind) WHERE job_id IS NOT NULL
    """,
    """
    CREATE TABLE plan_approvals (
        approval_id TEXT PRIMARY KEY,
        project_id TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        milestone TEXT NOT NULL CHECK (milestone IN ('creation', 'preference', 'cut')),
        plan_revision INTEGER NOT NULL CHECK (plan_revision >= 1),
        plan_hash TEXT NOT NULL,
        mode TEXT NOT NULL CHECK (mode IN ('auto', 'collaborative', 'fine')),
        automatic INTEGER NOT NULL DEFAULT 0 CHECK (automatic IN (0, 1)),
        created_at TEXT NOT NULL,
        UNIQUE (project_id, milestone, plan_revision, mode),
        FOREIGN KEY (project_id, owner_id)
            REFERENCES projects(project_id, owner_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX plan_approvals_project_idx ON plan_approvals(project_id, owner_id, milestone, plan_revision)",
    """
    CREATE TABLE job_events (
        job_id TEXT NOT NULL,
        project_id TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        seq INTEGER NOT NULL CHECK (seq >= 1),
        stage TEXT NOT NULL,
        action TEXT NOT NULL,
        status TEXT NOT NULL,
        payload_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(payload_json)),
        created_at TEXT NOT NULL,
        PRIMARY KEY (job_id, seq),
        FOREIGN KEY (job_id, project_id, owner_id)
            REFERENCES jobs(job_id, project_id, owner_id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX job_events_project_idx ON job_events(project_id, owner_id, job_id, seq)",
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
    2: Migration(version=2, statements=_V2_STATEMENTS),
}
_V1_TABLES = frozenset(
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
EXPECTED_TABLES_BY_VERSION = {
    1: _V1_TABLES,
    2: _V1_TABLES | {"plan_approvals", "job_events"},
}
EXPECTED_TABLES = EXPECTED_TABLES_BY_VERSION[SCHEMA_VERSION]


class Database:
    """Own a SQLite path, migration state and connection factory."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.path = settings.database_path
        self._init_lock = threading.RLock()
        self._initialized = False

    def _connect_raw(self) -> sqlite3.Connection:
        connection = sqlite3.connect(
            io_path(self.path),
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
    def read_snapshot(self) -> Iterator[sqlite3.Connection]:
        """Consistent multi-statement read transaction (WAL snapshot).

        The deferred BEGIN pins one SQLite snapshot on the first SELECT so
        every query in a composite response observes the same committed
        database state, even when writers commit concurrently.
        """
        connection = self.connect()
        try:
            connection.execute("BEGIN DEFERRED")
            try:
                yield connection
            finally:
                if connection.in_transaction:
                    connection.rollback()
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
        current = versions[-1]
        if versions != list(range(1, current + 1)) or user_version != current:
            raise MigrationError("Unsupported or incomplete schema migration history")
        for row in rows:
            version = int(row["version"])
            if row["checksum"] != MIGRATIONS[version].checksum:
                raise MigrationError("Applied migration checksum does not match this build")
        if not EXPECTED_TABLES_BY_VERSION[current].issubset(tables):
            raise MigrationError("Schema registry is present but required tables are missing")
        return current, str(rows[-1]["checksum"]), tables

    def initialize(self) -> None:
        """Validate and sequentially migrate without import/openapi side effects.

        An existing database receives at most one consistent backup before its
        first migration step.  Fresh installations do not create a pointless
        intermediate backup between v1 and v2.
        """
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            io_path(self.settings.data_dir).mkdir(parents=True, exist_ok=True)
            connection = self._connect_raw()
            try:
                version, _, tables = self._inspect(connection)
                backup_required = bool(tables)
                while version < SCHEMA_VERSION:
                    self._migrate(
                        connection,
                        target_version=version + 1,
                        backup_before=backup_required,
                    )
                    backup_required = False
                    version, _, _ = self._inspect(connection)
                # Enable WAL only after version validation and successful migration.
                connection.execute("PRAGMA journal_mode = WAL")
                connection.execute("PRAGMA synchronous = NORMAL")
                self._initialized = True
            finally:
                connection.close()

    def _migrate(
        self,
        connection: sqlite3.Connection,
        *,
        target_version: int,
        backup_before: bool,
    ) -> None:
        migration = MIGRATIONS[target_version]
        connection.execute("BEGIN IMMEDIATE")
        backup_path: Path | None = None
        try:
            # Recheck under the write lock so two startup racers cannot both migrate.
            current, _, tables = self._inspect(connection)
            if current >= target_version:
                connection.rollback()
                return
            if current != target_version - 1:
                raise MigrationError("Migration chain must advance exactly one version")
            if backup_before:
                backup_path = self._backup_locked(
                    connection, target_version=target_version,
                )
            for index, statement in enumerate(migration.statements):
                if target_version == 1 and index == 0 and "schema_migrations" in tables:
                    # A registry-only v0 is a supported recoverable starting point.
                    continue
                connection.execute(statement)
            connection.execute(f"PRAGMA user_version = {target_version}")
            connection.execute(
                "INSERT INTO schema_migrations(version, checksum, applied_at, app_build) "
                "VALUES (?, ?, ?, ?)",
                (target_version, migration.checksum, _utc_now_text(), APP_BUILD),
            )
            connection.commit()
        except BaseException as exc:
            connection.rollback()
            if isinstance(exc, MigrationError):
                raise
            raise MigrationError(
                f"Schema migration to v{target_version} failed and was rolled back; "
                f"backup={str(backup_path) if backup_path else 'not-required'}"
            ) from exc

    def _backup_locked(
        self, source: sqlite3.Connection, *, target_version: int
    ) -> Path:
        """Create and verify a WAL-aware backup using SQLite's backup API.

        The source transaction remains open.  A temporary backup is never exposed
        as a completed restore point, and a failed backup aborts before any DDL.
        """
        io_path(self.settings.backups_dir).mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        final = self.settings.backups_dir / (
            f"pre-v{target_version}-{stamp}-{uuid.uuid4().hex}.sqlite3"
        )
        temporary = final.with_name(final.name + f".tmp-{uuid.uuid4().hex}")
        destination: sqlite3.Connection | None = None
        snapshot: sqlite3.Connection | None = None
        try:
            destination = sqlite3.connect(io_path(temporary), isolation_level=None)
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
            os.replace(io_path(temporary), io_path(final))
            return final
        except BaseException as exc:
            if snapshot is not None:
                snapshot.close()
            if destination is not None:
                destination.close()
            io_path(temporary).unlink(missing_ok=True)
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
