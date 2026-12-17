"""Content-addressed, project-isolated analysis cache primitives.

This module does not call a model and does not claim a real analysis invocation
count.  DU-03 will wire these primitives to the actual analyzer and measure it.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Mapping, Sequence

from core.filesystem import io_path
from server.database import Database
from server.services import ResourceService, ServiceError, _json_dumps, _json_loads

CACHE_SCHEMA_VERSION = 1


def hash_stream(stream: BinaryIO, *, chunk_size: int = 1024 * 1024) -> str:
    """Hash a binary stream incrementally without loading the media in memory."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    digest = hashlib.sha256()
    while True:
        chunk = stream.read(chunk_size)
        if not chunk:
            break
        if not isinstance(chunk, bytes):
            raise TypeError("media stream must return bytes")
        digest.update(chunk)
    return digest.hexdigest()


def hash_file(path: Path | str, *, chunk_size: int = 1024 * 1024) -> str:
    with io_path(path).open("rb") as stream:
        return hash_stream(stream, chunk_size=chunk_size)


def full_text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _constant_time_text_equal(left: str, right: str) -> bool:
    """Compare canonical UTF-8 bytes; str comparison rejects non-ASCII text."""
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def _strict_canonical(value: Any) -> str:
    """Reject NaN/Inf and non-JSON values instead of silently stringifying them."""
    serialized = _json_dumps(value)
    _json_loads(serialized)
    return serialized


def build_cache_material(
    *,
    analysis_type: str,
    media: Sequence[Mapping[str, Any]],
    model: str | Mapping[str, Any],
    prompt: str,
    skill: Mapping[str, Any],
    parameters: Mapping[str, Any],
    analyzer_version: str,
    result_schema_version: str,
    target: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Freeze every analysis-relevant input into canonical key material.

    Media order is significant.  Each item must contain stable ``asset_id``, full
    ``content_hash``, ``selected_streams`` and ``source_range``.  Transient request
    IDs, directories and timeouts are intentionally outside this interface.
    """
    if not analysis_type or not analyzer_version or not result_schema_version:
        raise ValueError("analysis_type, analyzer_version and result_schema_version are required")
    if not isinstance(prompt, str):
        raise TypeError("prompt must be the complete string")
    normalized_media: list[dict[str, Any]] = []
    for item in media:
        missing = {"asset_id", "content_hash", "selected_streams", "source_range"} - set(item)
        if missing:
            raise ValueError(f"media input is missing: {sorted(missing)}")
        content_hash = str(item["content_hash"]).lower()
        if len(content_hash) != 64 or any(c not in "0123456789abcdef" for c in content_hash):
            raise ValueError("media content_hash must be a complete SHA-256")
        normalized_media.append(
            {
                "asset_id": str(item["asset_id"]),
                "content_hash": content_hash,
                "selected_streams": item["selected_streams"],
                "source_range": item["source_range"],
            }
        )
    if not normalized_media:
        raise ValueError("at least one media input is required")
    model_value = {"id": model, "revision": None} if isinstance(model, str) else dict(model)
    if not model_value.get("id"):
        raise ValueError("model id is required")
    skill_value = dict(skill)
    if not skill_value.get("id") or not skill_value.get("version"):
        raise ValueError("skill id and version are required")
    if "snapshot" not in skill_value and "snapshot_sha256" not in skill_value:
        raise ValueError("skill snapshot or snapshot_sha256 is required")
    if "snapshot" in skill_value:
        snapshot = skill_value.pop("snapshot")
        skill_value["snapshot_sha256"] = hashlib.sha256(
            _strict_canonical(snapshot).encode("utf-8")
        ).hexdigest()
    material = {
        "cache_schema_version": CACHE_SCHEMA_VERSION,
        "analysis_type": analysis_type,
        "media": normalized_media,
        "model": model_value,
        "prompt_sha256": full_text_sha256(prompt),
        "skill": skill_value,
        "parameters": dict(parameters),
        "target": dict(target or {}),
        "analyzer_version": analyzer_version,
        "result_schema_version": result_schema_version,
    }
    _strict_canonical(material)
    return material


def cache_key_from_material(material: Mapping[str, Any]) -> str:
    """Full SHA-256 over canonical material; stable IDs do not replace hashes.

    Asset IDs are binding/authorization metadata stored with the row, not part of
    the content key.  Thus identical inputs in two projects have the same digest
    but can never share a SQLite cache row because lookup is project-scoped.
    """
    key_material = dict(material)
    key_material["media"] = [
        {key: value for key, value in item.items() if key != "asset_id"}
        for item in material["media"]  # type: ignore[index]
    ]
    canonical = _strict_canonical(key_material)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_analysis_cache_key(**kwargs: Any) -> str:
    return cache_key_from_material(build_cache_material(**kwargs))


class AnalysisCacheService:
    def __init__(self, database: Database):
        self.database = database
        self.resources = ResourceService(database)

    @staticmethod
    def _validate_assets(
        resources: ResourceService,
        owner_id: str,
        project_id: str,
        material: Mapping[str, Any],
        *,
        require_current_hash: bool,
    ) -> bool:
        resources.get_project(owner_id, project_id)
        for item in material["media"]:  # type: ignore[index]
            asset = resources.get_asset(owner_id, project_id, str(item["asset_id"]))
            if require_current_hash and not _constant_time_text_equal(
                str(asset["content_hash"]).lower(), str(item["content_hash"]).lower()
            ):
                return False
        return True

    @staticmethod
    def _validate_result(result: Any, schema: Mapping[str, Any]) -> tuple[str, str]:
        # Schema and result are both strict JSON.  jsonschema rejects NaN as a
        # number even though Python's default json.loads would otherwise accept it.
        serialized_result = _strict_canonical(result)
        parsed_result = _json_loads(serialized_result)
        serialized_schema = _strict_canonical(schema)
        parsed_schema = _json_loads(serialized_schema)
        # Planning/authentication never validate analysis-cache results. Keep
        # the media validator at its use boundary rather than at app import.
        from jsonschema import Draft202012Validator
        Draft202012Validator.check_schema(parsed_schema)
        Draft202012Validator(parsed_schema).validate(parsed_result)
        return serialized_result, hashlib.sha256(serialized_result.encode("utf-8")).hexdigest()

    def store_ready(
        self,
        *,
        owner_id: str,
        project_id: str,
        material: Mapping[str, Any],
        result: Any,
        result_schema: Mapping[str, Any],
    ) -> str:
        # Reject malformed/non-finite state before opening a write transaction.
        canonical_material = _strict_canonical(material)
        parsed_material = _json_loads(canonical_material)
        key = cache_key_from_material(parsed_material)
        if not self._validate_assets(
            self.resources, owner_id, project_id, parsed_material, require_current_hash=True
        ):
            raise ServiceError(409, "cache_input_changed", "缓存输入素材已变化")
        result_json, result_hash = self._validate_result(result, result_schema)
        now = datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
        media_json = _json_dumps(parsed_material["media"])
        input_hash = hashlib.sha256(media_json.encode("utf-8")).hexdigest()
        with self.database.write(immediate=True) as connection:
            # Recheck project ownership inside the write transaction as well.
            project = connection.execute(
                "SELECT 1 FROM projects WHERE project_id = ? AND owner_id = ? "
                "AND status <> 'deleted'",
                (project_id, owner_id),
            ).fetchone()
            if project is None:
                from server.services import ResourceNotFound

                raise ResourceNotFound("project")
            connection.execute(
                "INSERT INTO analysis_cache(project_id, owner_id, cache_key, analysis_type, "
                "input_json, input_hash, model_json, prompt_hash, skill_json, parameters_json, "
                "analyzer_version, result_schema_version, result_schema_json, result_json, "
                "result_hash, status, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ready', ?, ?) "
                "ON CONFLICT(project_id, cache_key) DO UPDATE SET "
                "owner_id=excluded.owner_id, analysis_type=excluded.analysis_type, "
                "input_json=excluded.input_json, input_hash=excluded.input_hash, "
                "model_json=excluded.model_json, prompt_hash=excluded.prompt_hash, "
                "skill_json=excluded.skill_json, parameters_json=excluded.parameters_json, "
                "analyzer_version=excluded.analyzer_version, "
                "result_schema_version=excluded.result_schema_version, "
                "result_schema_json=excluded.result_schema_json, result_json=excluded.result_json, "
                "result_hash=excluded.result_hash, status='ready', updated_at=excluded.updated_at",
                (
                    project_id,
                    owner_id,
                    key,
                    parsed_material["analysis_type"],
                    canonical_material,
                    input_hash,
                    _json_dumps(parsed_material["model"]),
                    parsed_material["prompt_sha256"],
                    _json_dumps(parsed_material["skill"]),
                    _json_dumps(
                        {
                            "parameters": parsed_material["parameters"],
                            "target": parsed_material["target"],
                        }
                    ),
                    parsed_material["analyzer_version"],
                    parsed_material["result_schema_version"],
                    _strict_canonical(result_schema),
                    result_json,
                    result_hash,
                    now,
                    now,
                ),
            )
        return key

    def lookup_ready(
        self, *, owner_id: str, project_id: str, material: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        try:
            canonical_material = _strict_canonical(material)
            parsed_material = _json_loads(canonical_material)
            key = cache_key_from_material(parsed_material)
            if not self._validate_assets(
                self.resources, owner_id, project_id, parsed_material, require_current_hash=True
            ):
                return None
            with self.database.read() as connection:
                row = connection.execute(
                    "SELECT * FROM analysis_cache WHERE project_id = ? AND owner_id = ? "
                    "AND cache_key = ? AND status = 'ready'",
                    (project_id, owner_id, key),
                ).fetchone()
            if row is None or row["result_json"] is None or row["result_hash"] is None:
                return None
            # A ready row is trusted only after every persisted input, schema and
            # result digest still parses and agrees with the requested material.
            if not _constant_time_text_equal(str(row["input_json"]), canonical_material):
                return None
            if row["analyzer_version"] != parsed_material["analyzer_version"]:
                return None
            if row["result_schema_version"] != parsed_material["result_schema_version"]:
                return None
            result = _json_loads(row["result_json"])
            schema = _json_loads(row["result_schema_json"])
            serialized_result, result_hash = self._validate_result(result, schema)
            if not _constant_time_text_equal(serialized_result, str(row["result_json"])):
                return None
            if not _constant_time_text_equal(result_hash, str(row["result_hash"])):
                return None
            return {
                "cache_key": key,
                "result": result,
                "result_schema_version": row["result_schema_version"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
        except (ValueError, TypeError, json.JSONDecodeError):
            # Corrupt cache entries are misses, never fabricated analysis success.
            return None
        except Exception as exc:
            # jsonschema validation errors are cache misses; ownership errors and
            # programming errors are not swallowed here.
            from jsonschema.exceptions import SchemaError, ValidationError

            if isinstance(exc, (SchemaError, ValidationError)):
                return None
            raise
