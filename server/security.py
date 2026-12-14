"""Password, token and failure-throttling primitives for DU-02."""

from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
import unicodedata
from dataclasses import dataclass
from typing import Callable

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

PASSWORD_ALGORITHM = "argon2id"
PASSWORD_PARAMETERS = {
    "time_cost": 3,
    "memory_cost": 65536,
    "parallelism": 1,
    "hash_len": 32,
    "salt_len": 16,
    "argon2_version": 19,
}


def normalize_username(raw: str) -> tuple[str, str]:
    """Return ``(display, unique_normalized)`` using NFKC + casefold.

    Display names retain case but not surrounding whitespace.  Control/format
    characters are rejected instead of becoming visually ambiguous identifiers.
    """
    if not isinstance(raw, str):
        raise ValueError("用户名必须是字符串")
    display = unicodedata.normalize("NFKC", raw).strip()
    if not display:
        raise ValueError("用户名不能为空")
    if len(display) > 64:
        raise ValueError("用户名最多64个字符")
    if any(unicodedata.category(character).startswith("C") for character in display):
        raise ValueError("用户名不能包含控制或格式字符")
    normalized = unicodedata.normalize("NFKC", display).casefold()
    if not normalized:
        raise ValueError("用户名不能为空")
    return display, normalized


def validate_password(password: str) -> None:
    if not isinstance(password, str):
        raise ValueError("密码必须是字符串")
    if not 12 <= len(password) <= 128:
        raise ValueError("密码长度必须为12到128个字符")
    if not any(character.isalpha() for character in password):
        raise ValueError("密码必须包含字母")
    if not any(character.isdecimal() for character in password):
        raise ValueError("密码必须包含数字")


def hash_password(password: str) -> tuple[str, str]:
    """Validate and hash with a fresh Argon2id salt; never return plaintext."""
    validate_password(password)
    hasher = PasswordHasher(
        time_cost=PASSWORD_PARAMETERS["time_cost"],
        memory_cost=PASSWORD_PARAMETERS["memory_cost"],
        parallelism=PASSWORD_PARAMETERS["parallelism"],
        hash_len=PASSWORD_PARAMETERS["hash_len"],
        salt_len=PASSWORD_PARAMETERS["salt_len"],
    )
    encoded = hasher.hash(password)
    return encoded, json.dumps(PASSWORD_PARAMETERS, sort_keys=True, separators=(",", ":"))


def verify_password(encoded: str, password: str) -> bool:
    """Verify Argon2id without revealing whether a username exists."""
    try:
        hasher = PasswordHasher(
            time_cost=PASSWORD_PARAMETERS["time_cost"],
            memory_cost=PASSWORD_PARAMETERS["memory_cost"],
            parallelism=PASSWORD_PARAMETERS["parallelism"],
            hash_len=PASSWORD_PARAMETERS["hash_len"],
            salt_len=PASSWORD_PARAMETERS["salt_len"],
        )
        return hasher.verify(encoded, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii", "strict")).hexdigest()


def content_sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class RateLimited(RuntimeError):
    def __init__(self, retry_after: int):
        super().__init__("too many failures")
        self.retry_after = max(1, retry_after)


class FailureThrottler:
    """Small thread-safe fixed-window limiter for public auth failures.

    Login keys include both client IP and normalized username; a different user
    therefore cannot be trivially locked out by attacks on a single source IP.
    This is deliberately not presented as distributed rate limiting.
    """

    def __init__(
        self,
        *,
        limit: int = 5,
        window_seconds: int = 60,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.limit = limit
        self.window_seconds = window_seconds
        self._clock = clock
        self._entries: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return
            started, failures = entry
            elapsed = now - started
            if elapsed >= self.window_seconds:
                self._entries.pop(key, None)
                return
            if failures >= self.limit:
                raise RateLimited(int(self.window_seconds - elapsed) + 1)

    def failure(self, key: str) -> None:
        now = self._clock()
        with self._lock:
            started, failures = self._entries.get(key, (now, 0))
            if now - started >= self.window_seconds:
                started, failures = now, 0
            self._entries[key] = (started, failures + 1)

    def success(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key, None)


@dataclass(frozen=True, slots=True)
class SessionTokens:
    session_id: str
    session_token: str
    csrf_token: str
    expires_at: int
