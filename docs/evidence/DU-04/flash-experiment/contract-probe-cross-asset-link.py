"""Probe: replace_clip(current) leaves a mixed-asset linked group; later linked trim
applies the target video's source coordinates to the other asset's audio clip."""
from __future__ import annotations

import subprocess

from contract_probe_common import (
    _client,
    _create_project,
    _make_video,
    _register,
    _upload,
    _workspace,
    cleanup,
    clip_list,
    emit,
    git_state,
    make_app,
    make_workdir,
    timeline_command,
    timeline_get,
)


def main() -> dict:
    tmp = make_workdir("cross-asset-link")
    try:
        app = make_app(tmp)
        client = _client(app)
        with client:
            _register(client, "ContractCrossAsset")
            project = _create_project(client, "ContractCrossAsset")
            pid = project["project_id"]
            video_a = _make_video(tmp / "a.mp4", duration=2)
            video_b = tmp / "b.mp4"
            subprocess.run([
                "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
                "-f", "lavfi", "-i", "color=c=blue:s=320x180:r=30:d=2",
                "-f", "lavfi", "-i", "sine=frequency=700:sample_rate=48000:duration=2",
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(video_b),
            ], check=True, capture_output=True, timeout=60)
            asset_a = _upload(client, pid, video_a, expected_revision=1, key="video-a")
            rev = _workspace(client, pid)["project"]["project_revision"]
            asset_b = _upload(client, pid, video_b, expected_revision=rev, key="video-b")
            get_status, initial = timeline_get(client, pid)
            add_status, added = timeline_command(
                client, pid, initial,
                [{"type": "add_clip", "track_id": "video-v1", "asset_id": asset_a["asset_id"]}],
                key="add-a",
            )
            video_id = clip_list(added["timeline"], "video")[0]["id"]
            group = clip_list(added["timeline"], "original")[0]["linked_group_id"]
            replace_status, replaced = timeline_command(
                client, pid, added,
                [{"type": "replace_clip", "clip_id": video_id, "asset_id": asset_b["asset_id"],
                  "link_mode": "current"}],
                key="replace-current-b",
            )
            before_video = clip_list(replaced["timeline"], "video")[0]
            before_audio = clip_list(replaced["timeline"], "original")[0]
            trim_status, trimmed = timeline_command(
                client, pid, replaced,
                [{"type": "trim_clip", "clip_id": video_id, "source_in": 1_000_000,
                  "source_out": 2_000_000, "link_mode": "linked"}],
                key="linked-trim-on-mixed-group",
            )
            after_video = clip_list(trimmed["timeline"], "video")[0] if trim_status == 200 else None
            after_audio = clip_list(trimmed["timeline"], "original")[0] if trim_status == 200 else None
            return {
                "git": git_state(),
                "assets": {
                    "A": {"asset_id": asset_a["asset_id"], "hash": asset_a["content_hash"]},
                    "B": {"asset_id": asset_b["asset_id"], "hash": asset_b["content_hash"]},
                },
                "after_replace_video_with_B_link_mode_current": {
                    "status": replace_status,
                    "video": {
                        "asset_id": before_video["asset_id"], "source_in": before_video["source_in"],
                        "source_out": before_video["source_out"], "linked_group_id": before_video["linked_group_id"],
                    },
                    "original_audio": {
                        "asset_id": before_audio["asset_id"], "source_in": before_audio["source_in"],
                        "source_out": before_audio["source_out"], "linked_group_id": before_audio["linked_group_id"],
                    },
                    "group_id": group,
                },
                "trim_video_B_source_1s_2s_link_mode_linked": {
                    "status": trim_status,
                    "error": None if trim_status == 200 else {"code": trimmed.get("code"), "message": trimmed.get("message")},
                    "video_after": None if after_video is None else {
                        "asset_id": after_video["asset_id"], "source_in": after_video["source_in"],
                        "source_out": after_video["source_out"], "duration_us": after_video["duration_us"],
                    },
                    "original_audio_after": None if after_audio is None else {
                        "asset_id": after_audio["asset_id"], "source_in": after_audio["source_in"],
                        "source_out": after_audio["source_out"], "duration_us": after_audio["duration_us"],
                    },
                    "audio_asset_is_still_A": after_audio is not None and after_audio["asset_id"] == asset_a["asset_id"],
                    "audio_source_range_rewritten_without_A_target": (
                        after_audio is not None and before_audio["source_in"] == 0
                        and after_audio["source_in"] == 1_000_000
                    ),
                },
            }
    finally:
        cleanup(tmp)


if __name__ == "__main__":
    emit("cross-asset-linked-source-rewrite", main())
