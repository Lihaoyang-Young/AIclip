"""Probe: loop flag allowed for video and linked trim extends video audio-mismatched."""
from __future__ import annotations

import subprocess

from contract_probe_common import (
    Provider,
    _client,
    _create_project,
    _csrf,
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


def make_audio(path) -> None:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=1",
        str(path),
    ], check=True, capture_output=True, timeout=60)


def main() -> dict:
    tmp = make_workdir("loop-video")
    try:
        app = make_app(tmp)
        client = _client(app)
        with client:
            _register(client, "ContractLoopVideo")
            project = _create_project(client, "ContractLoopVideo")
            pid = project["project_id"]
            video = _make_video(tmp / "one.mp4", duration=1)
            asset = _upload(client, pid, video, expected_revision=1, key="video-1")
            music_path = tmp / "music.wav"
            make_audio(music_path)
            rev = _workspace(client, pid)["project"]["project_revision"]
            music = _upload(client, pid, music_path, expected_revision=rev, media_type="audio", key="audio-1")
            status, current = timeline_get(client, pid)
            assert status == 200
            add_status, added = timeline_command(
                client, pid, current,
                [{"type": "add_clip", "track_id": "video-v1",
                  "asset_id": asset["asset_id"], "loop": True}],
                key="loop-video-add",
            )
            video_clip = clip_list(added["timeline"], "video")[0]
            original_clip = clip_list(added["timeline"], "original")[0]
            trim_status, trimmed = timeline_command(
                client, pid, added,
                [{"type": "trim_clip", "clip_id": video_clip["id"],
                  "timeline_end_us": 2_000_000, "link_mode": "linked"}],
                key="loop-video-extend",
            )
            trimmed_video = clip_list(trimmed["timeline"], "video")[0] if trim_status == 200 else None
            trimmed_original = clip_list(trimmed["timeline"], "original")[0] if trim_status == 200 else None
            # Contrast: ordinary (non-loop) music clip refuses timeline_end_us.
            add_music_status, with_music = timeline_command(
                client, pid, trimmed if trim_status == 200 else added,
                [{"type": "add_clip", "track_id": "audio-music",
                  "asset_id": music["asset_id"], "loop": False, "timeline_start": 3_000_000}],
                key="music-add-nonloop",
            )
            music_clip = clip_list(with_music["timeline"], "music")[0]
            music_trim_status, music_trim = timeline_command(
                client, pid, with_music,
                [{"type": "trim_clip", "clip_id": music_clip["id"],
                  "timeline_end_us": 4_000_000, "link_mode": "current"}],
                key="music-trim-nonloop",
            )
            return {
                "git": git_state(),
                "video_asset_duration_s": 1,
                "add_video_loop_true": {
                    "status": add_status,
                    "video_clip": {
                        "loop": video_clip["loop"],
                        "linked_group_id": video_clip["linked_group_id"],
                        "source_in": video_clip["source_in"],
                        "source_out": video_clip["source_out"],
                        "duration_us": video_clip["duration_us"],
                    },
                    "linked_original_audio": {
                        "loop": original_clip["loop"],
                        "linked_group_id": original_clip["linked_group_id"],
                        "duration_us": original_clip["duration_us"],
                    },
                },
                "trim_video_linked_timeline_end_2s": {
                    "status": trim_status,
                    "error": None if trim_status == 200 else {k: trimmed.get(k) for k in ("code", "message")},
                    "video": None if trimmed_video is None else {
                        "loop": trimmed_video["loop"], "duration_us": trimmed_video["duration_us"],
                        "timeline_start": trimmed_video["timeline_start"],
                    },
                    "linked_original_audio": None if trimmed_original is None else {
                        "loop": trimmed_original["loop"], "duration_us": trimmed_original["duration_us"],
                        "timeline_start": trimmed_original["timeline_start"],
                    },
                    "timeline_duration_us": trimmed["timeline"]["duration_us"] if trim_status == 200 else None,
                },
                "contrast_nonloop_music_trim": {
                    "add_status": add_music_status,
                    "add_music_loop": music_clip["loop"],
                    "trim_status": music_trim_status,
                    "error": None if music_trim_status == 200 else {
                        "code": music_trim.get("code"), "message": music_trim.get("message"),
                    },
                },
            }
    finally:
        cleanup(tmp)


if __name__ == "__main__":
    emit("loop-video-link-boundary", main())
