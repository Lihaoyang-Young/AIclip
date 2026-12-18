"""Reviewer R2 UI probe seed: install a real DU-03-shaped legacy pending edit_plan.

Used only against a temporary data dir for the reviewer-owned Chromium probe.
"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.scene import load_skills  # noqa: E402
from server.app import create_app  # noqa: E402
from server.services import _json_dumps, _now_text  # noqa: E402


def main() -> None:
    data_dir = Path(sys.argv[1])
    project_id = sys.argv[2]
    asset_id = sys.argv[3]
    content_hash = sys.argv[4]
    app = create_app(web_dist=data_dir / "no-dist", data_dir=data_dir, secure_cookies=False)
    with app.state.database.write(immediate=True) as connection:
        row = connection.execute(
            "SELECT * FROM projects WHERE project_id = ?", (project_id,),
        ).fetchone()
        assert row is not None, "project missing"
        asset = connection.execute(
            "SELECT * FROM assets WHERE asset_id = ? AND project_id = ?", (asset_id, project_id),
        ).fetchone()
        assert asset is not None and asset["content_hash"] == content_hash
        assert asset["media_type"] == "video"
        options = {"subtitles": True, "keep_original": True, "fade": False, "music_asset_id": None}
        clip = {"source_id": "video_01", "start_us": 0, "end_us": 1_000_000, "reason": "legacy UI probe"}
        raw_plan = json.dumps({
            "workflow_id": "campus_vlog_v1",
            "clips": [{"source_id": "video_01", "start": 0.0, "end": 1.0, "reason": "legacy UI probe"}],
        })
        payload = {
            "schema_version": 1, "workflow_id": "campus_vlog_v1", "revision": 1,
            "clips": [clip], "repairs": [], "preferences": [],
            "asset_bindings": [{
                "source_id": "video_01", "asset_id": asset_id, "content_hash": content_hash,
            }],
            "raw_plan": raw_plan,
        }
        ref = app.state.plan_service._ref("edit_plan", 1, payload)
        ts = _now_text()
        connection.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
            "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, 'edit_plan', 1, 1, ?, ?, ?, ?)",
            (project_id, row["owner_id"], _json_dumps(payload), ref["hash"], ts, ts),
        )
        state = json.loads(row["state_json"])
        for key in ("active_timeline_ref", "active_timeline_id"):
            state.pop(key, None)
        state.update({
            "edit_plan_ref": ref,
            "export_settings": options,
            "workflow_mode": "collaborative",
            "workflow_stage": "cut_review",
            "analysis_settings": {
                "asset_ids": [asset_id],
                "skill_snapshot": asdict(load_skills()["campus"].customize(target_s=1)),
                "render_options": options,
                "mode": "collaborative",
                "goal": "reviewer UI recovery probe",
                "target_duration_us": 1_000_000,
            },
        })
        updated = app.state.project_service._commit_index_and_state(
            connection, row, name=row["name"], active_stage=row["active_stage"],
            status=row["status"], now=ts, state_changes=state,
        )
        print(json.dumps({
            "project_id": project_id, "project_revision": updated.project_revision,
            "edit_plan_ref": ref,
        }, ensure_ascii=False))


if __name__ == "__main__":
    main()
