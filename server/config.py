"""DU-03 runtime configuration.

Configuration is read when :func:`server.app.create_app` is called.  This module
never creates directories or opens a database; importing the application and
exporting OpenAPI therefore remain side-effect free with respect to user data.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

DATA_DIR_ENV = "AICLIP_DATA_DIR"
SECURE_COOKIES_ENV = "AICLIP_SECURE_COOKIES"
MAX_UPLOAD_BYTES_ENV = "AICLIP_MAX_UPLOAD_BYTES"


def _positive_int(value: str | None, *, name: str, default: int) -> int:
    if value is None:
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if parsed <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return parsed


def _positive_float(value: str | None, *, name: str, default: float) -> float:
    if value is None:
        return default
    try:
        parsed = float(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive number") from exc
    if not parsed > 0 or parsed == float("inf"):
        raise ValueError(f"{name} must be a positive finite number")
    return parsed


def _as_bool(value: str | None, *, default: bool) -> bool:
    if value is None:
        return default
    normalized = value.strip().casefold()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ValueError(
        f"{SECURE_COOKIES_ENV} must be one of 1/0, true/false, yes/no or on/off"
    )


@dataclass(frozen=True, slots=True)
class Settings:
    """Small, explicit settings object for the modular monolith.

    Secure cookies default to on.  A local HTTP development server must opt out
    explicitly with ``AICLIP_SECURE_COOKIES=0`` (or the equivalent factory
    argument in tests); insecure cookies are never silently selected based on a
    hostname.
    """

    data_dir: Path
    secure_cookies: bool = True
    session_ttl_seconds: int = 7 * 24 * 60 * 60
    registration_limit: int = 10
    max_upload_bytes: int = 512 * 1024 * 1024
    worker_concurrency: int = 1
    analysis_concurrency: int = 1
    render_concurrency: int = 1
    job_lease_seconds: int = 30
    job_heartbeat_seconds: float = 5
    worker_poll_seconds: float = 0.5

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        data_dir: Path | str | None = None,
        secure_cookies: bool | None = None,
    ) -> "Settings":
        env = os.environ if environ is None else environ
        configured_dir = data_dir if data_dir is not None else env.get(DATA_DIR_ENV)
        # The default is a per-user application directory, not historical
        # Streamlit outputs.  Merely constructing this Path performs no I/O.
        resolved_dir = (
            Path(configured_dir).expanduser()
            if configured_dir
            else Path.home() / ".aiclip" / "phase3"
        )
        secure = (
            secure_cookies
            if secure_cookies is not None
            else _as_bool(env.get(SECURE_COOKIES_ENV), default=True)
        )
        return cls(
            data_dir=resolved_dir.resolve(),
            secure_cookies=secure,
            max_upload_bytes=_positive_int(
                env.get(MAX_UPLOAD_BYTES_ENV),
                name=MAX_UPLOAD_BYTES_ENV,
                default=512 * 1024 * 1024,
            ),
            worker_concurrency=_positive_int(
                env.get("AICLIP_WORKER_CONCURRENCY"),
                name="AICLIP_WORKER_CONCURRENCY", default=1,
            ),
            analysis_concurrency=_positive_int(
                env.get("AICLIP_ANALYSIS_CONCURRENCY"),
                name="AICLIP_ANALYSIS_CONCURRENCY", default=1,
            ),
            render_concurrency=_positive_int(
                env.get("AICLIP_RENDER_CONCURRENCY"),
                name="AICLIP_RENDER_CONCURRENCY", default=1,
            ),
            job_lease_seconds=_positive_int(
                env.get("AICLIP_JOB_LEASE_SECONDS"),
                name="AICLIP_JOB_LEASE_SECONDS", default=30,
            ),
            job_heartbeat_seconds=_positive_float(
                env.get("AICLIP_JOB_HEARTBEAT_SECONDS"),
                name="AICLIP_JOB_HEARTBEAT_SECONDS", default=5,
            ),
            worker_poll_seconds=_positive_float(
                env.get("AICLIP_WORKER_POLL_SECONDS"),
                name="AICLIP_WORKER_POLL_SECONDS", default=0.5,
            ),
        )

    @property
    def database_path(self) -> Path:
        return self.data_dir / "aiclip.sqlite3"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def media_root(self) -> Path:
        return self.data_dir / "media"

    @property
    def artifact_root(self) -> Path:
        return self.data_dir / "artifacts"

    @property
    def work_root(self) -> Path:
        return self.data_dir / "work"
