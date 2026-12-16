"""Probe: valid DU-03 plan with a sub-half-frame clip fails Timeline migration."""
from __future__ import annotations

from contract_probe_common import (
    _client,
    _create_project,
    _make_video,
    _register,
    _upload,
    cleanup,
    emit,
    git_state,
    make_app,
    make_workdir,
    timeline_get,
)
from core.editor import _segment_lengths
from core.schemas import Clip
from server.services import _json_dumps, _now_text


def main() -> dict:
    tmp = make_workdir("legacy-short")
    try:
        app = make_app(tmp)
        client = _client(app)
        with client:
            _register(client, "ContractLegacyShort")
            project = _create_project(client, "ContractLegacyShort")
            pid = project["project_id"]
            video = _make_video(tmp / "legacy-short.mp4", duration=1)
            asset = _upload(client, pid, video, expected_revision=1, key="video-1")
            payload = {
                "schema_version": 1, "workflow_id": "campus_vlog_v1", "revision": 1,
                "clips": [
                    {"source_id": "video_01", "start_us": 0, "end_us": 10_000, "reason": "short head"},
                    {"source_id": "video_01", "start_us": 10_000, "end_us": 500_000, "reason": "tail"},
                ],
                "repairs": [], "preferences": [],
                "asset_bindings": [{
                    "source_id": "video_01", "asset_id": asset["asset_id"],
                    "content_hash": asset["content_hash"],
                }],
                "raw_plan": _json_dumps({
                    "tool": "assemble", "workflow_id": "campus_vlog_v1",
                    "clips": [
                        {"source_id": "video_01", "start": 0.0, "end": 0.01, "reason": "short head"},
                        {"source_id": "video_01", "start": 0.01, "end": 0.5, "reason": "tail"},
                    ],
                }),
            }
            ref = app.state.plan_service._ref("edit_plan", 1, payload)
            with app.state.database.write() as connection:
                current = connection.execute(
                    "SELECT * FROM projects WHERE project_id = ?", (pid,),
                ).fetchone()
                now = _now_text()
                connection.execute(
                    "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
                    "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, 'edit_plan', 1, 1, ?, ?, ?, ?)",
                    (pid, current["owner_id"], _json_dumps(payload), ref["hash"], now, now),
                )
                app.state.project_service._commit_index_and_state(
                    connection, current, name=current["name"], active_stage=current["active_stage"],
                    status=current["status"], now=now,
                    state_changes={
                        "edit_plan_ref": ref,
                        "export_settings": {
                            "subtitles": False, "keep_original": True, "fade": False,
                            "music_asset_id": None,
                        },
                        "workflow_mode": "collaborative",
                        "workflow_stage": "cut_review",
                    },
                )
            status, body = timeline_get(client, pid)
            old_frames = _segment_lengths((
                Clip("video_01", 0.0, 0.01, "short head"),
                Clip("video_01", 0.01, 0.5, "tail"),
            ))
            with app.state.database.read() as connection:
                project_row = connection.execute(
                    "SELECT state_json, project_revision FROM projects WHERE project_id = ?", (pid,),
                ).fetchone()
                timeline_count = connection.execute(
                    "SELECT COUNT(*) FROM project_documents WHERE project_id = ? AND kind = 'timeline'", (pid,),
                ).fetchone()[0]
            import json
            state = json.loads(project_row["state_json"])
            return {
                "git": git_state(),
                "legacy_plan_source_windows_us": [[0, 10_000], [10_000, 500_000]],
                "old_du03_renderer_segment_lengths_frames": old_frames,
                "old_du03_renderer_total_frames": sum(old_frames),
                "get_timeline_migration": {
                    "status": status,
                    "body": body,
                },
                "after_failed_migration": {
                    "timeline_documents": timeline_count,
                    "active_timeline_ref": state.get("active_timeline_ref"),
                    "project_revision": project_row["project_revision"],
                },
            }
    finally:
        cleanup(tmp)


if __name__ == "__main__":
    emit("legacy-short-clip-migration", main())
