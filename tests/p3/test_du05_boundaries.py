"""DU-05 boundary, permission, concurrency, cancellation, retry and context tests."""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, create_app
from tests.p3.test_du05 import (
    ORIGIN,
    PASSWORD,
    AgentProvider,
    _add,
    _agent_task,
    _clips,
    _client,
    _command,
    _context,
    _csrf,
    _doc_counts,
    _doc_payloads,
    _history,
    _job_by_id,
    _prepare_stack,
    _project,
    _project_get,
    _register,
    _set_stage,
    _timeline,
    _track,
    _video,
    _worker,
    _workspace,
)


def _prepare_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, provider: AgentProvider,
    *, name: str, key: str | None = "offline-test-key", api_url: str | None = None,
    extra_env: dict[str, str] | None = None,
) -> tuple[Any, TestClient, Any, str, dict[str, Any]]:
    if key is None:
        monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    else:
        monkeypatch.setenv("DASHSCOPE_API_KEY", key)
    monkeypatch.setenv("AICLIP_API_URL", api_url or provider.analysis_url)
    monkeypatch.setenv("AICLIP_ASR_API_URL", provider.asr_url)
    monkeypatch.setenv("AICLIP_PROVIDER_ALLOW_LOOPBACK", "1")
    monkeypatch.setenv("AICLIP_JOB_HEARTBEAT_SECONDS", "0.1")
    monkeypatch.setenv("AICLIP_JOB_LEASE_SECONDS", "10")
    monkeypatch.setenv("AICLIP_WORKER_POLL_SECONDS", "0.05")
    for name_env, value in (extra_env or {}).items():
        monkeypatch.setenv(name_env, value)
    app = create_app(
        web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
    )
    client = _client(app)
    worker = _worker(app)
    _register(client, name)
    project = _project(client, name)
    project_id = project["project_id"]
    _set_stage(client, project_id, "editing")
    current = _timeline(client, project_id)
    return app, client, worker, project_id, current


def test_du05_concurrent_cas_two_sessions_and_idempotency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client1, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05Cas",
        )
        client2 = _client(app)
        with client1, client2:
            login = client2.post(
                "/api/auth/login", json={"username": "DU05Cas", "password": PASSWORD},
                headers={"Origin": ORIGIN},
            )
            assert login.status_code == 200, login.text
            current = _add(client1, project_id, current, assets[0], key="add-cas")
            timeline = current["timeline"]
            assert timeline["revision"] == 2
            video = _clips(timeline, "video")[0]
            commands_before_race = len(_doc_payloads(app, project_id, "timeline_command"))
            assert commands_before_race == 1
            project_before = _project_get(client1, project_id)
            barrier = threading.Barrier(2)

            def send(client: TestClient, command: list[dict[str, Any]], key: str) -> tuple[int, dict[str, Any]]:
                barrier.wait(timeout=10)
                response = client.post(
                    f"/api/projects/{project_id}/commands",
                    json={
                        "timeline_id": timeline["id"], "expected_revision": 2,
                        "idempotency_key": key, "commands": command,
                    },
                    headers=_csrf(client),
                )
                return response.status_code, response.json()

            with ThreadPoolExecutor(max_workers=2) as pool:
                future_a = pool.submit(send, client1, [{
                    "type": "trim_clip", "clip_id": video["id"], "source_out": 1_000_000,
                    "link_mode": "linked",
                }], "race-trim")
                future_b = pool.submit(send, client2, [{
                    "type": "move_clip", "clip_id": video["id"], "timeline_start": 100_000,
                    "link_mode": "linked",
                }], "race-move")
                results = [future_a.result(timeout=30), future_b.result(timeout=30)]
            statuses = sorted(status for status, _ in results)
            assert statuses == [200, 409], results
            winner_status, winner_body = next(item for item in results if item[0] == 200)
            loser_status, loser_body = next(item for item in results if item[0] == 409)
            assert winner_body["new_revision"] == 3
            assert loser_body["code"] == "revision_conflict"
            assert loser_body["current_revision"] == 3
            # Exactly one new timeline snapshot/receipt and one project revision advance.
            assert len(_doc_payloads(app, project_id, "timeline")) == 3
            assert len(_doc_payloads(app, project_id, "timeline_command")) == commands_before_race + 1
            project_after = _project_get(client1, project_id)
            assert project_after["project_revision"] == project_before["project_revision"] + 1
            final_timeline = _timeline(client1, project_id)["timeline"]
            assert final_timeline["revision"] == 3
            # Idempotent replay of the winning request returns the same transaction without a new revision.
            winning_client = client1 if results[0][0] == 200 else client2
            winning_key = "race-trim" if results[0][0] == 200 else "race-move"
            winning_commands = [{
                "type": "trim_clip", "clip_id": video["id"], "source_out": 1_000_000,
                "link_mode": "linked",
            }] if winning_key == "race-trim" else [{
                "type": "move_clip", "clip_id": video["id"], "timeline_start": 100_000,
                "link_mode": "linked",
            }]
            replay = winning_client.post(
                f"/api/projects/{project_id}/commands",
                json={
                    "timeline_id": timeline["id"], "expected_revision": 2,
                    "idempotency_key": winning_key, "commands": winning_commands,
                },
                headers=_csrf(winning_client),
            )
            assert replay.status_code == 200, replay.text
            assert replay.json()["transaction_id"] == winner_body["transaction_id"]
            assert replay.json()["new_revision"] == 3
            assert len(_doc_payloads(app, project_id, "timeline")) == 3
            assert len(_doc_payloads(app, project_id, "timeline_command")) == commands_before_race + 1
            # Same key with different body is an idempotency conflict; stale page gets 409 with current revision.
            conflict_key = winning_client.post(
                f"/api/projects/{project_id}/commands",
                json={
                    "timeline_id": timeline["id"], "expected_revision": 2,
                    "idempotency_key": winning_key,
                    "commands": [{"type": "subtitle", "text": "changed", "timeline_start": 0, "timeline_end": 100_000}],
                },
                headers=_csrf(winning_client),
            )
            assert conflict_key.status_code == 409
            assert conflict_key.json()["code"] == "idempotency_conflict"
            stale_page = client1.post(
                f"/api/projects/{project_id}/commands",
                json={
                    "timeline_id": timeline["id"], "expected_revision": 2,
                    "idempotency_key": "stale-preview-page",
                    "commands": [{"type": "delete_clip", "clip_id": video["id"]}],
                },
                headers=_csrf(client1),
            )
            assert stale_page.status_code == 409
            assert stale_page.json()["code"] == "revision_conflict"
            assert stale_page.json()["current_revision"] == 3
            assert _timeline(client1, project_id)["timeline"]["revision"] == 3
            # Invalid undo/redo usage and empty stacks.
            mixed_undo = client1.post(
                f"/api/projects/{project_id}/commands",
                json={
                    "timeline_id": timeline["id"], "expected_revision": 3,
                    "idempotency_key": "mixed-undo",
                    "commands": [{"type": "undo"}, {"type": "redo"}],
                },
                headers=_csrf(client1),
            )
            assert mixed_undo.status_code == 422
            assert mixed_undo.json()["code"] == "undo_exclusive"
            # Undo and replay of undo are idempotent; redo clears on a new edit.
            undo = _command(
                client1, project_id, {"timeline": final_timeline}, [{"type": "undo"}], key="cas-undo",
            )
            assert undo["new_revision"] == 4
            undo_replay = _command(
                client1, project_id, {"timeline": final_timeline}, [{"type": "undo"}], key="cas-undo",
            )
            assert undo_replay["transaction_id"] == undo["transaction_id"]
            assert _timeline(client1, project_id)["timeline"]["revision"] == 4
            assert _history(client1, project_id)["can_redo"] is True
            assert worker.run_once() is False


def test_du05_permissions_csrf_two_users_and_job_ownership(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client_a, _worker_a, pid_a, assets_a, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05OwnerA",
        )
        with client_a:
            current = _add(client_a, pid_a, current, assets_a[0], key="owner-add")
            timeline_a = current["timeline"]
            revision_a = timeline_a["revision"]
            project_a = _project_get(client_a, pid_a)
            task_a = _agent_task(
                client_a, pid_a, instruction="queued task",
                context=_context(pid_a, revision_a, selected=[_clips(timeline_a, "video")[0]["id"]], track="video-v1"),
                expected_revision=project_a["project_revision"], key="owner-task",
            )
            job_a = task_a["job"]["job_id"]
            docs_before = _doc_counts(app, pid_a)
            anonymous = _client(app)
            with anonymous:
                assert anonymous.get(f"/api/projects/{pid_a}/timeline/history").status_code == 401
                assert anonymous.get(f"/api/projects/{pid_a}/authorizations").status_code == 401
                unauth_task = anonymous.post(
                    f"/api/projects/{pid_a}/agent-tasks",
                    json={
                        "instruction": "x", "context": _context(pid_a, revision_a),
                        "expected_revision": project_a["project_revision"], "idempotency_key": "anon-task",
                    },
                    headers={"Origin": ORIGIN},
                )
                assert unauth_task.status_code == 401
                unauth_auth = anonymous.post(
                    f"/api/projects/{pid_a}/authorizations",
                    json={
                        "timeline_id": timeline_a["id"], "expected_revision": revision_a,
                        "job_id": job_a, "grants": [{"clip_id": "x", "property": "volume"}],
                        "idempotency_key": "anon-approve",
                    },
                    headers={"Origin": ORIGIN},
                )
                assert unauth_auth.status_code == 401
            client_b = _client(app)
            with client_b:
                _register(client_b, "DU05OwnerB")
                # User B cannot read or mutate A's project timeline/agent/authorization resources.
                assert client_b.get(f"/api/projects/{pid_a}/timeline/history").status_code == 404
                assert client_b.get(f"/api/projects/{pid_a}/authorizations").status_code == 404
                assert client_b.get(f"/api/projects/{pid_a}/timeline").status_code == 404
                b_task = client_b.post(
                    f"/api/projects/{pid_a}/agent-tasks",
                    json={
                        "instruction": "steal", "context": _context(pid_a, revision_a),
                        "expected_revision": project_a["project_revision"], "idempotency_key": "b-steal",
                    },
                    headers=_csrf(client_b),
                )
                assert b_task.status_code == 404
                b_approve = client_b.post(
                    f"/api/projects/{pid_a}/authorizations",
                    json={
                        "timeline_id": timeline_a["id"], "expected_revision": revision_a,
                        "job_id": job_a, "grants": [{"clip_id": "clip-x", "property": "volume"}],
                        "idempotency_key": "b-approve",
                    },
                    headers=_csrf(client_b),
                )
                assert b_approve.status_code == 404
                b_command = client_b.post(
                    f"/api/projects/{pid_a}/commands",
                    json={
                        "timeline_id": timeline_a["id"], "expected_revision": revision_a,
                        "idempotency_key": "b-command",
                        "commands": [{"type": "undo"}],
                    },
                    headers=_csrf(client_b),
                )
                assert b_command.status_code == 404
                # B's own project cannot use A's job_id in approval.
                b_project = _project(client_b, "DU05OwnerBProj")
                _set_stage(client_b, b_project["project_id"], "editing")
                b_timeline = _timeline(client_b, b_project["project_id"])
                cross_job = client_b.post(
                    f"/api/projects/{b_project['project_id']}/authorizations",
                    json={
                        "timeline_id": b_timeline["timeline"]["id"],
                        "expected_revision": 1, "job_id": job_a,
                        "grants": [{"clip_id": "clip-x", "property": "volume"}],
                        "idempotency_key": "cross-job",
                    },
                    headers=_csrf(client_b),
                )
                assert cross_job.status_code == 404
                assert cross_job.json()["code"] == "job_not_found"
            # CSRF / origin failures for A's new write routes.
            csrf_a = _csrf(client_a)
            for path, body in (
                (f"/api/projects/{pid_a}/agent-tasks", {
                    "instruction": "csrf", "context": _context(pid_a, revision_a),
                    "expected_revision": project_a["project_revision"], "idempotency_key": "csrf-task",
                }),
                (f"/api/projects/{pid_a}/authorizations", {
                    "timeline_id": timeline_a["id"], "expected_revision": revision_a,
                    "job_id": job_a, "grants": [{"clip_id": "clip-x", "property": "volume"}],
                    "idempotency_key": "csrf-approve",
                }),
            ):
                missing = client_a.post(path, json=body, headers={"Origin": ORIGIN})
                assert missing.status_code == 403 and missing.json()["code"] == "csrf_failed"
                wrong = client_a.post(path, json=body, headers={**csrf_a, "X-CSRF-Token": "wrong-token"})
                assert wrong.status_code == 403 and wrong.json()["code"] == "csrf_failed"
                cross_origin = client_a.post(
                    path, json=body,
                    headers={**csrf_a, "Origin": "https://evil.example"},
                )
                assert cross_origin.status_code == 403 and cross_origin.json()["code"] == "cross_origin_denied"
            assert _doc_counts(app, pid_a) == docs_before
            assert provider.agent_calls == 0
            # Owner can cancel the queued task and read own history/authorizations.
            cancel = client_a.post(
                f"/api/projects/{pid_a}/jobs/{job_a}/cancel", headers=csrf_a,
            )
            assert cancel.status_code == 200 and cancel.json()["status"] == "cancelled"
            assert client_a.get(f"/api/projects/{pid_a}/timeline/history").status_code == 200
            assert client_a.get(f"/api/projects/{pid_a}/authorizations").json() == {"authorizations": []}


def test_du05_context_removal_stale_validation_scope_and_stale_proposals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05Context",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="ctx-add-1")
            current = _add(client, project_id, current, assets[0], key="ctx-add-2")
            timeline = current["timeline"]
            clips = _clips(timeline, "video")
            clip_a, clip_b = clips[0], clips[1]
            audio = _clips(timeline, "original")[0]
            project = _project_get(client, project_id)
            # Task 1: selected clip A at 32s includes A/revision/stage/track/playhead, not unselected B.
            context_a = _context(
                project_id, timeline["revision"], selected=[clip_a["id"]], track="video-v1",
                playhead=32_000_000, explicit=[audio["id"]],
            )
            task_a = _agent_task(
                client, project_id, instruction="只改选中片段",
                context=context_a, expected_revision=project["project_revision"], key="ctx-visible",
            )
            assert worker.run_once() is True
            payload_text = next(
                message["content"] for message in provider.agent_payloads[0]["messages"]
                if "AGENT_CONTEXT_JSON" in message["content"]
            )
            assert clip_a["id"] in payload_text and audio["id"] in payload_text
            assert clip_b["id"] not in payload_text
            assert "32000000" in payload_text and '"timeline_revision":3' in payload_text
            assert '"active_stage":"editing"' in payload_text and "video-v1" in payload_text
            job_a = _job_by_id(_workspace(client, project_id), task_a["job"]["job_id"])
            assert job_a["status"] == "succeeded", job_a
            timeline = _workspace(client, project_id)["timeline"]
            assert timeline["revision"] == 4
            # Undo to keep the rest of the test on revision 3 but now with redo stack.
            timeline = _command(client, project_id, {"timeline": timeline}, [{"type": "undo"}], key="ctx-undo")["timeline"]
            assert timeline["revision"] == 5
            # Task 2: clip chip/track/playhead removed -> provider payload must not silently re-attach them.
            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": clip_a["id"], "source_in": 0,
                "source_out": 900_000, "link_mode": "current",
            }]
            project = _project_get(client, project_id)
            task_removed = _agent_task(
                client, project_id, instruction="移除上下文后重新提出",
                context=_context(project_id, timeline["revision"], selected=[], track=None, playhead=0, explicit=[]),
                expected_revision=project["project_revision"], key="ctx-removed",
            )
            assert worker.run_once() is True
            removed_text = next(
                message["content"] for message in provider.agent_payloads[1]["messages"]
                if "AGENT_CONTEXT_JSON" in message["content"]
            )
            assert clip_a["id"] not in removed_text and clip_b["id"] not in removed_text
            assert "video-v1" not in removed_text
            assert "32000000" not in removed_text
            assert '"active_stage":"editing"' in removed_text  # server-required real stage stays
            job_removed = _job_by_id(_workspace(client, project_id), task_removed["job"]["job_id"])
            # No selection allows the explicit clip command from the model; revision CAS prevents stale use.
            assert job_removed["status"] == "succeeded", job_removed
            timeline = _workspace(client, project_id)["timeline"]
            assert timeline["revision"] == 6
            # Stale context: timeline revision, removed selected clip, real stage, wrong project, bad fields.
            project = _project_get(client, project_id)
            stale_rev = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "stale", "context": _context(project_id, 5, selected=[clip_a["id"]]),
                    "expected_revision": project["project_revision"], "idempotency_key": "ctx-stale-rev",
                },
                headers=_csrf(client),
            )
            assert stale_rev.status_code == 409
            assert stale_rev.json()["code"] == "context_stale"
            assert stale_rev.json()["details"]["field"] == "timeline_revision"
            # Delete clip B, then a current-revision context still naming B must be rejected.
            current = {"timeline": timeline}
            current = _command(client, project_id, current, [{
                "type": "delete_clip", "clip_id": clip_b["id"], "link_mode": "linked",
            }], key="ctx-delete-b")
            timeline = current["timeline"]
            assert timeline["revision"] == 7
            project = _project_get(client, project_id)
            missing_clip = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "removed object",
                    "context": _context(project_id, timeline["revision"], selected=[clip_a["id"], clip_b["id"]]),
                    "expected_revision": project["project_revision"], "idempotency_key": "ctx-missing-clip",
                },
                headers=_csrf(client),
            )
            assert missing_clip.status_code == 409
            assert missing_clip.json()["code"] == "context_stale"
            assert clip_b["id"] in missing_clip.json()["details"]["missing"]
            wrong_project = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "wrong project",
                    "context": _context("other-project", timeline["revision"]),
                    "expected_revision": project["project_revision"], "idempotency_key": "ctx-wrong-project",
                },
                headers=_csrf(client),
            )
            assert wrong_project.status_code == 422
            assert wrong_project.json()["code"] == "context_invalid"
            bad_playhead = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "bad playhead",
                    "context": {**_context(project_id, timeline["revision"]), "playhead_us": True},
                    "expected_revision": project["project_revision"], "idempotency_key": "ctx-bool-playhead",
                },
                headers=_csrf(client),
            )
            assert bad_playhead.status_code == 422
            extra_actor = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "forge", "actor": "agent:forged", "owner_id": "u2",
                    "context": _context(project_id, timeline["revision"]),
                    "expected_revision": project["project_revision"], "idempotency_key": "ctx-forge",
                },
                headers=_csrf(client),
            )
            assert extra_actor.status_code == 422
            context_extra = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "extra",
                    "context": {**_context(project_id, timeline["revision"]), "region": {"x": 0}},
                    "expected_revision": project["project_revision"], "idempotency_key": "ctx-extra",
                },
                headers=_csrf(client),
            )
            assert context_extra.status_code == 422
            # Stage mismatch uses the real server stage.
            _set_stage(client, project_id, "assets")
            project = _project_get(client, project_id)
            stage_stale = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "stage stale",
                    "context": _context(project_id, timeline["revision"], stage="editing"),
                    "expected_revision": project["project_revision"], "idempotency_key": "ctx-stage",
                },
                headers=_csrf(client),
            )
            assert stage_stale.status_code == 409
            assert stage_stale.json()["code"] == "context_stale"
            assert stage_stale.json()["details"]["field"] == "active_stage"
            _set_stage(client, project_id, "editing")
            # Agent task idempotency replay and conflict (no extra provider calls).
            project = _project_get(client, project_id)
            replay_context = _context(project_id, timeline["revision"], selected=[clip_a["id"]], track="video-v1")
            first = _agent_task(
                client, project_id, instruction="idempotent", context=replay_context,
                expected_revision=project["project_revision"], key="ctx-idempotent",
            )
            replay = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "idempotent", "context": replay_context,
                    "expected_revision": project["project_revision"], "idempotency_key": "ctx-idempotent",
                },
                headers=_csrf(client),
            )
            assert replay.status_code == 200, replay.text
            assert replay.json()["created"] is False
            assert replay.json()["job"]["job_id"] == first["job"]["job_id"]
            different = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "different body", "context": replay_context,
                    "expected_revision": project["project_revision"], "idempotency_key": "ctx-idempotent",
                },
                headers=_csrf(client),
            )
            assert different.status_code == 409
            assert different.json()["code"] == "idempotency_conflict"
            calls_before_scope = provider.agent_calls
            # Provider proposal targeting unselected clip B is rejected by scope before commit.
            # Re-add clip C via GUI so a non-selected target exists.
            current = {"timeline": timeline}
            current = _add(client, project_id, current, assets[0], key="ctx-add-c")
            timeline = current["timeline"]
            new_clip = _clips(timeline, "video")[-1]
            # Drain the queued idempotent task first (it responds with a trim on selected A).
            while worker.run_once():
                pass
            timeline = _workspace(client, project_id)["timeline"]
            project = _project_get(client, project_id)
            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": new_clip["id"],
                "source_in": 0, "source_out": 400_000, "link_mode": "current",
            }]
            scope_task = _agent_task(
                client, project_id, instruction="越界改未选中",
                context=_context(project_id, timeline["revision"], selected=[clip_a["id"]], track="video-v1"),
                expected_revision=project["project_revision"], key="ctx-scope",
            )
            assert worker.run_once() is True
            scope_job = _job_by_id(_workspace(client, project_id), scope_task["job"]["job_id"])
            assert scope_job["status"] == "failed"
            assert scope_job["error_code"] == "outside_selected_scope"
            assert provider.agent_calls >= calls_before_scope + 2
            assert _workspace(client, project_id)["timeline"]["revision"] == timeline["revision"]


def test_du05_agent_write_lock_manual_conflict_cancel_retry_and_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        app, client, worker, project_id, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU05Async",
        )
        with client:
            current = _add(client, project_id, current, assets[0], key="async-add")
            timeline = current["timeline"]
            video = _clips(timeline, "video")[0]
            audio = _clips(timeline, "original")[0]
            provider.agent_commands = [{
                "type": "trim_clip", "clip_id": video["id"],
                "source_in": 0, "source_out": 1_000_000, "link_mode": "current",
            }]
            provider.agent_started = threading.Event()
            provider.agent_release = threading.Event()
            project = _project_get(client, project_id)
            slow_context = _context(project_id, timeline["revision"], selected=[video["id"]], track="video-v1")
            slow_project_revision = project["project_revision"]
            task = _agent_task(
                client, project_id, instruction="慢Agent",
                context=slow_context, expected_revision=slow_project_revision, key="slow-agent",
            )
            job_id = task["job"]["job_id"]
            worker_results: list[Any] = []
            thread = threading.Thread(target=lambda: worker_results.append(worker.run_once()), daemon=True)
            thread.start()
            assert provider.agent_started.wait(timeout=15)
            # The model call must not hold the SQLite write lock nor freeze manual editing.
            started_at = time.monotonic()
            manual = client.post(
                f"/api/projects/{project_id}/commands",
                json={
                    "timeline_id": timeline["id"], "expected_revision": timeline["revision"],
                    "idempotency_key": "manual-during-agent",
                    "commands": [{"type": "set_audio", "clip_id": audio["id"], "volume": 0.5}],
                },
                headers=_csrf(client),
            )
            elapsed = time.monotonic() - started_at
            assert manual.status_code == 200, manual.text
            assert elapsed < 5.0
            assert manual.json()["new_revision"] == timeline["revision"] + 1
            with app.state.database.write(immediate=True) as connection:
                connection.execute("SELECT 1").fetchone()
            provider.agent_release.set()
            thread.join(timeout=20)
            assert worker_results == [True]
            ws = _workspace(client, project_id)
            conflicted = _job_by_id(ws, job_id)
            assert conflicted["status"] == "failed"
            assert conflicted["error_code"] == "revision_conflict"
            assert conflicted["result"] is None
            assert provider.agent_calls == 1
            current_timeline = ws["timeline"]
            assert current_timeline["revision"] == 3
            assert _clips(current_timeline, "video")[0]["source_out"] == 2_000_000
            assert _clips(current_timeline, "original")[0]["volume"] == 0.5
            # Idempotent replay of the original task returns the same job even though state advanced.
            replay_task = client.post(
                f"/api/projects/{project_id}/agent-tasks",
                json={
                    "instruction": "慢Agent", "context": slow_context,
                    "expected_revision": slow_project_revision, "idempotency_key": "slow-agent",
                },
                headers=_csrf(client),
            )
            assert replay_task.status_code == 200, replay_task.text
            assert replay_task.json()["created"] is False
            assert replay_task.json()["job"]["job_id"] == job_id
            # Retry keeps frozen stale base revision -> conflicts again instead of overwriting.
            project = _project_get(client, project_id)
            retry = client.post(
                f"/api/projects/{project_id}/jobs/{job_id}/retry",
                json={"expected_revision": project["project_revision"], "idempotency_key": "retry-stale"},
                headers=_csrf(client),
            )
            assert retry.status_code == 201, retry.text
            assert retry.json()["retry_of_job_id"] == job_id
            assert retry.json()["attempt"] == 2
            assert worker.run_once() is True
            retried = _job_by_id(_workspace(client, project_id), retry.json()["job_id"])
            assert retried["status"] == "failed"
            assert retried["error_code"] == "revision_conflict"
            assert _timeline(client, project_id)["timeline"]["revision"] == 3
            assert _clips(_timeline(client, project_id)["timeline"], "video")[0]["source_out"] == 2_000_000
            # Cancel while the model call is in flight: result must never commit.
            provider.agent_started = threading.Event()
            provider.agent_release = threading.Event()
            project = _project_get(client, project_id)
            cancel_task = _agent_task(
                client, project_id, instruction="取消中的Agent",
                context=_context(project_id, 3, selected=[video["id"]], track="video-v1"),
                expected_revision=project["project_revision"], key="cancel-agent",
            )
            cancel_job_id = cancel_task["job"]["job_id"]
            cancel_results: list[Any] = []
            cancel_thread = threading.Thread(target=lambda: cancel_results.append(worker.run_once()), daemon=True)
            cancel_thread.start()
            assert provider.agent_started.wait(timeout=15)
            requested = client.post(
                f"/api/projects/{project_id}/jobs/{cancel_job_id}/cancel", headers=_csrf(client),
            )
            assert requested.status_code == 200, requested.text
            assert requested.json()["cancel_requested"] is True
            provider.agent_release.set()
            cancel_thread.join(timeout=20)
            assert cancel_results == [True]
            cancelled_job = _job_by_id(_workspace(client, project_id), cancel_job_id)
            assert cancelled_job["status"] == "cancelled"
            assert cancelled_job["error_code"] == "cancelled"
            assert _timeline(client, project_id)["timeline"]["revision"] == 3
            # Provider failure: one call, explicit failure, no infinite retry; retry succeeds on fresh attempt.
            provider.agent_started = None
            provider.agent_release = None
            provider.agent_status = 500
            calls_before = provider.agent_calls
            project = _project_get(client, project_id)
            failed_task = _agent_task(
                client, project_id, instruction="失败后重试",
                context=_context(project_id, 3, selected=[video["id"]], track="video-v1"),
                expected_revision=project["project_revision"], key="provider-fail",
            )
            failed_job_id = failed_task["job"]["job_id"]
            assert worker.run_once() is True
            failed_job = _job_by_id(_workspace(client, project_id), failed_job_id)
            assert failed_job["status"] == "failed"
            assert failed_job["error_code"] == "provider_error"
            assert failed_job["retryable"] is True if "retryable" in failed_job else True
            assert provider.agent_calls == calls_before + 1
            assert _timeline(client, project_id)["timeline"]["revision"] == 3
            provider.agent_status = 200
            project = _project_get(client, project_id)
            retry_ok = client.post(
                f"/api/projects/{project_id}/jobs/{failed_job_id}/retry",
                json={"expected_revision": project["project_revision"], "idempotency_key": "retry-ok"},
                headers=_csrf(client),
            )
            assert retry_ok.status_code == 201, retry_ok.text
            assert worker.run_once() is True
            ws_ok = _workspace(client, project_id)
            succeeded_retry = _job_by_id(ws_ok, retry_ok.json()["job_id"])
            assert succeeded_retry["status"] == "succeeded", succeeded_retry
            assert succeeded_retry["attempt"] == 2 and succeeded_retry["retry_of_job_id"] == failed_job_id
            assert _job_by_id(ws_ok, failed_job_id)["status"] == "failed"
            assert ws_ok["timeline"]["revision"] == 4
            assert _clips(ws_ok["timeline"], "video")[0]["source_out"] == 1_000_000
            # Waiting proposal + governed approval survives app restart (same SQLite data dir).
            provider.agent_commands = [{
                "type": "set_audio", "clip_id": audio["id"], "volume": 0.2, "muted": False,
            }]
            project = _project_get(client, project_id)
            proposal_task = _agent_task(
                client, project_id, instruction="需要批准的受保护音量",
                context=_context(project_id, 4, selected=[audio["id"]], track="audio-original"),
                expected_revision=project["project_revision"], key="restart-proposal",
            )
            assert worker.run_once() is True
            waiting_id = proposal_task["job"]["job_id"]
            waiting_job = _job_by_id(_workspace(client, project_id), waiting_id)
            assert waiting_job["status"] == "waiting_approval"
        # Restart with a fresh app instance on the same data directory.
        restarted = create_app(
            web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False,
        )
        with _client(restarted) as client2:
            login = client2.post(
                "/api/auth/login", json={"username": "DU05Async", "password": PASSWORD},
                headers={"Origin": ORIGIN},
            )
            assert login.status_code == 200, login.text
            ws = _workspace(client2, project_id)
            assert ws["timeline"]["revision"] == 4
            persisted = _job_by_id(ws, waiting_id)
            assert persisted["status"] == "waiting_approval"
            assert persisted["result"]["conflicts"][0]["property"] == "volume"
            approve = client2.post(
                f"/api/projects/{project_id}/authorizations",
                json={
                    "timeline_id": ws["timeline"]["id"], "expected_revision": 4, "job_id": waiting_id,
                    "grants": [{"clip_id": audio["id"], "property": "volume"}],
                    "idempotency_key": "approve-after-restart",
                },
                headers=_csrf(client2),
            )
            assert approve.status_code == 201, approve.text
            assert approve.json()["new_revision"] == 5
            assert approve.json()["job"]["status"] == "succeeded"
            assert _clips(approve.json()["timeline"], "original")[0]["volume"] == 0.2


def test_du05_provider_missing_failure_timeout_explicit_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    with AgentProvider() as provider:
        # 1) Missing provider key: Job explicitly fails; no provider HTTP call and no revision change.
        app, client, worker, project_id, current = _prepare_empty(
            tmp_path / "missing", monkeypatch, provider, name="DU05NoKey", key=None,
        )
        with client:
            project = _project_get(client, project_id)
            created = _agent_task(
                client, project_id, instruction="未配置模型",
                context=_context(project_id, 1), expected_revision=project["project_revision"],
                key="no-key-task",
            )
            assert worker.run_once() is True
            job = _job_by_id(_workspace(client, project_id), created["job"]["job_id"])
            assert job["status"] == "failed"
            assert job["error_code"] == "provider_not_configured"
            assert provider.agent_calls == 0
            assert _timeline(client, project_id)["timeline"]["revision"] == 1
        # 2) Provider HTTP 500: exactly one call, failed job, no automatic retry loop.
        provider.agent_status = 500
        app2, client2, worker2, pid2, _cur2 = _prepare_empty(
            tmp_path / "http500", monkeypatch, provider, name="DU05Http500",
        )
        with client2:
            project = _project_get(client2, pid2)
            created2 = _agent_task(
                client2, pid2, instruction="上游500",
                context=_context(pid2, 1), expected_revision=project["project_revision"],
                key="http500-task",
            )
            calls_before = provider.agent_calls
            assert worker2.run_once() is True
            job2 = _job_by_id(_workspace(client2, pid2), created2["job"]["job_id"])
            assert job2["status"] == "failed" and job2["error_code"] == "provider_error"
            assert provider.agent_calls == calls_before + 1
            assert _timeline(client2, pid2)["timeline"]["revision"] == 1
            assert len(_doc_payloads(app2, pid2, "timeline")) == 1
        # 3) Provider timeout: explicit timeout failure, one call, no partial write.
        provider.agent_status = 200
        provider.agent_delay_s = 0.4
        app3, client3, worker3, pid3, _cur3 = _prepare_empty(
            tmp_path / "timeout", monkeypatch, provider, name="DU05Timeout",
            extra_env={"AICLIP_TIMEOUT_S": "0.15"},
        )
        with client3:
            project = _project_get(client3, pid3)
            created3 = _agent_task(
                client3, pid3, instruction="上游超时",
                context=_context(pid3, 1), expected_revision=project["project_revision"],
                key="timeout-task",
            )
            calls_before = provider.agent_calls
            assert worker3.run_once() is True
            job3 = _job_by_id(_workspace(client3, pid3), created3["job"]["job_id"])
            assert job3["status"] == "failed" and job3["error_code"] == "provider_timeout"
            assert provider.agent_calls == calls_before + 1
            assert _timeline(client3, pid3)["timeline"]["revision"] == 1
            assert len(_doc_payloads(app3, pid3, "timeline")) == 1
