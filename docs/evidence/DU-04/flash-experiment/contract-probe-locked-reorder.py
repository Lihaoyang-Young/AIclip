"""Probe: reorder_clip bypasses locked state of non-target and linked clips."""
from __future__ import annotations

import json

from contract_probe_common import (
    _client,
    _create_project,
    _make_video,
    _register,
    _upload,
    cleanup,
    clip_list,
    emit,
    git_state,
    make_app,
    make_workdir,
    timeline_command,
    timeline_get,
)
from server.services import _json_dumps, _now_text
from server.timeline_models import Timeline


def main() -> dict:
    tmp = make_workdir("locked-reorder")
    try:
        app = make_app(tmp)
        client = _client(app)
        with client:
            _register(client, "ContractLockedReorder")
            project = _create_project(client, "ContractLockedReorder")
            pid = project["project_id"]
            video = _make_video(tmp / "one.mp4", duration=1)
            asset = _upload(client, pid, video, expected_revision=1, key="video-1")
            status, current = timeline_get(client, pid)
            s1, r2 = timeline_command(
                client, pid, current,
                [{"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
                  "timeline_start": 0}],
                key="add-first",
            )
            s2, r3 = timeline_command(
                client, pid, r2,
                [{"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
                  "timeline_start": 1_000_000}],
                key="add-second",
            )
            assert (status, s1, s2) == (200, 200, 200)
            first_video = clip_list(r3["timeline"], "video")[0]
            second_video = clip_list(r3["timeline"], "video")[1]
            first_group = first_video["linked_group_id"]
            # Persist a new immutable Timeline revision with the first video clip + its linked
            # original audio locked (the state a lock feature/fixture must be able to rely on).
            with app.state.database.write() as connection:
                project_row = connection.execute(
                    "SELECT * FROM projects WHERE project_id = ?", (pid,),
                ).fetchone()
                ref = json.loads(project_row["state_json"])["active_timeline_ref"]
                doc = connection.execute(
                    "SELECT payload_json FROM project_documents WHERE project_id = ? AND kind = 'timeline' AND revision = ?",
                    (pid, ref["revision"]),
                ).fetchone()
                data = json.loads(doc["payload_json"])
                for track in data["tracks"]:
                    for clip in track["clips"]:
                        if clip["id"] == first_video["id"]:
                            clip["locked"] = True
                        if clip["linked_group_id"] == first_group and clip["track_id"] == "audio-original":
                            clip["locked"] = True
                data["revision"] = ref["revision"] + 1
                timeline = Timeline.model_validate(data)
                new_ref = app.state.timeline_service._ref(timeline.revision, timeline)
                now = _now_text()
                payload = _json_dumps(timeline.model_dump(mode="json"))
                connection.execute(
                    "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
                    "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, 'timeline', ?, 1, ?, ?, ?, ?)",
                    (pid, project_row["owner_id"], timeline.revision, payload, new_ref["hash"], now, now),
                )
                app.state.project_service._commit_index_and_state(
                    connection, project_row, name=project_row["name"],
                    active_stage=project_row["active_stage"], status=project_row["status"], now=now,
                    state_changes={"active_timeline_id": timeline.id, "active_timeline_ref": new_ref},
                )
            get_status, locked_view = timeline_get(client, pid)
            before_video = {clip["id"]: clip for clip in clip_list(locked_view["timeline"], "video")}
            before_audio = {clip["linked_group_id"]: clip for clip in clip_list(locked_view["timeline"], "original")}
            locked_audio_id = before_audio[first_group]["id"]
            direct_status, direct = timeline_command(
                client, pid, locked_view,
                [{"type": "move_clip", "clip_id": first_video["id"],
                  "timeline_start": 2_000_000, "link_mode": "current"}],
                key="move-locked-direct",
            )
            reorder_status, reordered = timeline_command(
                client, pid, locked_view,
                [{"type": "reorder_clip", "clip_id": second_video["id"], "target_index": 0}],
                key="reorder-around-lock",
            )
            after_video = {clip["id"]: clip for clip in clip_list(reordered["timeline"], "video")} if reorder_status == 200 else {}
            after_audio = {clip["id"]: clip for clip in clip_list(reordered["timeline"], "original")} if reorder_status == 200 else {}
            return {
                "git": git_state(),
                "seeded_locked_revision": {
                    "status": get_status,
                    "revision": locked_view["timeline"]["revision"],
                    "locked_video": {
                        "id": first_video["id"],
                        "timeline_start": before_video[first_video["id"]]["timeline_start"],
                        "locked": before_video[first_video["id"]]["locked"],
                    },
                    "locked_linked_audio": {
                        "id": locked_audio_id,
                        "timeline_start": before_audio[first_group]["timeline_start"],
                        "locked": before_audio[first_group]["locked"],
                    },
                },
                "direct_move_of_locked_target": {
                    "status": direct_status,
                    "code": direct.get("code"),
                    "message": direct.get("message"),
                },
                "reorder_unlocked_target_around_locked_clip": {
                    "status": reorder_status,
                    "error": None if reorder_status == 200 else {"code": reordered.get("code"),
                                                                  "message": reordered.get("message")},
                    "locked_video_timeline_start_after": after_video.get(first_video["id"], {}).get("timeline_start"),
                    "locked_video_locked_after": after_video.get(first_video["id"], {}).get("locked"),
                    "locked_linked_audio_timeline_start_after": after_audio.get(locked_audio_id, {}).get("timeline_start"),
                    "result_revision": reordered.get("new_revision"),
                },
            }
    finally:
        cleanup(tmp)


if __name__ == "__main__":
    emit("locked-reorder-bypass", main())
