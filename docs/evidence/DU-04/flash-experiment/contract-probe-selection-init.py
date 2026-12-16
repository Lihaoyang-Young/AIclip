"""Probe: late selection vs read-only Timeline initialization and manual edit."""
from __future__ import annotations

from contract_probe_common import (
    Provider,
    _approve,
    _client,
    _create_assessment,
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
    job_by_id,
    make_app,
    make_workdir,
    timeline_command,
    timeline_get,
    worker,
)


def selection_job(client, project_id, status=None):
    jobs = [job for job in _workspace(client, project_id)["jobs"] if job["type"] == "selection"]
    if status is not None:
        jobs = [job for job in jobs if job["status"] == status]
    return jobs[-1]


def doc_counts(app, project_id):
    with app.state.database.read() as connection:
        rows = connection.execute(
            "SELECT kind, COUNT(*) AS n FROM project_documents WHERE project_id = ? GROUP BY kind ORDER BY kind",
            (project_id,),
        ).fetchall()
    return {row["kind"]: row["n"] for row in rows}


def scenario_a() -> dict:
    """Selection is queued while no Timeline exists; GET /timeline creates an empty revision."""
    tmp = make_workdir("selection-init")
    try:
        with Provider() as provider:
            app = make_app(tmp, provider)
            client = _client(app)
            w = worker(app)
            with client:
                _register(client, "ContractSelectInit")
                project = _create_project(client, "ContractSelectInit")
                pid = project["project_id"]
                video = _make_video(tmp / "one.mp4", duration=1)
                _upload(client, pid, video, expected_revision=1, key="video-1")
                _create_assessment(
                    client, pid, _workspace(client, pid)["assets"][0]["asset_id"],
                    key="assess-a", mode="collaborative", subtitles=True,
                )
                assert w.run_once() is True
                _approve(client, pid, "creation")
                queued = selection_job(client, pid, "queued")
                before = _workspace(client, pid)
                init_status, initialized = timeline_get(client, pid)
                assert init_status == 200, initialized
                calls_before = (provider.analysis_calls, provider.asr_calls)
                assert w.run_once() is True
                failed = job_by_id(client, pid, queued["job_id"])
                calls_after_failed = (provider.analysis_calls, provider.asr_calls)
                ws_after = _workspace(client, pid)
                timeline_after = ws_after["timeline"]
                # Retry the failed selection once: proves retry cannot recover this state.
                retry = client.post(
                    f"/api/projects/{pid}/jobs/{queued['job_id']}/retry",
                    json={"expected_revision": ws_after["project"]["project_revision"],
                          "idempotency_key": "retry-selection-init"},
                    headers=_csrf(client),
                )
                retry_body = retry.json()
                retry_ran = w.run_once() if retry.status_code in (200, 201) else None
                second = job_by_id(client, pid, retry_body["job_id"]) if retry.status_code in (200, 201) else None
                final_ws = _workspace(client, pid)
                approval_replay = client.post(
                    f"/api/projects/{pid}/plan-approvals",
                    json={
                        "milestone": "creation",
                        "plan_revision": final_ws["creation_plan_ref"]["revision"],
                        "plan_hash": final_ws["creation_plan_ref"]["hash"],
                        "expected_revision": final_ws["project"]["project_revision"],
                    },
                    headers=_csrf(client),
                )
                return {
                    "scenario": "A_readonly_GET_timeline_during_queued_selection",
                    "selection_job_id": queued["job_id"],
                    "selection_base_timeline_ref": {
                        k: v for k, v in before["timeline_ref"].items() if k in ("kind", "revision")
                    } if before.get("timeline_ref") else None,
                    "get_timeline_during_selection": {
                        "status": init_status,
                        "migrated": initialized["migrated"],
                        "timeline_revision": initialized["timeline"]["revision"],
                        "video_clip_count": len(clip_list(initialized["timeline"], "video")),
                        "project_revision": initialized["project_revision"],
                    },
                    "provider_calls_before_selection_worker": calls_before,
                    "selection_after_worker": {
                        "status": failed["status"],
                        "error_code": failed["error_code"],
                        "error_message": failed["error_message"],
                    },
                    "provider_calls_after_failed_selection": {
                        "analysis": calls_after_failed[0],
                        "asr": calls_after_failed[1],
                    },
                    "manual_state_after_failed_selection": {
                        "timeline_revision": timeline_after["revision"] if timeline_after else None,
                        "video_clip_count": len(clip_list(timeline_after, "video")) if timeline_after else None,
                        "edit_plan_ref": ws_after.get("edit_plan_ref"),
                        "documents": doc_counts(app, pid),
                    },
                    "retry_response_status": retry.status_code,
                    "retry_job_after_worker": None if second is None else {
                        "status": second["status"],
                        "error_code": second["error_code"],
                        "error_message": second["error_message"],
                    },
                    "retry_worker_ran": retry_ran,
                    "provider_calls_after_retry": {
                        "analysis": provider.analysis_calls,
                        "asr": provider.asr_calls,
                    },
                    "replayed_creation_approval_status": approval_replay.status_code,
                    "replayed_creation_approval_body": {
                        key: approval_replay.json().get(key) for key in ("code", "message", "current_revision")
                    },
                    "final_timeline_revision": (
                        final_ws["timeline"]["revision"] if final_ws.get("timeline") else None
                    ),
                }
    finally:
        cleanup(tmp)


def scenario_b() -> dict:
    """Manual edit during queued selection: old selection must fail without overwriting."""
    tmp = make_workdir("selection-manual-late")
    try:
        with Provider() as provider:
            app = make_app(tmp, provider)
            client = _client(app)
            w = worker(app)
            with client:
                _register(client, "ContractManualLate")
                project = _create_project(client, "ContractManualLate")
                pid = project["project_id"]
                video = _make_video(tmp / "one.mp4", duration=1)
                asset = _upload(client, pid, video, expected_revision=1, key="video-1")
                status, initial = timeline_get(client, pid)
                assert status == 200 and initial["timeline"]["revision"] == 1
                _create_assessment(
                    client, pid, asset["asset_id"],
                    key="assess-b", mode="collaborative", subtitles=True,
                )
                assert w.run_once() is True
                _approve(client, pid, "creation")
                queued = selection_job(client, pid, "queued")
                edit_status, edited = timeline_command(
                    client, pid, initial,
                    [{"type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"]}],
                    key="manual-before-selection",
                )
                assert edit_status == 200, edited
                calls_before = (provider.analysis_calls, provider.asr_calls)
                assert w.run_once() is True
                failed = job_by_id(client, pid, queued["job_id"])
                calls_after_failed = (provider.analysis_calls, provider.asr_calls)
                ws_after = _workspace(client, pid)
                timeline = ws_after["timeline"]
                return {
                    "scenario": "B_manual_edit_before_queued_selection_runs",
                    "selection_job_id": queued["job_id"],
                    "manual_edit_command_status": edit_status,
                    "timeline_after_manual_edit": {
                        "revision": edited["timeline"]["revision"],
                        "video_clip_count": len(clip_list(edited["timeline"], "video")),
                        "video_start": clip_list(edited["timeline"], "video")[0]["timeline_start"],
                    },
                    "provider_calls_before_selection_worker": calls_before,
                    "selection_after_worker": {
                        "status": failed["status"],
                        "error_code": failed["error_code"],
                        "error_message": failed["error_message"],
                    },
                    "provider_calls_after_failed_selection": {
                        "analysis": calls_after_failed[0],
                        "asr": calls_after_failed[1],
                    },
                    "final_state": {
                        "timeline_revision": timeline["revision"] if timeline else None,
                        "video_clip_count": len(clip_list(timeline, "video")) if timeline else None,
                        "video_start": clip_list(timeline, "video")[0]["timeline_start"] if timeline else None,
                        "edit_plan_ref": ws_after.get("edit_plan_ref"),
                        "documents": doc_counts(app, pid),
                    },
                }
    finally:
        cleanup(tmp)


if __name__ == "__main__":
    emit("selection-init-and-late-selection", {
        "git": git_state(),
        "scenario_a": scenario_a(),
        "scenario_b": scenario_b(),
    })
