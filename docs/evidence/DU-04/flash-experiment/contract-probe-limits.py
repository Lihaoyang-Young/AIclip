"""Probe: resource-limit error contract for >2h Timeline clips and >50 commands."""
from __future__ import annotations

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
from server.timeline_models import MAX_TIMELINE_US


def main() -> dict:
    tmp = make_workdir("limits")
    try:
        app = make_app(tmp)
        client = _client(app)
        with client:
            _register(client, "ContractLimits")
            project = _create_project(client, "ContractLimits")
            pid = project["project_id"]
            video = _make_video(tmp / "one.mp4", duration=1)
            asset = _upload(client, pid, video, expected_revision=1, key="video-1")
            status, initial = timeline_get(client, pid)
            added_status, added = timeline_command(
                client, pid, initial,
                [{"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"]}],
                key="add",
            )
            clip = clip_list(added["timeline"], "video")[0]
            move_status, move_body = timeline_command(
                client, pid, added,
                [{"type": "move_clip", "clip_id": clip["id"],
                  "timeline_start": MAX_TIMELINE_US, "link_mode": "current"}],
                key="move-past-limit",
            )
            add_over_status, add_over_body = timeline_command(
                client, pid, added,
                [{"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
                  "timeline_start": MAX_TIMELINE_US - 500_000}],
                key="add-past-limit",
            )
            too_many_status, too_many_body = timeline_command(
                client, pid, added,
                [{"type": "move_clip", "clip_id": clip["id"], "timeline_start": 0}] * 51,
                key="too-many-commands",
            )
            return {
                "git": git_state(),
                "timeline_initial_revision": added["timeline"]["revision"] if added_status == 200 else None,
                "move_past_2h": {
                    "status": move_status,
                    "code": move_body.get("code"),
                    "message": move_body.get("message"),
                },
                "add_past_2h": {
                    "status": add_over_status,
                    "code": add_over_body.get("code"),
                    "message": add_over_body.get("message"),
                },
                "51_commands": {
                    "status": too_many_status,
                    "code": too_many_body.get("code"),
                    "message": too_many_body.get("message"),
                },
            }
    finally:
        cleanup(tmp)


if __name__ == "__main__":
    emit("resource-limit-errors", main())
