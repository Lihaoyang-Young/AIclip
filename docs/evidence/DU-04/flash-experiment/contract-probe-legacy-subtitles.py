"""Probe: real DU-03 EditPlan (no captions in raw_plan) migration loses subtitles."""
from __future__ import annotations

import json
from dataclasses import asdict

from contract_probe_common import (
    Provider,
    _approve,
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
    job_by_id,
    make_app,
    make_workdir,
    timeline_get,
    worker,
)
from server.services import _json_dumps, _now_text
from core.pipeline import publish_plan
from core.schemas import Clip, EditPlan, RenderOptions, Source
from core.scene import load_skills


def main() -> dict:
    tmp = make_workdir("legacy-subtitles")
    try:
        with Provider() as provider:
            provider.asr_sentences = [{
                "begin_time": 0, "end_time": 900, "text": "Legacy dialogue", "sentence_end": True,
            }]
            app = make_app(tmp, provider)
            client = _client(app)
            w = worker(app)
            with client:
                _register(client, "ContractLegacySubs")
                project = _create_project(client, "ContractLegacySubs")
                pid = project["project_id"]
                video = _make_video(tmp / "legacy-real.mp4", duration=1)
                asset = _upload(client, pid, video, expected_revision=1, key="video-1")
                render_options = {
                    "subtitles": True, "keep_original": True, "fade": False, "music_asset_id": None,
                }
                skill_snapshot = asdict(load_skills()["campus"].customize(target_s=1))
                # Real DU-03 raw_plan is the analyzer response; captions were merged only at render time.
                raw_plan = json.dumps({
                    "tool": "assemble", "workflow_id": "campus_vlog_v1",
                    "clips": [{"source_id": "video_01", "start": 0, "end": 1, "reason": "legacy"}],
                })
                payload = {
                    "schema_version": 1, "workflow_id": "campus_vlog_v1", "revision": 1,
                    "clips": [{"source_id": "video_01", "start_us": 0, "end_us": 1_000_000, "reason": "legacy"}],
                    "repairs": [], "preferences": [],
                    "asset_bindings": [{
                        "source_id": "video_01", "asset_id": asset["asset_id"],
                        "content_hash": asset["content_hash"],
                    }],
                    "raw_plan": raw_plan,
                }
                ref = app.state.plan_service._ref("edit_plan", 1, payload)
                analysis_settings = {
                    "asset_ids": [asset["asset_id"]],
                    "skill_snapshot": skill_snapshot,
                    "render_options": render_options,
                    "mode": "collaborative",
                    "goal": "legacy goal",
                    "target_duration_us": 1_000_000,
                }
                with app.state.database.write() as connection:
                    current = connection.execute(
                        "SELECT * FROM projects WHERE project_id = ?", (pid,),
                    ).fetchone()
                    owner_id = current["owner_id"]
                    now = _now_text()
                    connection.execute(
                        "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
                        "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, 'edit_plan', 1, 1, ?, ?, ?, ?)",
                        (pid, owner_id, _json_dumps(payload), ref["hash"], now, now),
                    )
                    app.state.project_service._commit_index_and_state(
                        connection, current, name=current["name"], active_stage=current["active_stage"],
                        status=current["status"], now=now,
                        state_changes={
                            "edit_plan_ref": ref,
                            "export_settings": render_options,
                            "analysis_settings": analysis_settings,
                            "workflow_mode": "collaborative",
                            "workflow_stage": "cut_review",
                        },
                    )
                asr_before = provider.asr_calls
                status, migrated = timeline_get(client, pid)
                timeline = migrated.get("timeline") if status == 200 else None
                migration_summary = {
                    "status": status,
                    "migrated": migrated.get("migrated"),
                    "timeline_revision": timeline["revision"] if timeline else None,
                    "metadata": None if timeline is None else {
                        "origin": timeline["metadata"].get("origin"),
                        "subtitles_requested": timeline["metadata"].get("subtitles_requested"),
                        "asr_subtitles_imported": timeline["metadata"].get("asr_subtitles_imported"),
                        "warnings": timeline["metadata"].get("warnings"),
                    },
                    "subtitle_clips": [] if timeline is None else clip_list(timeline, "subtitle"),
                    "provider_asr_calls_after_migration": provider.asr_calls - asr_before,
                }
                approval = _approve(client, pid, "cut")
                jobs = _workspace(client, pid)["jobs"]
                render_job = next(job for job in jobs if job["type"] == "render" and job["status"] == "queued")
                with app.state.database.read() as connection:
                    row = connection.execute(
                        "SELECT input_json FROM jobs WHERE job_id = ?", (render_job["job_id"],),
                    ).fetchone()
                    frozen = json.loads(row["input_json"])
                assert w.run_once() is True
                finished = job_by_id(client, pid, render_job["job_id"])
                new_render = {
                    "cut_approval_approved": approval.get("approved"),
                    "input_has_timeline_ref": "timeline_ref" in frozen,
                    "input_has_edit_plan_ref": "edit_plan_ref" in frozen,
                    "job_status": finished["status"],
                    "job_error_code": finished["error_code"],
                    "result_subtitles_vtt": (finished["result"] or {}).get("subtitles_vtt"),
                    "result_warnings": (finished["result"] or {}).get("warnings"),
                    "provider_asr_calls_after_render_attempt": provider.asr_calls - asr_before,
                }
                # Control: retained DU-03 render adapter (core.pipeline.publish_plan, transcribe at render).
                media_path, asset_row = app.state.asset_service.media_path(owner_id, pid, asset["asset_id"])
                probe = json.loads(asset_row["probe_json"])
                source = Source(
                    "video_01", media_path,
                    duration_s=float(probe["video_end_us"]) / 1_000_000,
                    has_audio=bool(probe["has_audio"]),
                    video_start_s=float(probe["video_start_us"]) / 1_000_000,
                    video_stream_index=int(probe["video_stream_index"]),
                    audio_stream_index=int(probe["audio_stream_index"]) if probe["audio_stream_index"] is not None else None,
                )
                old_plan = EditPlan(
                    "campus_vlog_v1",
                    (Clip("video_01", 0.0, 1.0, "legacy"),),
                )
                old_dir = tmp / "old-adapter-render"
                old_dir.mkdir(parents=True, exist_ok=True)
                asr_before_old = provider.asr_calls
                old_result = publish_plan(
                    old_plan, [source], old_dir, RenderOptions(subtitles=True),
                    transcribe=True,
                    asr_config={
                        "api_key": "offline-test-key",
                        "api_url": provider.asr_url,
                        "allow_dotenv": False,
                    },
                )
                old_control = {
                    # publish_plan does not return RenderOptions? result has subtitles_vtt/warnings.
                    "status": old_result.status,
                    "subtitles_vtt": old_result.subtitles_vtt,
                    "warnings": list(old_result.warnings),
                    "provider_asr_calls_added": provider.asr_calls - asr_before_old,
                }
                return {
                    "git": git_state(),
                    "real_du03_raw_plan_contains_captions": "captions" in json.loads(raw_plan),
                    "migration": migration_summary,
                    "new_cut_render_from_migrated_timeline": new_render,
                    "old_adapter_control_same_plan_and_options": old_control,
                }
    finally:
        cleanup(tmp)


if __name__ == "__main__":
    emit("legacy-subtitles-migration", main())
