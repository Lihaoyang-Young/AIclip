"""DU-05 R1 review finding regressions (E7/E8): workspace snapshot and grant bounds."""
from __future__ import annotations

import importlib
import json
import threading
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from server import models as server_models
from server import timeline_models
from tests.p3.test_du05 import (
    AgentProvider,
    _add,
    _agent_task,
    _client,
    _clips,
    _command,
    _context,
    _csrf,
    _doc_counts,
    _doc_payloads,
    _job_by_id,
    _prepare_stack,
    _project_get,
    _workspace,
)


def test_review_e7_workspace_snapshot_consistent_under_concurrent_agent_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewE7",
        )
        workspace_module = None
        try:
            workspace_module = importlib.import_module("server.workspace")
        except ModuleNotFoundError:
            workspace_module = None
        with client:
            current = _add(client, project_id, current, assets[0], key="e7-add")
            timeline = current["timeline"]
            video = _clips(timeline, "video")[0]
            assert timeline["revision"] == 2
            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": video["id"],
                "source_out": 500_000, "link_mode": "current",
            }]
            project = _project_get(client, project_id)
            task_response = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "workspace snapshot race",
                    "context": _context(project_id, timeline["revision"], selected=[video["id"]], track="video-v1"),
                    "expected_revision": project["project_revision"], "idempotency_key": "e7-task",
                },
                headers=_csrf(client),
            )
            assert task_response.status_code == 202, task_response.text
            job_id = task_response.json()["job"]["job_id"]
            read_done = threading.Event()
            release_read = threading.Event()
            paused_once = {"done": False}
            snapshot_state = {"hook_called": False, "in_transaction": False}

            def pause_after_timeline_read() -> None:
                if not paused_once["done"]:
                    paused_once["done"] = True
                    read_done.set()
                    assert release_read.wait(20)

            timelines = app.state.timeline_service
            original_current = timelines.current

            def paused_current(owner_id: str, project_id_arg: str) -> Any:
                value = original_current(owner_id, project_id_arg)
                pause_after_timeline_read()
                return value

            # Old multi-read implementation hook (used for the preserved red reproduction).
            timelines.current = paused_current  # type: ignore[method-assign]
            original_hook = None
            if workspace_module is not None and hasattr(workspace_module, "_after_timeline_read"):
                original_hook = workspace_module._after_timeline_read

                def new_snapshot_hook(
                    connection: Any, owner_id: str, project_id_arg: str,
                    timeline_ref: Any,
                ) -> None:
                    snapshot_state["hook_called"] = True
                    snapshot_state["in_transaction"] = bool(connection.in_transaction)
                    pause_after_timeline_read()

                workspace_module._after_timeline_read = new_snapshot_hook
            ws_client = _client(app)
            holder: dict[str, Any] = {}
            try:
                with ws_client:
                    login = ws_client.post(
                        "/api/auth/login",
                        json={"username": "ReviewE7", "password": "Correct-horse-12345"},
                        headers={"Origin": "http://testserver"},
                    )
                    assert login.status_code == 200, login.text

                    def fetch_workspace() -> None:
                        holder["response"] = ws_client.get(f"/api/projects/{project_id}/workspace")

                    thread = threading.Thread(target=fetch_workspace, daemon=True)
                    thread.start()
                    assert read_done.wait(20), "workspace handler did not reach timeline read pause"
                    # Real Worker commits Timeline revision 3 + Job succeeded in one transaction
                    # while the workspace GET has already read the older snapshot/timeline.
                    assert worker.run_once() is True
                    release_read.set()
                    thread.join(20)
            finally:
                timelines.current = original_current  # type: ignore[method-assign]
                if original_hook is not None and workspace_module is not None:
                    workspace_module._after_timeline_read = original_hook

            response = holder["response"]
            assert response.status_code == 200, response.text
            ws = response.json()
            job = _job_by_id(ws, job_id)
            db_revisions = [payload["revision"] for payload in _doc_payloads(app, project_id, "timeline")]
            db_rev = max(db_revisions)
            assert db_rev == 3
            if workspace_module is not None:
                assert snapshot_state["hook_called"] is True
                assert snapshot_state["in_transaction"] is True, "workspace must read in an explicit SQLite transaction"
            assert ws["timeline_ref"]["revision"] == ws["timeline"]["revision"]
            visible_video = _clips(ws["timeline"], "video")[0]
            if ws["timeline"]["revision"] == 2:
                assert visible_video["source_out"] == 2_000_000
                # Pre-commit snapshot must not contain post-commit job success/project revision.
                assert job["status"] in {"queued", "running"}
                assert job["result"] is None
                assert ws["project"]["project_revision"] == project["project_revision"]
            else:
                assert ws["timeline"]["revision"] == 3
                assert visible_video["source_out"] == 500_000
                assert job["status"] == "succeeded"
                assert job["result"]["new_revision"] == 3
                assert ws["project"]["project_revision"] == project["project_revision"] + 1
            # Never the torn combination (old revision with newly succeeded Job).
            assert not (
                job["status"] == "succeeded"
                and ws["timeline"]["revision"] < job["result"]["new_revision"]
            )
            # A subsequent fresh snapshot must show the committed revision/job consistently.
            latest = _workspace(client, project_id)
            assert latest["timeline"]["revision"] == 3
            latest_job = _job_by_id(latest, job_id)
            assert latest_job["status"] == "succeeded"
            assert latest_job["result"]["new_revision"] == 3
            assert _clips(latest["timeline"], "video")[0]["source_out"] == 500_000


def test_review_e8_twenty_one_conflicts_can_be_fully_approved_exact_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewE8",
        )
        with client:
            asset_id = assets[0]["asset_id"]
            for index in range(21):
                current = _add(client, project_id, current, assets[0], key=f"e8-add-{index}")
            timeline = current["timeline"]
            videos = _clips(timeline, "video")
            assert len(videos) == 21
            for index, video in enumerate(videos):
                current = _command(client, project_id, current, [{
                    "type": "trim_clip", "clip_id": video["id"],
                    "source_out": 1_500_000, "link_mode": "current",
                }], key=f"e8-trim-{index}")
            timeline = _current_tl = _workspace(client, project_id)["timeline"]
            videos = _clips(timeline, "video")
            protected = [
                next(c for t in timeline["tracks"] for c in t["clips"] if c["id"] == video["id"])["protected_properties"]
                for video in videos
            ]
            assert all(props == ["source_out"] for props in protected)
            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": video["id"],
                "source_out": 1_200_000, "link_mode": "current",
            } for video in videos]
            project = _project_get(client, project_id)
            task_response = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "21个受保护冲突",
                    "context": _context(project_id, timeline["revision"]),
                    "expected_revision": project["project_revision"], "idempotency_key": "e8-task",
                },
                headers=_csrf(client),
            )
            assert task_response.status_code == 202, task_response.text
            job_id = task_response.json()["job"]["job_id"]
            assert worker.run_once() is True
            job = _job_by_id(_workspace(client, project_id), job_id)
            assert job["status"] == "waiting_approval", job
            conflicts = job["result"]["conflicts"]
            assert len(conflicts) == 21
            grants = [{"clip_id": conflict["clip_id"], "property": conflict["property"]} for conflict in conflicts]

            def approve(selected_grants: list[dict[str, str]], key: str) -> Any:
                return client.post(
                    f"/api/projects/{project_id}/authorizations",
                    json={
                        "timeline_id": timeline["id"], "expected_revision": timeline["revision"],
                        "job_id": job_id, "grants": selected_grants, "idempotency_key": key,
                    },
                    headers=_csrf(client),
                )

            # Omitting one field is still an exact-scope conflict (not relaxed authorization).
            partial = approve(grants[:20], "e8-approve-20")
            assert partial.status_code == 409, partial.text
            assert partial.json()["code"] == "authorization_scope_mismatch"
            # Duplicate grants are rejected by the strict schema.
            duplicate = approve([grants[0], grants[0]], "e8-approve-duplicate")
            assert duplicate.status_code == 422, duplicate.text
            assert duplicate.json()["code"] == "validation_failed"
            # Extra fields, wrong objects and wrong timeline revision are still rejected.
            extra = approve([*grants, {"clip_id": videos[0]["id"], "property": "volume"}], "e8-approve-extra")
            assert extra.status_code == 409, extra.text
            assert extra.json()["code"] == "authorization_scope_mismatch"
            wrong_object = approve(
                [{"clip_id": "clip-not-in-proposal", "property": "source_out"}, *grants[1:]],
                "e8-approve-wrong-object",
            )
            assert wrong_object.status_code == 409, wrong_object.text
            assert wrong_object.json()["code"] == "authorization_scope_mismatch"
            wrong_revision = client.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": timeline["id"], "expected_revision": timeline["revision"] - 1,
                    "job_id": job_id, "grants": grants, "idempotency_key": "e8-approve-wrong-revision",
                },
                headers=_csrf(client),
            )
            assert wrong_revision.status_code == 409, wrong_revision.text
            assert wrong_revision.json()["code"] == "revision_conflict"
            assert _doc_payloads(app, project_id, "authorization") == []
            assert _doc_payloads(app, project_id, "authorization_consumption") == []
            # All 21 explicit fields are accepted, consumed once and applied atomically.
            approved = approve(grants, "e8-approve-all")
            assert approved.status_code == 201, approved.text
            body = approved.json()
            assert body["new_revision"] == timeline["revision"] + 1
            assert len(body["authorizations"]) == 21
            assert all(record["status"] == "consumed" for record in body["authorizations"])
            assert len(_doc_payloads(app, project_id, "authorization")) == 21
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 21
            applied_videos = _clips(body["timeline"], "video")
            assert all(clip["source_out"] == 1_200_000 for clip in applied_videos)
            assert provider.agent_calls == 1
            # One undo reverses the complete 21-conflict Agent batch; redo creates a new revision.
            undone = _command(
                client, project_id, {"timeline": body["timeline"]},
                [{"type": "undo"}], key="e8-undo",
            )
            assert undone["new_revision"] == body["new_revision"] + 1
            assert all(clip["source_out"] == 1_500_000 for clip in _clips(undone["timeline"], "video"))
            redone = _command(
                client, project_id, {"timeline": undone["timeline"]},
                [{"type": "redo"}], key="e8-redo",
            )
            assert redone["new_revision"] == body["new_revision"] + 2
            assert all(clip["source_out"] == 1_200_000 for clip in _clips(redone["timeline"], "video"))
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 21
            # A truly over-limit request (> MAX_AUTHORIZATION_GRANTS) gets an explicit
            # resource error (413 authorization_limit), not an unapprovable pending proposal.
            over_limit = client.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": timeline["id"], "expected_revision": redone["new_revision"],
                    "job_id": job_id,
                    "grants": [
                        {"clip_id": f"clip-{index}", "property": "source_out"}
                        for index in range(timeline_models.MAX_AUTHORIZATION_GRANTS + 1)
                    ],
                    "idempotency_key": "e8-over-limit",
                },
                headers=_csrf(client),
            )
            assert over_limit.status_code == 413, over_limit.text
            assert over_limit.json()["code"] == "authorization_limit"
            assert over_limit.json()["details"]["max_grants"] == 41_000
            assert len(_doc_payloads(app, project_id, "authorization")) == 21
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 21


def test_review_e8_authorization_grant_schema_bound_matches_ir_ceiling() -> None:
    expected_bound = timeline_models.MAX_CLIPS * len(timeline_models.PROTECTED_PROPERTIES)
    # DU06 adds exact effect/keyframe and physical-policy projections; the
    # ceiling must cover that full vocabulary, not the DU05-only eight fields.
    assert expected_bound == 41_000
    from typing import get_args
    assert set(get_args(timeline_models.ProtectedProperty)) == set(timeline_models.PROTECTED_PROPERTIES)
    assert len(set(timeline_models.PROTECTED_PROPERTIES)) == 41
    assert getattr(timeline_models, "MAX_AUTHORIZATION_GRANTS", None) == expected_bound
    valid = server_models.AuthorizationCreateRequest.model_validate({
        "timeline_id": "timeline-1", "expected_revision": 4, "job_id": "job-1",
        "idempotency_key": "bound-ok",
        "grants": [
            {"clip_id": f"clip-{index}", "property": "source_out"}
            for index in range(21)
        ],
    })
    assert len(valid.grants) == 21
    maximum = server_models.AuthorizationCreateRequest.model_validate({
        "timeline_id": "timeline-1", "expected_revision": 4, "job_id": "job-1",
        "idempotency_key": "bound-max-ok",
        "grants": [
            {"clip_id": f"clip-{index}", "property": "source_out"}
            for index in range(expected_bound)
        ],
    })
    assert len(maximum.grants) == expected_bound
    too_many = [
        {"clip_id": f"clip-{index}", "property": "source_out"}
        for index in range(expected_bound + 1)
    ]
    with pytest.raises(ValidationError):
        server_models.AuthorizationCreateRequest.model_validate({
            "timeline_id": "timeline-1", "expected_revision": 4, "job_id": "job-1",
            "idempotency_key": "bound-too-many", "grants": too_many,
        })
    schema = server_models.AuthorizationCreateRequest.model_json_schema()
    assert schema["properties"]["grants"]["maxItems"] == expected_bound


def test_review_e8_multi_property_linked_conflicts_approve_and_single_undo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewE8Multi",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="e8m-add")
            timeline = current["timeline"]
            video = _clips(timeline, "video")[0]
            audio = _clips(timeline, "original")[0]
            # Audio Clip accumulates four protected properties (range + volume/mute);
            # video Clip separately protects its source_out.
            current = _command(client, project_id, current, [{
                "type": "trim_clip", "clip_id": audio["id"],
                "source_in": 100_000, "source_out": 1_500_000, "link_mode": "current",
            }], key="e8m-audio-trim")
            current = _command(client, project_id, current, [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.5, "muted": True,
            }], key="e8m-audio-volume")
            current = _command(client, project_id, current, [{
                "type": "trim_clip", "clip_id": video["id"],
                "source_out": 1_500_000, "link_mode": "current",
            }], key="e8m-video-trim")
            timeline = current["timeline"]
            protected_audio = next(
                c for t in timeline["tracks"] for c in t["clips"] if c["id"] == audio["id"]
            )
            protected_video = next(
                c for t in timeline["tracks"] for c in t["clips"] if c["id"] == video["id"]
            )
            assert protected_audio["protected_properties"] == [
                "muted", "source_in", "source_out", "volume",
            ]
            assert protected_video["protected_properties"] == ["source_out"]
            provider.agent_commands = [
                {"type": "set_audio", "clip_id": audio["id"], "volume": 0.2, "muted": False},
                {
                    "type": "trim_clip", "clip_id": video["id"],
                    "source_in": 0, "source_out": 1_000_000, "link_mode": "linked",
                },
            ]
            project = _project_get(client, project_id)
            task = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "多属性与联动字段冲突",
                    "context": _context(
                        project_id, timeline["revision"],
                        selected=[video["id"], audio["id"]], track="video-v1",
                    ),
                    "expected_revision": project["project_revision"], "idempotency_key": "e8m-task",
                },
                headers=_csrf(client),
            )
            assert task.status_code == 202, task.text
            job_id = task.json()["job"]["job_id"]
            assert worker.run_once() is True
            ws = _workspace(client, project_id)
            job = _job_by_id(ws, job_id)
            assert job["status"] == "waiting_approval", job
            conflicts = job["result"]["conflicts"]
            conflict_pairs = sorted((conflict["clip_id"], conflict["property"]) for conflict in conflicts)
            assert conflict_pairs == sorted([
                (video["id"], "source_out"),
                (audio["id"], "source_in"),
                (audio["id"], "source_out"),
                (audio["id"], "volume"),
                (audio["id"], "muted"),
            ])
            grants = [{"clip_id": c["clip_id"], "property": c["property"]} for c in conflicts]
            approved = client.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": timeline["id"], "expected_revision": timeline["revision"],
                    "job_id": job_id, "grants": grants, "idempotency_key": "e8m-approve",
                },
                headers=_csrf(client),
            )
            assert approved.status_code == 201, approved.text
            body = approved.json()
            assert body["new_revision"] == timeline["revision"] + 1
            assert len(body["authorizations"]) == 5
            applied_video = _clips(body["timeline"], "video")[0]
            applied_audio = _clips(body["timeline"], "original")[0]
            assert (applied_video["source_in"], applied_video["source_out"]) == (0, 1_000_000)
            assert (applied_audio["source_in"], applied_audio["source_out"]) == (0, 1_000_000)
            assert applied_audio["volume"] == 0.2 and applied_audio["muted"] is False
            undone = _command(
                client, project_id, {"timeline": body["timeline"]},
                [{"type": "undo"}], key="e8m-undo",
            )
            assert undone["new_revision"] == body["new_revision"] + 1
            restored_video = _clips(undone["timeline"], "video")[0]
            restored_audio = _clips(undone["timeline"], "original")[0]
            assert (restored_video["source_in"], restored_video["source_out"]) == (0, 1_500_000)
            assert (restored_audio["source_in"], restored_audio["source_out"]) == (100_000, 1_500_000)
            assert restored_audio["volume"] == 0.5 and restored_audio["muted"] is True


def test_review_e4_authorization_commit_fault_rolls_back_and_remains_retryable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="ReviewE4",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="e4-add")
            audio = _clips(current["timeline"], "original")[0]
            current = _command(client, project_id, current, [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.4, "muted": False,
            }], key="e4-manual-volume")
            provider.agent_commands = [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.2}]
            project = _project_get(client, project_id)
            task = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "保护音量待批准",
                    "context": _context(
                        project_id, current["timeline"]["revision"],
                        selected=[audio["id"]], track="audio-original",
                    ),
                    "expected_revision": project["project_revision"], "idempotency_key": "e4-task",
                },
                headers=_csrf(client),
            )
            assert task.status_code == 202, task.text
            job_id = task.json()["job"]["job_id"]
            assert worker.run_once() is True
            ws_before = _workspace(client, project_id)
            assert _job_by_id(ws_before, job_id)["status"] == "waiting_approval"
            before_docs = _doc_counts(app, project_id)
            before_timeline_rev = ws_before["timeline"]["revision"]
            before_project_rev = _project_get(client, project_id)["project_revision"]
            original_commit = app.state.project_service._commit_index_and_state
            injected = {"calls": 0}

            def boom(*args: Any, **kwargs: Any) -> Any:
                injected["calls"] += 1
                raise RuntimeError("injected failure after authorization/consumption inserts")

            app.state.project_service._commit_index_and_state = boom  # type: ignore[method-assign]
            try:
                failed = client.post(
                    f"/api/projects/{project_id}/authorizations",
                    json={
                        "timeline_id": ws_before["timeline"]["id"],
                        "expected_revision": before_timeline_rev, "job_id": job_id,
                        "grants": [{"clip_id": audio["id"], "property": "volume"}],
                        "idempotency_key": "e4-approve-fault",
                    },
                    headers=_csrf(client),
                )
                assert failed.status_code == 500, failed.text
            finally:
                app.state.project_service._commit_index_and_state = original_commit  # type: ignore[method-assign]
            assert injected["calls"] == 1
            assert _doc_counts(app, project_id) == before_docs
            ws_after = _workspace(client, project_id)
            assert ws_after["timeline"]["revision"] == before_timeline_rev
            assert _project_get(client, project_id)["project_revision"] == before_project_rev
            assert _job_by_id(ws_after, job_id)["status"] == "waiting_approval"
            assert _doc_payloads(app, project_id, "authorization") == []
            assert _doc_payloads(app, project_id, "authorization_consumption") == []
            assert _doc_payloads(app, project_id, "authorization_command") == []
            retry = client.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": ws_before["timeline"]["id"],
                    "expected_revision": before_timeline_rev, "job_id": job_id,
                    "grants": [{"clip_id": audio["id"], "property": "volume"}],
                    "idempotency_key": "e4-approve-after-fault",
                },
                headers=_csrf(client),
            )
            assert retry.status_code == 201, retry.text
            assert retry.json()["new_revision"] == before_timeline_rev + 1
            assert len(_doc_payloads(app, project_id, "authorization_consumption")) == 1
            assert len(_doc_payloads(app, project_id, "authorization")) == 1
