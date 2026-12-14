"""Reviewer observation (non-R02-07): cache hit with non-ASCII result text.

DU-03 will feed Chinese analysis reasons into the DU-02 cache primitive.  This
script checks whether a stored ready result containing Chinese text is still a
cache hit.  It is not part of the R02-07 CSRF fix; reported as a pre-DU-03 risk.
"""
from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, create_app
from server.cache import AnalysisCacheService, build_cache_material
from server.database import Database

PASSWORD = "Reviewer-Cache-12345"
OH = {"Origin": "http://testserver"}


def seed_asset(database: Database, project_id: str, owner_id: str) -> tuple[str, str]:
    asset_id = str(uuid.uuid4())
    content_hash = "a" * 64
    now = "2026-12-14T00:00:00.000000Z"
    with database.write() as con:
        con.execute(
            "INSERT INTO assets(asset_id, project_id, owner_id, media_type, origin, display_name, "
            "storage_key, content_hash, probe_json, source_range_json, provenance_json, created_at, updated_at) "
            "VALUES (?, ?, ?, 'video', 'upload', 'a.mp4', ?, ?, '{}', '{}', '{}', ?, ?)",
            (asset_id, project_id, owner_id, f"media/{asset_id}", content_hash, now, now),
        )
    return asset_id, content_hash


def material(asset_id: str, content_hash: str, prompt: str) -> dict:
    return build_cache_material(
        analysis_type="media-assessment",
        media=[{
            "asset_id": asset_id,
            "content_hash": content_hash,
            "selected_streams": [{"type": "video", "index": 0}],
            "source_range": {"start": 0, "end": 1000},
        }],
        model={"id": "qwen-vl", "revision": "2026-12"},
        prompt=prompt,
        skill={"id": "campus", "version": "v3", "snapshot": {"must": ["真实素材"]}},
        parameters={"target_duration": 30},
        analyzer_version="analyzer-1.0.0",
        result_schema_version="assessment-v1",
        target={"language": "zh-CN"},
    )


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="reviewer-cache-"))
    app = create_app(web_dist=tmp / "dist", data_dir=tmp / "data", secure_cookies=False)
    with TestClient(app, base_url="http://testserver") as client:
        client.post("/api/auth/register", json={"username": "CacheReview", "password": PASSWORD}, headers=OH)
        project = client.post(
            "/api/projects",
            json={"name": "cache", "start_mode": "idea", "idempotency_key": uuid.uuid4().hex},
            headers={**OH, "X-CSRF-Token": client.cookies.get(CSRF_COOKIE)},
        ).json()
        owner = client.get("/api/auth/me").json()["user"]["user_id"]
    asset_id, content_hash = seed_asset(app.state.database, project["project_id"], owner)
    cache = AnalysisCacheService(app.state.database)
    schema = {
        "type": "object",
        "properties": {"reason": {"type": "string"}},
        "required": ["reason"],
        "additionalProperties": False,
    }
    for label, prompt, result in (
        ("ascii-result", "p-ascii", {"reason": "ok"}),
        ("chinese-result", "p-chinese", {"reason": "画面过暗，建议提亮"}),
        ("chinese-in-material-target", "p-target", {"reason": "ok"}),
    ):
        mat = material(asset_id, content_hash, prompt)
        if label == "chinese-in-material-target":
            mat["target"] = {"language": "zh-CN", "note": "中文目标"}
        key = cache.store_ready(
            owner_id=owner, project_id=project["project_id"], material=mat,
            result=result, result_schema=schema,
        )
        hit = cache.lookup_ready(owner_id=owner, project_id=project["project_id"], material=mat)
        print(("HIT " if hit else "MISS"), label, "key", key[:12])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
