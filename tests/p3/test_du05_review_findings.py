"""DU-05 R1 review finding regressions (E1/E2/E5/E6), repeatable and offline.

These tests reproduce the independent Reviewer experiments against the fixed
product.  No paid provider, old .env key or private media is used.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from server.app import create_app
from tests.p3.test_du03_workflow import _approve
from tests.p3.test_du04_legacy_subtitles import _legacy_project
from tests.p3.test_du05 import (
    AgentProvider,
    _add,
    _agent_task,
    _clips,
    _client,
    _command,
    _context,
    _csrf,
    _decode,
    _doc_payloads,
    _history,
    _job_by_id,
    _prepare_stack,
    _probe,
    _project_get,
    _set_stage,
    _timeline,
    _worker,
    _workspace,
)


def _agent_create(
    client: Any, project_id: str, *, instruction: str, context: dict[str, Any],
    expected_revision: int, key: str,
) -> Any:
    return client.post(
        f"/api/projects/{project_id}/agent-tasks",
        json={
            "instruction": instruction, "context": context,
            "expected_revision": expected_revision, "idempotency_key": key,
        },
        headers=_csrf(client),
    )


def test_review_e1_agent_task_project_expected_revision_cas_and_idempotency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewE1",
        )
        with client:
            project = _project_get(client, project_id)
            base_project_rev = project["project_revision"]
            timeline = current["timeline"]
            context = _context(project_id, timeline["revision"])
            first = _agent_create(
                client, project_id, instruction="优先幂等重放",
                context=context, expected_revision=base_project_rev, key="e1-first",
            )
            assert first.status_code == 202, first.text
            first_job = first.json()["job"]["job_id"]
            # Project rename advances project_revision (timeline revision stays unchanged).
            rename = client.patch(
                f"/api/projects/{project_id}",
                json={"name": "重命名后项目", "expected_revision": base_project_rev},
                headers=_csrf(client),
            )
            assert rename.status_code == 200, rename.text
            new_project_rev = rename.json()["project_revision"]
            assert new_project_rev == base_project_rev + 1
            # Idempotent replay with the same body/key still returns the original Job even
            # though project_revision advanced; it must not be blocked by CAS first.
            replay = _agent_create(
                client, project_id, instruction="优先幂等重放",
                context=context, expected_revision=base_project_rev, key="e1-first",
            )
            assert replay.status_code == 200, replay.text
            assert replay.json()["created"] is False
            assert replay.json()["job"]["job_id"] == first_job
            # Same key with a different body is an idempotency conflict.
            changed = _agent_create(
                client, project_id, instruction="不同的请求体",
                context=context, expected_revision=base_project_rev, key="e1-first",
            )
            assert changed.status_code == 409
            assert changed.json()["code"] == "idempotency_conflict"
            # New keys must honor project expected_revision CAS (stale and future both 409).
            stale = _agent_create(
                client, project_id, instruction="陈旧项目版本",
                context=context, expected_revision=base_project_rev, key="e1-stale",
            )
            assert stale.status_code == 409, stale.text
            assert stale.json()["code"] == "revision_conflict"
            assert stale.json()["current_revision"] == new_project_rev
            future = _agent_create(
                client, project_id, instruction="未来项目版本",
                context=context, expected_revision=999_999, key="e1-future",
            )
            assert future.status_code == 409, future.text
            assert future.json()["code"] == "revision_conflict"
            assert future.json()["current_revision"] == new_project_rev
            # Current project_revision is accepted.
            ok = _agent_create(
                client, project_id, instruction="当前项目版本",
                context=context, expected_revision=new_project_rev, key="e1-current",
            )
            assert ok.status_code == 202, ok.text
            jobs = [job for job in _workspace(client, project_id)["jobs"] if job["type"] == "agent_edit"]
            assert {job["job_id"] for job in jobs} == {first_job, ok.json()["job"]["job_id"]}
            assert provider.agent_calls == 0
            assert worker.run_once() is True


def test_review_e2_loop_music_duration_protection_and_agent_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewE2", videos=1, audio=True,
        )
        with client:
            video_asset = next(asset for asset in assets if asset["media_type"] == "video")
            audio_asset = next(asset for asset in assets if asset["media_type"] == "audio")
            # Ordinary non-loop Clip trims still protect source fields only (no blanket duration_us).
            current = _add(client, project_id, current, video_asset, key="e2-add-video")
            video = _clips(current["timeline"], "video")[0]
            current = _command(client, project_id, current, [{
                "type": "trim_clip", "clip_id": video["id"],
                "source_out": 1_000_000, "link_mode": "current",
            }], key="e2-manual-video")
            video_after = _clips(current["timeline"], "video")[0]
            assert video_after["protected_properties"] == ["source_out"]
            assert "duration_us" not in video_after["protected_properties"]
            assert video_after["duration_us"] == 1_000_000
            # Looping music: source range and independent output duration edited together.
            current = _command(client, project_id, current, [{
                "type": "add_clip", "track_id": "audio-music",
                "asset_id": audio_asset["asset_id"], "timeline_start": 0, "loop": True,
            }], key="e2-add-loop")
            music = _clips(current["timeline"], "music")[0]
            manual = _command(client, project_id, current, [{
                "type": "trim_clip", "clip_id": music["id"],
                "source_in": 100_000, "source_out": 900_000,
                "timeline_end_us": 2_500_000, "link_mode": "current",
            }], key="e2-manual-both")
            after_manual = _clips(manual["timeline"], "music")[0]
            assert (after_manual["source_in"], after_manual["source_out"], after_manual["duration_us"]) == (
                100_000, 900_000, 2_500_000,
            )
            assert after_manual["protected_properties"] == ["duration_us", "source_in", "source_out"]

            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": music["id"],
                "timeline_end_us": 3_500_000, "link_mode": "current",
            }]
            project = _project_get(client, project_id)
            task = _agent_create(
                client, project_id, instruction="只改循环输出时长",
                context=_context(
                    project_id, manual["timeline"]["revision"],
                    selected=[music["id"]], track="audio-music",
                ),
                expected_revision=project["project_revision"], key="e2-agent-duration",
            )
            assert task.status_code == 202, task.text
            job_id = task.json()["job"]["job_id"]
            assert worker.run_once() is True
            ws = _workspace(client, project_id)
            job = _job_by_id(ws, job_id)
            assert job["status"] == "waiting_approval", job
            conflicts = job["result"]["conflicts"]
            assert [(c["clip_id"], c["property"], c["old_value"], c["new_value"]) for c in conflicts] == [
                (music["id"], "duration_us", 2_500_000, 3_500_000),
            ]
            assert ws["timeline"]["revision"] == manual["timeline"]["revision"]
            assert _clips(ws["timeline"], "music")[0]["duration_us"] == 2_500_000
            assert _doc_payloads(app, project_id, "authorization") == []
            approve = client.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": manual["timeline"]["id"],
                    "expected_revision": manual["timeline"]["revision"],
                    "job_id": job_id,
                    "grants": [{"clip_id": music["id"], "property": "duration_us"}],
                    "idempotency_key": "e2-approve-duration",
                },
                headers=_csrf(client),
            )
            assert approve.status_code == 201, approve.text
            body = approve.json()
            applied_music = _clips(body["timeline"], "music")[0]
            assert (applied_music["source_in"], applied_music["source_out"], applied_music["duration_us"]) == (
                100_000, 900_000, 3_500_000,
            )
            assert len(body["authorizations"]) == 1
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 1


def test_review_e2_loop_multicommand_batch_protection_undo_and_single_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewE2Batch", videos=0, audio=True,
        )
        with client:
            audio_asset = next(asset for asset in assets if asset["media_type"] == "audio")
            added = _command(client, project_id, current, [{
                "type": "add_clip", "track_id": "audio-music",
                "asset_id": audio_asset["asset_id"], "timeline_start": 0, "loop": True,
            }], key="e2b-add-loop")
            music = _clips(added["timeline"], "music")[0]
            # Two separate trim commands in one manual batch change the source range and the
            # independent looping output duration; all three fields must be protected.
            manual = _command(client, project_id, added, [
                {
                    "type": "trim_clip", "clip_id": music["id"],
                    "source_in": 100_000, "source_out": 900_000, "link_mode": "current",
                },
                {
                    "type": "trim_clip", "clip_id": music["id"],
                    "timeline_end_us": 2_500_000, "link_mode": "current",
                },
            ], key="e2b-manual-batch")
            after_manual = _clips(manual["timeline"], "music")[0]
            assert (after_manual["source_in"], after_manual["source_out"], after_manual["duration_us"]) == (
                100_000, 900_000, 2_500_000,
            )
            assert after_manual["protected_properties"] == ["duration_us", "source_in", "source_out"]
            # The add_clip above and this two-command batch are each one manual step.
            assert [entry["kind"] for entry in manual["history"]["undo_stack"]] == ["manual", "manual"]

            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": music["id"],
                "timeline_end_us": 3_500_000, "link_mode": "current",
            }]
            project = _project_get(client, project_id)
            task = _agent_create(
                client, project_id, instruction="批处理后只改循环输出时长",
                context=_context(
                    project_id, manual["timeline"]["revision"],
                    selected=[music["id"]], track="audio-music",
                ),
                expected_revision=project["project_revision"], key="e2b-agent-duration",
            )
            assert task.status_code == 202, task.text
            job_id = task.json()["job"]["job_id"]
            assert worker.run_once() is True
            job = _job_by_id(_workspace(client, project_id), job_id)
            assert job["status"] == "waiting_approval", job
            assert [
                (c["clip_id"], c["property"], c["old_value"], c["new_value"])
                for c in job["result"]["conflicts"]
            ] == [(music["id"], "duration_us", 2_500_000, 3_500_000)]
            assert _clips(_workspace(client, project_id)["timeline"], "music")[0]["duration_us"] == 2_500_000
            assert _doc_payloads(app, project_id, "authorization") == []

            grant = [{"clip_id": music["id"], "property": "duration_us"}]

            def approve(key: str, expected_status: int = 201) -> Any:
                response = client.post(
                    f"/api/projects/{project_id}/authorizations",
                    json={
                        "timeline_id": manual["timeline"]["id"],
                        "expected_revision": manual["timeline"]["revision"],
                        "job_id": job_id, "grants": grant, "idempotency_key": key,
                    },
                    headers=_csrf(client),
                )
                assert response.status_code == expected_status, response.text
                return response.json()

            approved = approve("e2b-approve-duration")
            assert approved["new_revision"] == manual["timeline"]["revision"] + 1
            applied = _clips(approved["timeline"], "music")[0]
            assert (applied["source_in"], applied["source_out"], applied["duration_us"]) == (
                100_000, 900_000, 3_500_000,
            )
            assert len(approved["authorizations"]) == 1
            assert approved["authorizations"][0]["status"] == "consumed"
            assert [entry["kind"] for entry in _history(client, project_id)["undo_stack"]] == [
                "manual", "manual", "agent",
            ]
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 1

            # Same-key replay after revision advances returns the original response without
            # consuming a second authorization or touching the Timeline.
            replay = approve("e2b-approve-duration", expected_status=200)
            assert replay["created"] is False
            assert replay["transaction_id"] == approved["transaction_id"]
            assert replay["new_revision"] == approved["new_revision"]
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 1
            assert len(_doc_payloads(app, project_id, "authorization")) == 1
            # A new key cannot approve the consumed proposal again.
            again = approve("e2b-approve-again", expected_status=409)
            assert again["code"] in {"revision_conflict", "proposal_not_pending", "proposal_stale"}
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 1

            # One undo reverses the whole Agent batch to the manual state; redo re-applies it.
            undone = _command(
                client, project_id, {"timeline": approved["timeline"]},
                [{"type": "undo"}], key="e2b-undo-agent",
            )
            assert undone["new_revision"] == approved["new_revision"] + 1
            undone_music = _clips(undone["timeline"], "music")[0]
            assert (undone_music["source_in"], undone_music["source_out"], undone_music["duration_us"]) == (
                100_000, 900_000, 2_500_000,
            )
            assert [entry["kind"] for entry in undone["history"]["undo_stack"]] == ["manual", "manual"]
            assert [entry["kind"] for entry in undone["history"]["redo_stack"]] == ["agent"]
            redone = _command(
                client, project_id, {"timeline": undone["timeline"]},
                [{"type": "redo"}], key="e2b-redo-agent",
            )
            assert redone["new_revision"] == undone["new_revision"] + 1
            redone_music = _clips(redone["timeline"], "music")[0]
            assert (redone_music["source_in"], redone_music["source_out"], redone_music["duration_us"]) == (
                100_000, 900_000, 3_500_000,
            )
            assert [entry["kind"] for entry in redone["history"]["undo_stack"]] == [
                "manual", "manual", "agent",
            ]
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 1


def test_review_e5_atomic_waiting_approval_rechecks_revision_after_dry_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewE5",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="e5-add")
            audio = _clips(current["timeline"], "original")[0]
            current = _command(client, project_id, current, [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.4, "muted": False,
            }], key="e5-manual-volume")
            base_timeline = current["timeline"]
            base_rev = base_timeline["revision"]
            provider.agent_commands = [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.2}]
            project = _project_get(client, project_id)

            dryrun_done = threading.Event()
            allow_wait_transition = threading.Event()
            paused_once = {"value": False}
            timelines = app.state.timeline_service
            original_prepare = timelines.prepare_agent_batch

            def paused_prepare(*args: Any, **kwargs: Any) -> Any:
                result = original_prepare(*args, **kwargs)
                if not paused_once["value"]:
                    paused_once["value"] = True
                    dryrun_done.set()
                    assert allow_wait_transition.wait(20)
                return result

            timelines.prepare_agent_batch = paused_prepare  # type: ignore[method-assign]
            try:
                task = _agent_create(
                    client, project_id, instruction="保护音量待批准",
                    context=_context(
                        project_id, base_rev, selected=[audio["id"]], track="audio-original",
                    ),
                    expected_revision=project["project_revision"], key="e5-task",
                )
                assert task.status_code == 202, task.text
                job_id = task.json()["job"]["job_id"]
                worker_result: list[Any] = []
                thread = threading.Thread(target=lambda: worker_result.append(worker.run_once()), daemon=True)
                thread.start()
                assert dryrun_done.wait(20), "Agent dry-run pause was not reached"
                # Manual edit occurs after dry-run computed conflicts but before the job's
                # waiting_approval transition commits.
                manual = _command(
                    client, project_id, {"timeline": base_timeline}, [{
                        "type": "set_audio", "clip_id": audio["id"], "volume": 0.5, "muted": False,
                    }], key="e5-manual-during-race",
                )
                assert manual["new_revision"] == base_rev + 1
                allow_wait_transition.set()
                thread.join(20)
                assert worker_result == [True]
            finally:
                timelines.prepare_agent_batch = original_prepare  # type: ignore[method-assign]

            ws = _workspace(client, project_id)
            job = _job_by_id(ws, job_id)
            assert job["status"] == "cancelled", job
            assert job["error_code"] == "proposal_stale", job
            assert job["result"] is None
            assert ws["timeline"]["revision"] == base_rev + 1
            assert _clips(ws["timeline"], "original")[0]["volume"] == 0.5
            assert _doc_payloads(app, project_id, "authorization") == []
            assert _doc_payloads(app, project_id, "authorization_consumption") == []
            stale_old_rev = client.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": base_timeline["id"], "expected_revision": base_rev,
                    "job_id": job_id, "grants": [{"clip_id": audio["id"], "property": "volume"}],
                    "idempotency_key": "e5-approve-old-revision",
                },
                headers=_csrf(client),
            )
            assert stale_old_rev.status_code == 409
            assert stale_old_rev.json()["code"] == "revision_conflict"
            assert stale_old_rev.json()["current_revision"] == base_rev + 1
            stale_cancelled = client.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": base_timeline["id"], "expected_revision": base_rev + 1,
                    "job_id": job_id, "grants": [{"clip_id": audio["id"], "property": "volume"}],
                    "idempotency_key": "e5-approve-cancelled-job",
                },
                headers=_csrf(client),
            )
            assert stale_cancelled.status_code == 409
            assert stale_cancelled.json()["code"] == "proposal_stale"
            assert _doc_payloads(app, project_id, "authorization") == []

            # Undo and redo also invalidate any waiting proposal atomically (never stale
            # waiting_approval after the revision moves in either direction).
            def waiting_proposal(key: str) -> str:
                proj = _project_get(client, project_id)
                current_ws = _workspace(client, project_id)
                tl = current_ws["timeline"]
                resp = _agent_create(
                    client, project_id, instruction="等待批准",
                    context=_context(project_id, tl["revision"], selected=[audio["id"]], track="audio-original"),
                    expected_revision=proj["project_revision"], key=key,
                )
                assert resp.status_code == 202, resp.text
                job = resp.json()["job"]["job_id"]
                assert worker.run_once() is True
                waiting = _job_by_id(_workspace(client, project_id), job)
                assert waiting["status"] == "waiting_approval", waiting
                return job

            job_undo = waiting_proposal("e5-wait-before-undo")
            undone = _command(
                client, project_id, _workspace(client, project_id),
                [{"type": "undo"}], key="e5-undo-invalidates",
            )
            assert undone["new_revision"] == base_rev + 2
            stale_undo_job = _job_by_id(_workspace(client, project_id), job_undo)
            assert stale_undo_job["status"] == "cancelled"
            assert stale_undo_job["error_code"] == "proposal_stale"
            assert stale_undo_job["result"] is None
            job_redo = waiting_proposal("e5-wait-before-redo")
            redone = _command(
                client, project_id, _workspace(client, project_id),
                [{"type": "redo"}], key="e5-redo-invalidates",
            )
            assert redone["new_revision"] == base_rev + 3
            stale_redo_job = _job_by_id(_workspace(client, project_id), job_redo)
            assert stale_redo_job["status"] == "cancelled"
            assert stale_redo_job["error_code"] == "proposal_stale"
            assert stale_redo_job["result"] is None
            assert _doc_payloads(app, project_id, "authorization") == []


def test_review_e5_waiting_approval_atomic_checks_cancel_during_dry_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewE5Cancel",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="e5c-add")
            audio = _clips(current["timeline"], "original")[0]
            current = _command(client, project_id, current, [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.4, "muted": False,
            }], key="e5c-manual-volume")
            timeline = current["timeline"]
            provider.agent_commands = [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.2}]
            project = _project_get(client, project_id)
            dryrun_done = threading.Event()
            allow = threading.Event()
            paused_once = {"value": False}
            timelines = app.state.timeline_service
            original = timelines.prepare_agent_batch

            def paused(*args: Any, **kwargs: Any) -> Any:
                result = original(*args, **kwargs)
                if not paused_once["value"]:
                    paused_once["value"] = True
                    dryrun_done.set()
                    assert allow.wait(20)
                return result

            timelines.prepare_agent_batch = paused  # type: ignore[method-assign]
            try:
                task = _agent_create(
                    client, project_id, instruction="取消待批准",
                    context=_context(
                        project_id, timeline["revision"], selected=[audio["id"]], track="audio-original",
                    ),
                    expected_revision=project["project_revision"], key="e5c-task",
                )
                job_id = task.json()["job"]["job_id"]
                results: list[Any] = []
                thread = threading.Thread(target=lambda: results.append(worker.run_once()), daemon=True)
                thread.start()
                assert dryrun_done.wait(20)
                cancel = client.post(f"/api/projects/{project_id}/jobs/{job_id}/cancel", headers=_csrf(client))
                assert cancel.status_code == 200
                assert cancel.json()["cancel_requested"] is True
                allow.set()
                thread.join(20)
                assert results == [True]
            finally:
                timelines.prepare_agent_batch = original  # type: ignore[method-assign]
            ws = _workspace(client, project_id)
            job = _job_by_id(ws, job_id)
            assert job["status"] == "cancelled"
            assert job["error_code"] == "cancelled"
            assert job["result"] is None
            assert ws["timeline"]["revision"] == timeline["revision"]
            assert _clips(ws["timeline"], "original")[0]["volume"] == 0.4
            assert _doc_payloads(app, project_id, "authorization") == []



def test_review_e5_waiting_approval_fences_lost_lease_during_dry_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewE5Lease",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="e5l-add")
            audio = _clips(current["timeline"], "original")[0]
            current = _command(client, project_id, current, [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.4, "muted": False,
            }], key="e5l-manual-volume")
            timeline = current["timeline"]
            provider.agent_commands = [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.2,
            }]
            project = _project_get(client, project_id)
            dryrun_done = threading.Event()
            allow = threading.Event()
            paused_once = {"value": False}
            timelines = app.state.timeline_service
            original = timelines.prepare_agent_batch

            def paused(*args: Any, **kwargs: Any) -> Any:
                result = original(*args, **kwargs)
                if not paused_once["value"]:
                    paused_once["value"] = True
                    dryrun_done.set()
                    assert allow.wait(20)
                return result

            timelines.prepare_agent_batch = paused  # type: ignore[method-assign]
            try:
                task = _agent_create(
                    client, project_id, instruction="租约丢失不得进入待批准",
                    context=_context(
                        project_id, timeline["revision"],
                        selected=[audio["id"]], track="audio-original",
                    ),
                    expected_revision=project["project_revision"], key="e5l-task",
                )
                assert task.status_code == 202, task.text
                job_id = task.json()["job"]["job_id"]
                results: list[Any] = []
                thread = threading.Thread(
                    target=lambda: results.append(worker.run_once()), daemon=True,
                )
                thread.start()
                assert dryrun_done.wait(20), "Agent dry-run pause was not reached"
                # Simulate a lease takeover/reclaim while the old worker is between dry-run
                # and the waiting_approval write (new owner + generation).
                with app.state.database.write(immediate=True) as connection:
                    row = connection.execute(
                        "SELECT lease_owner, lease_generation FROM jobs WHERE job_id = ?",
                        (job_id,),
                    ).fetchone()
                    assert row is not None and row["lease_owner"] is not None
                    updated = connection.execute(
                        "UPDATE jobs SET lease_owner = 'other-worker', lease_generation = ? "
                        "WHERE job_id = ? AND status = 'running' AND lease_owner = ? "
                        "AND lease_generation = ?",
                        (
                            int(row["lease_generation"]) + 1, job_id,
                            row["lease_owner"], int(row["lease_generation"]),
                        ),
                    )
                    assert updated.rowcount == 1
                allow.set()
                thread.join(20)
                assert results == [True]
            finally:
                timelines.prepare_agent_batch = original  # type: ignore[method-assign]

            with app.state.database.read() as connection:
                raw = connection.execute(
                    "SELECT status, lease_owner, lease_generation, result_json, error_code "
                    "FROM jobs WHERE job_id = ?", (job_id,),
                ).fetchone()
            assert raw is not None
            assert raw["status"] == "running"
            assert raw["lease_owner"] == "other-worker"
            assert raw["result_json"] is None
            assert raw["error_code"] is None
            ws = _workspace(client, project_id)
            job = _job_by_id(ws, job_id)
            assert job["status"] == "running"
            assert job["result"] is None
            assert ws["timeline"]["revision"] == timeline["revision"]
            assert _clips(ws["timeline"], "original")[0]["volume"] == 0.4
            assert _doc_payloads(app, project_id, "authorization") == []
            assert _doc_payloads(app, project_id, "authorization_consumption") == []
            # No stale proposal exists to approve while the fencing owner is different.
            approve = client.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": timeline["id"], "expected_revision": timeline["revision"],
                    "job_id": job_id, "grants": [{"clip_id": audio["id"], "property": "volume"}],
                    "idempotency_key": "e5l-approve",
                },
                headers=_csrf(client),
            )
            assert approve.status_code == 409
            assert approve.json()["code"] == "proposal_not_pending"
            assert _doc_payloads(app, project_id, "authorization") == []


def test_review_e6_legacy_subtitle_recovery_rebases_history_and_preserves_subtitles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-test-key")
        monkeypatch.setenv("AICLIP_API_URL", provider.analysis_url)
        monkeypatch.setenv("AICLIP_ASR_API_URL", provider.asr_url)
        monkeypatch.setenv("AICLIP_PROVIDER_ALLOW_LOOPBACK", "1")
        monkeypatch.setenv("AICLIP_JOB_HEARTBEAT_SECONDS", "0.1")
        monkeypatch.setenv("AICLIP_JOB_LEASE_SECONDS", "10")
        monkeypatch.setenv("AICLIP_WORKER_POLL_SECONDS", "0.05")
        app = create_app(
            web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
        )
        client = _client(app)
        worker = _worker(app)
        with client:
            pid = _legacy_project(app, client, tmp_path)
            migrated = _timeline(client, pid)
            migrated_tl = migrated["timeline"]
            assert migrated_tl["metadata"]["legacy_subtitles_pending"] is True
            assert migrated_tl["revision"] == 1
            _approve(client, pid, "cut")
            audio = _clips(migrated_tl, "original")[0]
            edited = _command(client, pid, migrated, [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.5, "muted": False,
            }], key="e6-manual-before-restore")
            assert edited["new_revision"] == 2
            # Original frozen subtitle job fails due to the manual edit; it must not overwrite it.
            assert worker.run_once() is True
            ws_after_conflict = _workspace(client, pid)
            frozen_jobs = [
                job for job in ws_after_conflict["jobs"]
                if job["type"] == "timeline_subtitles" and job["attempt"] == 1
            ]
            assert any(
                job["status"] == "failed" and job["error_code"] == "timeline_conflict"
                for job in frozen_jobs
            ), json.dumps([job for job in ws_after_conflict["jobs"] if job["type"] == "timeline_subtitles"], ensure_ascii=False)
            assert _timeline(client, pid)["timeline"]["revision"] == 2

            recovery = client.post(
                f"/api/projects/{pid}/subtitle-recovery-jobs",
                json={
                    "timeline_id": edited["timeline"]["id"], "expected_revision": 2,
                    "idempotency_key": "e6-recovery",
                },
                headers=_csrf(client),
            )
            assert recovery.status_code == 202, recovery.text
            recovery_job_id = recovery.json()["job"]["job_id"]
            replay = client.post(
                f"/api/projects/{pid}/subtitle-recovery-jobs",
                json={
                    "timeline_id": edited["timeline"]["id"], "expected_revision": 2,
                    "idempotency_key": "e6-recovery",
                },
                headers=_csrf(client),
            )
            assert replay.status_code == 200, replay.text
            assert replay.json()["created"] is False
            assert replay.json()["job"]["job_id"] == recovery_job_id
            asr_calls_before = provider.asr_calls
            assert worker.run_once() is True
            assert provider.asr_calls == asr_calls_before + 1
            restored = _timeline(client, pid)
            restored_tl = restored["timeline"]
            assert restored_tl["revision"] == 3
            assert restored_tl["metadata"]["legacy_subtitles_pending"] is False
            restored_cues = _clips(restored_tl, "subtitle")
            assert len(restored_cues) == 1
            assert restored_cues[0]["text"] == "Test dialogue"
            assert _clips(restored_tl, "original")[0]["volume"] == 0.5

            # Recovery is audited as a system transaction and rebases retained history
            # snapshots; it is not itself an undo step and does not drop manual history.
            history = _history(client, pid)
            assert [entry["kind"] for entry in history["undo_stack"]] == ["manual"]
            assert history["can_undo"] is True and history["can_redo"] is False
            assert history["transactions"][0]["kind"] == "recovery"
            assert history["transactions"][0]["revision_before"] == 2
            assert history["transactions"][0]["revision_after"] == 3
            receipts = _doc_payloads(app, pid, "timeline_command")
            recovery_receipts = [receipt for receipt in receipts if receipt.get("kind") == "recovery"]
            assert len(recovery_receipts) == 1
            assert recovery_receipts[0]["new_revision"] == 3
            assert recovery_receipts[0]["before_ref"]["revision"] == 2
            assert recovery_receipts[0]["after_ref"]["revision"] == 3
            assert recovery_receipts[0]["job_id"] == recovery_job_id
            history_snapshots = _doc_payloads(app, pid, "timeline_history")
            assert len(history_snapshots) == 2  # manual before_ref + after_ref rebased
            for snapshot in history_snapshots:
                assert snapshot["metadata"]["legacy_subtitles_pending"] is False
                assert [clip["text"] for clip in _clips(snapshot, "subtitle")] == ["Test dialogue"]

            # Undo the manual volume edit: restored subtitles stay, pending stays false and
            # export is allowed (never the old 409 legacy_subtitles_pending regression).
            undo1 = _command(client, pid, restored, [{"type": "undo"}], key="e6-undo-volume")
            assert undo1["new_revision"] == 4
            undone_tl = undo1["timeline"]
            assert undone_tl["metadata"]["legacy_subtitles_pending"] is False
            assert [clip["text"] for clip in _clips(undone_tl, "subtitle")] == ["Test dialogue"]
            assert _clips(undone_tl, "original")[0]["volume"] == 1.0
            assert [entry["kind"] for entry in undo1["history"]["undo_stack"]] == []
            assert [entry["kind"] for entry in undo1["history"]["redo_stack"]] == ["manual"]
            export_after_undo = client.post(
                f"/api/projects/{pid}/export-jobs",
                json={
                    "timeline_id": undone_tl["id"], "expected_revision": 4,
                    "idempotency_key": "e6-export-after-undo-volume",
                },
                headers=_csrf(client),
            )
            assert export_after_undo.status_code == 202, export_after_undo.text
            cancel_export = client.post(
                f"/api/projects/{pid}/jobs/{export_after_undo.json()['job']['job_id']}/cancel",
                headers=_csrf(client),
            )
            assert cancel_export.status_code == 200
            assert cancel_export.json()["status"] == "cancelled"

            # Redo restores only the manual volume change and still keeps subtitles.
            redo1 = _command(client, pid, undo1, [{"type": "redo"}], key="e6-redo-volume")
            assert redo1["new_revision"] == 5
            assert redo1["timeline"]["metadata"]["legacy_subtitles_pending"] is False
            assert [clip["text"] for clip in _clips(redo1["timeline"], "subtitle")] == ["Test dialogue"]
            assert _clips(redo1["timeline"], "original")[0]["volume"] == 0.5
            assert redo1["history"]["can_redo"] is False

            # Undo again, then a new manual edit clears redo while keeping restored subtitles.
            undo2 = _command(client, pid, redo1, [{"type": "undo"}], key="e6-undo-volume-2")
            assert undo2["new_revision"] == 6
            assert undo2["timeline"]["metadata"]["legacy_subtitles_pending"] is False
            assert len(_clips(undo2["timeline"], "subtitle")) == 1
            assert undo2["history"]["can_redo"] is True
            new_edit = _command(client, pid, undo2, [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.6, "muted": False,
            }], key="e6-new-manual-branch")
            assert new_edit["new_revision"] == 7
            assert new_edit["history"]["can_redo"] is False
            assert new_edit["timeline"]["metadata"]["legacy_subtitles_pending"] is False
            assert [clip["text"] for clip in _clips(new_edit["timeline"], "subtitle")] == ["Test dialogue"]
            assert _clips(new_edit["timeline"], "original")[0]["volume"] == 0.6
            assert [entry["kind"] for entry in new_edit["history"]["undo_stack"]] == ["manual"]
            assert any(entry["kind"] == "recovery" for entry in new_edit["history"]["transactions"])
            assert provider.asr_calls == asr_calls_before + 1


def test_review_e6_recovery_mixed_history_restart_export_and_old_artifact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        monkeypatch.setenv("DASHSCOPE_API_KEY", "offline-test-key")
        monkeypatch.setenv("AICLIP_API_URL", provider.analysis_url)
        monkeypatch.setenv("AICLIP_ASR_API_URL", provider.asr_url)
        monkeypatch.setenv("AICLIP_PROVIDER_ALLOW_LOOPBACK", "1")
        monkeypatch.setenv("AICLIP_JOB_HEARTBEAT_SECONDS", "0.1")
        monkeypatch.setenv("AICLIP_JOB_LEASE_SECONDS", "10")
        monkeypatch.setenv("AICLIP_WORKER_POLL_SECONDS", "0.05")
        app = create_app(
            web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
        )
        client = _client(app)
        worker = _worker(app)
        with client:
            pid = _legacy_project(app, client, tmp_path)
            migrated = _timeline(client, pid)
            migrated_tl = migrated["timeline"]
            video = _clips(migrated_tl, "video")[0]
            audio = _clips(migrated_tl, "original")[0]
            _approve(client, pid, "cut")
            edited = _command(client, pid, migrated, [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.5, "muted": False,
            }], key="e6m-manual")
            assert edited["new_revision"] == 2
            assert worker.run_once() is True  # frozen subtitle job conflicts on manual edit
            _set_stage(client, pid, "editing")
            # Mixed Agent edit on top of the manual edit before the explicit recovery.
            provider.agent_commands = [{
                "type": "move_clip", "clip_id": video["id"],
                "timeline_start": 100_000, "link_mode": "current",
            }]
            project = _project_get(client, pid)
            agent_task = _agent_create(
                client, pid, instruction="移动原片100ms",
                context=_context(pid, 2, selected=[video["id"]], track="video-v1"),
                expected_revision=project["project_revision"], key="e6m-agent-move",
            )
            assert agent_task.status_code == 202, agent_task.text
            assert worker.run_once() is True
            ws_agent = _workspace(client, pid)
            agent_job = _job_by_id(ws_agent, agent_task.json()["job"]["job_id"])
            assert agent_job["status"] == "succeeded", agent_job
            assert ws_agent["timeline"]["revision"] == 3
            assert _clips(ws_agent["timeline"], "video")[0]["timeline_start"] == 100_000
            assert [entry["kind"] for entry in _history(client, pid)["undo_stack"]] == ["manual", "agent"]

            # A waiting protected proposal must be invalidated when subtitle recovery advances revision.
            provider.agent_commands = [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.2, "muted": False,
            }]
            project = _project_get(client, pid)
            waiting_task = _agent_create(
                client, pid, instruction="等待批准的音量",
                context=_context(pid, 3, selected=[audio["id"]], track="audio-original"),
                expected_revision=project["project_revision"], key="e6m-waiting",
            )
            assert waiting_task.status_code == 202, waiting_task.text
            waiting_id = waiting_task.json()["job"]["job_id"]
            assert worker.run_once() is True
            assert _job_by_id(_workspace(client, pid), waiting_id)["status"] == "waiting_approval"

            recovery = client.post(
                f"/api/projects/{pid}/subtitle-recovery-jobs",
                json={
                    "timeline_id": ws_agent["timeline"]["id"], "expected_revision": 3,
                    "idempotency_key": "e6m-recovery",
                },
                headers=_csrf(client),
            )
            assert recovery.status_code == 202, recovery.text
            asr_before = provider.asr_calls
            assert worker.run_once() is True
            assert provider.asr_calls == asr_before + 1
            restored = _timeline(client, pid)
            restored_tl = restored["timeline"]
            assert restored_tl["revision"] == 4
            assert restored_tl["metadata"]["legacy_subtitles_pending"] is False
            assert len(_clips(restored_tl, "subtitle")) == 1
            assert _clips(restored_tl, "video")[0]["timeline_start"] == 100_000
            assert _clips(restored_tl, "original")[0]["volume"] == 0.5
            assert [entry["kind"] for entry in _history(client, pid)["undo_stack"]] == [
                "manual", "agent",
            ]
            assert _history(client, pid)["transactions"][0]["kind"] == "recovery"
            waiting_after = _job_by_id(_workspace(client, pid), waiting_id)
            assert waiting_after["status"] == "cancelled"
            assert waiting_after["error_code"] == "proposal_stale"
            assert waiting_after["result"] is None
            approve_stale = client.post(
                f"/api/projects/{pid}/authorizations",
                json={
                    "timeline_id": restored_tl["id"], "expected_revision": 4,
                    "job_id": waiting_id, "grants": [{"clip_id": audio["id"], "property": "volume"}],
                    "idempotency_key": "e6m-approve-stale",
                },
                headers=_csrf(client),
            )
            assert approve_stale.status_code == 409
            assert approve_stale.json()["code"] == "proposal_stale"

            # Recovery queues the approved legacy render. It succeeds and produces a real artifact
            # with restored subtitles; this is the old successful artifact we later preserve.
            assert worker.run_once() is True
            ws_restored = _workspace(client, pid)
            render_job = next(job for job in ws_restored["jobs"] if job["type"] == "render")
            assert render_job["status"] == "succeeded", render_job
            assert "Test dialogue" in (render_job.get("result") or {}).get("subtitles_vtt", "")
            artifact1 = next(
                item for item in ws_restored["artifacts"]
                if item["job_id"] == render_job["job_id"] and item["status"] == "ready"
            )
            bytes1 = client.get(artifact1["download_url"]).content
            hash1 = hashlib.sha256(bytes1).hexdigest()
            assert hash1 == artifact1["content_hash"]

            # Undo the Agent move only: restored subtitles remain, manual volume remains,
            # export is allowed and old artifact stays ready.
            undo_agent = _command(
                client, pid, restored, [{"type": "undo"}], key="e6m-undo-agent-move",
            )
            assert undo_agent["new_revision"] == 5
            assert undo_agent["timeline"]["metadata"]["legacy_subtitles_pending"] is False
            assert [clip["text"] for clip in _clips(undo_agent["timeline"], "subtitle")] == ["Test dialogue"]
            assert _clips(undo_agent["timeline"], "video")[0]["timeline_start"] == 0
            assert _clips(undo_agent["timeline"], "original")[0]["volume"] == 0.5
            assert [entry["kind"] for entry in undo_agent["history"]["undo_stack"]] == ["manual"]
            assert [entry["kind"] for entry in undo_agent["history"]["redo_stack"]] == ["agent"]
            export_allowed = client.post(
                f"/api/projects/{pid}/export-jobs",
                json={
                    "timeline_id": undo_agent["timeline"]["id"], "expected_revision": 5,
                    "idempotency_key": "e6m-export-after-undo-agent",
                },
                headers=_csrf(client),
            )
            assert export_allowed.status_code == 202, export_allowed.text
            assert client.post(
                f"/api/projects/{pid}/jobs/{export_allowed.json()['job']['job_id']}/cancel",
                headers=_csrf(client),
            ).json()["status"] == "cancelled"
            # Undo manual volume too: subtitles and video position (already undone) persist.
            undo_manual = _command(
                client, pid, undo_agent, [{"type": "undo"}], key="e6m-undo-manual",
            )
            assert undo_manual["new_revision"] == 6
            assert undo_manual["timeline"]["metadata"]["legacy_subtitles_pending"] is False
            assert len(_clips(undo_manual["timeline"], "subtitle")) == 1
            assert _clips(undo_manual["timeline"], "original")[0]["volume"] == 1.0
            bytes1_after_undo = client.get(artifact1["download_url"]).content
            assert hashlib.sha256(bytes1_after_undo).hexdigest() == hash1
            # Redo both: manual volume then Agent move; every step keeps subtitles/not pending.
            redo_manual = _command(
                client, pid, undo_manual, [{"type": "redo"}], key="e6m-redo-manual",
            )
            assert redo_manual["new_revision"] == 7
            assert redo_manual["timeline"]["metadata"]["legacy_subtitles_pending"] is False
            assert len(_clips(redo_manual["timeline"], "subtitle")) == 1
            assert _clips(redo_manual["timeline"], "original")[0]["volume"] == 0.5
            redo_agent = _command(
                client, pid, redo_manual, [{"type": "redo"}], key="e6m-redo-agent",
            )
            assert redo_agent["new_revision"] == 8
            assert redo_agent["timeline"]["metadata"]["legacy_subtitles_pending"] is False
            assert [clip["text"] for clip in _clips(redo_agent["timeline"], "subtitle")] == ["Test dialogue"]
            assert _clips(redo_agent["timeline"], "video")[0]["timeline_start"] == 100_000
            assert _clips(redo_agent["timeline"], "original")[0]["volume"] == 0.5
            assert redo_agent["history"]["can_redo"] is False

        # Restart on the same SQLite data directory; history/rebased snapshots survive and
        # export with restored subtitles works without another ASR call.
        restarted = create_app(
            web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
        )
        restarted_worker = _worker(restarted)
        with _client(restarted) as client2:
            login = client2.post(
                "/api/auth/login",
                json={"username": "DU04UpgradeSubtitles", "password": "Correct-horse-12345"},
                headers={"Origin": "http://testserver"},
            )
            assert login.status_code == 200, login.text
            reopened = _timeline(client2, pid)
            assert reopened["timeline"]["revision"] == 8
            assert reopened["timeline"]["metadata"]["legacy_subtitles_pending"] is False
            assert len(_clips(reopened["timeline"], "subtitle")) == 1
            history2 = _history(client2, pid)
            assert [entry["kind"] for entry in history2["undo_stack"]] == ["manual", "agent"]
            assert history2["can_redo"] is False
            assert any(entry["kind"] == "recovery" for entry in history2["transactions"])
            assert provider.asr_calls == 1
            export = client2.post(
                f"/api/projects/{pid}/export-jobs",
                json={
                    "timeline_id": reopened["timeline"]["id"], "expected_revision": 8,
                    "idempotency_key": "e6m-export-restored",
                },
                headers=_csrf(client2),
            )
            assert export.status_code == 202, export.text
            export_job_id = export.json()["job"]["job_id"]
            assert restarted_worker.run_once() is True
            ws_final = _workspace(client2, pid)
            done = _job_by_id(ws_final, export_job_id)
            assert done["status"] == "succeeded", done
            assert "Test dialogue" in (done.get("result") or {}).get("subtitles_vtt", "")
            artifact2 = next(
                item for item in ws_final["artifacts"]
                if item["job_id"] == export_job_id and item["status"] == "ready"
            )
            bytes2 = client2.get(artifact2["download_url"]).content
            output = tmp_path / "e6-restored-export.mp4"
            output.write_bytes(bytes2)
            assert hashlib.sha256(bytes2).hexdigest() == artifact2["content_hash"]
            probe = _probe(output)
            stream_types = sorted(stream["codec_type"] for stream in probe["streams"])
            assert stream_types == ["audio", "video"]
            _decode(output)
            vtt = (done.get("result") or {}).get("subtitles_vtt", "")
            assert "Test dialogue" in vtt
            # Old successful artifact remains downloadable and byte-identical after new export/failure.
            bytes1_final = client2.get(artifact1["download_url"]).content
            assert hashlib.sha256(bytes1_final).hexdigest() == hash1
            assert provider.asr_calls == 1
