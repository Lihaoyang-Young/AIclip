"""Independent R02-09 matrix at e5a4940.

Verifies, through the real AnalysisCacheService and a real SQLite database:
  - ASCII material/result hit
  - Chinese target + Chinese schema property + Chinese result hit twice
  - same cache key in another project stays isolated
  - content hash change and parameter change still miss
  - original material still hits after unrelated misses
"""
from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, create_app
from server.cache import AnalysisCacheService, build_cache_material, cache_key_from_material
from server.database import Database

PASSWORD = "Reviewer-Max-12345"
OH = {"Origin": "http://testserver"}
failures = 0


def check(ok: bool, label: str, detail: object = "") -> None:
    global failures
    print(("PASS" if ok else "FAIL"), label, detail)
    if not ok:
        failures += 1


def seed_asset(database: Database, project_id: str, owner_id: str, content: bytes) -> tuple[str, str]:
    import hashlib

    asset_id = str(uuid.uuid4())
    content_hash = hashlib.sha256(content).hexdigest()
    now = "2026-12-14T00:00:00.000000Z"
    with database.write() as con:
        con.execute(
            "INSERT INTO assets(asset_id, project_id, owner_id, media_type, origin, display_name, "
            "storage_key, content_hash, probe_json, source_range_json, provenance_json, created_at, updated_at) "
            "VALUES (?, ?, ?, 'video', 'upload', 'a.mp4', ?, ?, '{}', '{}', '{}', ?, ?)",
            (asset_id, project_id, owner_id, f"media/{asset_id}", content_hash, now, now),
        )
    return asset_id, content_hash


def material(asset_id: str, content_hash: str, *, prompt: str, target: dict, duration: int = 30) -> dict:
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
        parameters={"target_duration": duration},
        analyzer_version="analyzer-1.0.0",
        result_schema_version="assessment-v1",
        target=target,
    )


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="reviewer-max-cache-"))
    app = create_app(web_dist=tmp / "dist", data_dir=tmp / "data", secure_cookies=False)
    with TestClient(app, base_url="http://testserver") as client:
        client.post("/api/auth/register", json={"username": "CacheMax", "password": PASSWORD}, headers=OH)
        headers = {**OH, "X-CSRF-Token": client.cookies.get(CSRF_COOKIE)}
        project_a = client.post(
            "/api/projects",
            json={"name": "缓存A", "start_mode": "idea", "idempotency_key": uuid.uuid4().hex},
            headers=headers,
        ).json()
        project_b = client.post(
            "/api/projects",
            json={"name": "缓存B", "start_mode": "idea", "idempotency_key": uuid.uuid4().hex},
            headers=headers,
        ).json()
        owner = client.get("/api/auth/me").json()["user"]["user_id"]

    payload = b"same-content-for-both-projects"
    asset_a, hash_a = seed_asset(app.state.database, project_a["project_id"], owner, payload)
    asset_b, hash_b = seed_asset(app.state.database, project_b["project_id"], owner, payload)
    check(hash_a == hash_b, "assets share content hash", hash_a[:12])
    cache = AnalysisCacheService(app.state.database)
    schema = {
        "type": "object",
        "properties": {"理由": {"type": "string"}},
        "required": ["理由"],
        "additionalProperties": False,
    }

    ascii_mat = material(asset_a, hash_a, prompt="ascii prompt", target={"language": "zh-CN"})
    ascii_key = cache.store_ready(
        owner_id=owner, project_id=project_a["project_id"], material=ascii_mat,
        result={"理由": "ok"}, result_schema=schema,
    )
    ascii_hit = cache.lookup_ready(owner_id=owner, project_id=project_a["project_id"], material=ascii_mat)
    check(bool(ascii_hit and ascii_hit["cache_key"] == ascii_key), "ASCII material/result HIT", ascii_key[:12])

    zh_mat = material(
        asset_a, hash_a, prompt="完整提示词：分析每一个镜头。",
        target={"language": "zh-CN", "note": "中文目标"},
    )
    zh_key = cache.store_ready(
        owner_id=owner, project_id=project_a["project_id"], material=zh_mat,
        result={"理由": "画面过暗，建议提亮"}, result_schema=schema,
    )
    for attempt in (1, 2):
        hit = cache.lookup_ready(owner_id=owner, project_id=project_a["project_id"], material=zh_mat)
        check(bool(hit and hit["cache_key"] == zh_key and hit["result"] == {"理由": "画面过暗，建议提亮"}),
              f"Chinese material/result HIT #{attempt}", zh_key[:12])

    with app.state.database.read() as con:
        row = con.execute(
            "SELECT input_json, result_json FROM analysis_cache WHERE cache_key = ? AND project_id = ?",
            (zh_key, project_a["project_id"]),
        ).fetchone()
    check(row is not None and "中文目标" in row["input_json"] and "画面过暗" in row["result_json"],
          "database persists readable Chinese")

    zh_mat_b = material(
        asset_b, hash_b, prompt="完整提示词：分析每一个镜头。",
        target={"language": "zh-CN", "note": "中文目标"},
    )
    check(cache_key_from_material(zh_mat_b) == zh_key, "same content hash yields same cache key across projects")
    b_none = cache.lookup_ready(owner_id=owner, project_id=project_b["project_id"], material=zh_mat_b)
    check(b_none is None, "other project MISS before its own store")
    cache.store_ready(
        owner_id=owner, project_id=project_b["project_id"], material=zh_mat_b,
        result={"理由": "B项目结果"}, result_schema=schema,
    )
    hit_a = cache.lookup_ready(owner_id=owner, project_id=project_a["project_id"], material=zh_mat)
    hit_b = cache.lookup_ready(owner_id=owner, project_id=project_b["project_id"], material=zh_mat_b)
    check(bool(hit_a and hit_a["result"] == {"理由": "画面过暗，建议提亮"}), "project A still isolated result")
    check(bool(hit_b and hit_b["result"] == {"理由": "B项目结果"}), "project B isolated result")

    changed_param = material(
        asset_a, hash_a, prompt="完整提示词：分析每一个镜头。",
        target={"language": "zh-CN", "note": "中文目标"}, duration=31,
    )
    check(cache_key_from_material(changed_param) != zh_key, "parameter change changes key")
    check(cache.lookup_ready(owner_id=owner, project_id=project_a["project_id"], material=changed_param) is None,
          "parameter change MISS")

    replacement_hash = "b" * 64
    with app.state.database.write() as con:
        con.execute("UPDATE assets SET content_hash = ? WHERE asset_id = ?", (replacement_hash, asset_a))
    check(cache.lookup_ready(owner_id=owner, project_id=project_a["project_id"], material=zh_mat) is None,
          "content hash change invalidates original material")
    changed_content = material(
        asset_a, replacement_hash, prompt="完整提示词：分析每一个镜头。",
        target={"language": "zh-CN", "note": "中文目标"},
    )
    check(cache_key_from_material(changed_content) != zh_key, "content change changes key")

    print("failures:", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
