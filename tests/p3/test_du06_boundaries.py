"""Security, atomicity, property equivalence and low-res cache boundaries."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from test_du05 import (
    AgentProvider, _prepare_stack, _add, _clips, _command, _csrf, _timeline,
    _project_get, _workspace, _job_by_id, _agent_task, _context, _client, _register,
    _doc_counts, _doc_payloads, _export, _probe, _decode, _video, _upload,
)
from test_du06 import _effect


def _task(client, worker, pid, provider, current, commands, key):
    provider.agent_commands = commands
    task = _agent_task(client, pid, instruction="离线边界提案",
        context=_context(pid, current["timeline"]["revision"]),
        expected_revision=_project_get(client, pid)["project_revision"], key=key)
    assert worker.run_once()
    return _job_by_id(_workspace(client, pid), task["job"]["job_id"])


def test_du06_effect_protection_authorization_atomicity_and_no_indirect_audio_bypass(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(tmp_path, monkeypatch, provider, name="DU06Protect")
        with client:
            current = _add(client, pid, current, assets[0], key="add")
            v, a = _clips(current["timeline"], "video")[0], _clips(current["timeline"], "original")[0]
            current = _command(client, pid, current, [_effect(v["id"], scale=1.1, opacity=0.7),
                {"type": "set_audio", "clip_id": a["id"], "volume": 0.4}], key="manual")
            assert _clips(current["timeline"], "video")[0]["protected_properties"] == [
                "effects.transform.opacity", "effects.transform.scale",
            ]
            # Different unprotected transform parameter is allowed.
            job = _task(client, worker, pid, provider, current, [_effect(v["id"], position_x=0.1)], "allowed")
            assert job["status"] == "succeeded", job
            current = _timeline(client, pid)
            # A new volume Effect does not touch Clip.volume but changes the
            # physical gain: it must require a scoped policy authorization.
            gain = {"type": "set_keyframes", "clip_id": a["id"], "registry_id": "volume",
                    "property": "gain", "keyframes": [
                        {"time_us": 0, "value": 0.5}, {"time_us": 2_000_000, "value": 1.0}]}
            job = _task(client, worker, pid, provider, current, [gain], "gain-bypass")
            assert job["status"] == "waiting_approval", job
            assert [c["property"] for c in job["result"]["conflicts"]] == ["audio_gain_policy"]
            grants = [{"clip_id": c["clip_id"], "property": c["property"]} for c in job["result"]["conflicts"]]
            body = {"timeline_id": current["timeline"]["id"], "expected_revision": current["timeline"]["revision"],
                    "job_id": job["job_id"], "idempotency_key": "approve-gain", "grants": grants}
            approved = client.post(f"/api/projects/{pid}/authorizations", json=body, headers=_csrf(client))
            assert approved.status_code == 201, approved.text
            assert approved.json()["authorizations"][0]["status"] == "consumed"
            replay = client.post(f"/api/projects/{pid}/authorizations", json=body, headers=_csrf(client))
            assert replay.status_code == 200 and replay.json()["created"] is False
            current = _timeline(client, pid)
            # Static scale protection also applies to removal, new keyframes
            # cannot alter static scale silently without same semantic protection.
            job = _task(client, worker, pid, provider, current,
                [{"type": "remove_effect", "clip_id": v["id"], "registry_id": "transform"}], "remove")
            assert job["status"] == "waiting_approval"
            assert {c["property"] for c in job["result"]["conflicts"]} == {
                "effects.transform.opacity", "effects.transform.scale",
            }
            # Bad second command does not publish first valid mutation.
            counts = _doc_counts(app, pid)
            failed = _command(client, pid, current, [_effect(v["id"], scale=1.3),
                {"type": "set_keyframes", "clip_id": v["id"], "registry_id": "transform",
                 "property": "scale", "keyframes": [{"time_us": 2_000_001, "value": 1.4}]}],
                key="atomic", expected_status=422)
            assert failed["code"] == "invalid_edit"
            assert _doc_counts(app, pid) == counts
            assert _timeline(client, pid)["timeline"]["revision"] == current["timeline"]["revision"]
            # Old CAS is rejected.
            _command(client, pid, {"timeline": {**current["timeline"], "revision": 1}},
                     [_effect(v["id"], opacity=0.6)], key="cas", expected_status=409)
            # New animation is a physical override of protected static scale.
            job = _task(client, worker, pid, provider, current, [{
                "type": "set_keyframes", "clip_id": v["id"], "registry_id": "transform",
                "property": "scale", "keyframes": [{"time_us": 0, "value": 1.5}],
            }], "scale-via-curve")
            assert job["status"] == "waiting_approval"
            assert [c["property"] for c in job["result"]["conflicts"]] == ["effective.transform.scale"]


def test_du06_preview_permissions_stale_cache_corrupt_media_and_old_export_preservation(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(tmp_path, monkeypatch, provider, name="DU06Preview")
        with client:
            current = _add(client, pid, current, assets[0], key="add")
            v = _clips(current["timeline"], "video")[0]
            body = {"timeline_id": current["timeline"]["id"], "expected_revision": 2, "idempotency_key": "preview"}
            stranger = _client(app)
            _register(stranger, "DU06Stranger")
            assert stranger.post(f"/api/projects/{pid}/preview-jobs", json=body, headers=_csrf(stranger)).status_code == 404
            assert client.post(f"/api/projects/{pid}/preview-jobs", json=body).status_code == 403
            assert stranger.post(f"/api/projects/{pid}/command-previews", json={**body, "commands": [_effect(v["id"], scale=1.1)]},
                                 headers=_csrf(stranger)).status_code == 404
            queued = client.post(f"/api/projects/{pid}/preview-jobs", json=body, headers=_csrf(client))
            assert queued.status_code == 202
            current = _command(client, pid, current, [_effect(v["id"], opacity=0.8)], key="advance")
            # Old frozen preview may finish as historical; it cannot set any
            # current formal artifact or mutate the current Timeline.
            assert worker.run_once()
            job = _job_by_id(_workspace(client, pid), queued.json()["job"]["job_id"])
            assert job["status"] == "succeeded", job
            assert job["result"]["timeline_revision"] == 2
            assert _workspace(client, pid)["last_success_artifact_id"] is None
            assert _timeline(client, pid)["timeline"]["revision"] == 3
            artifact_id = job["result"]["artifact_id"]
            media_url = f"/api/projects/{pid}/artifacts/{artifact_id}/download"
            assert stranger.get(media_url).status_code == 404
            assert client.get(media_url).status_code == 200
            assert client.post(f"/api/projects/{pid}/preview-jobs",
                json={**body, "idempotency_key": "stale"}, headers=_csrf(client)).status_code == 409
            body = {**body, "expected_revision": 3, "idempotency_key": "r3"}
            fresh = client.post(f"/api/projects/{pid}/preview-jobs", json=body, headers=_csrf(client))
            assert fresh.status_code == 202
            assert worker.run_once()
            fresh_job = _job_by_id(_workspace(client, pid), fresh.json()["job"]["job_id"])
            assert fresh_job["status"] == "succeeded", fresh_job
            artifact = fresh_job["result"]["artifact_id"]
            path, _ = app.state.timeline_service.renderer().artifacts.download_path(_owner(app, pid), pid, artifact)
            path.write_bytes(b"corrupted-preview")
            new = client.post(f"/api/projects/{pid}/preview-jobs",
                json={**body, "idempotency_key": "cache-invalid"}, headers=_csrf(client))
            assert new.status_code == 202, new.text
            assert new.json()["job"]["job_id"] != fresh_job["job_id"]
            assert worker.run_once()
            assert _job_by_id(_workspace(client, pid), new.json()["job"]["job_id"])["status"] == "succeeded"
            conflict = client.post(f"/api/projects/{pid}/preview-jobs",
                json={**body, "idempotency_key": "preview"}, headers=_csrf(client))
            assert conflict.status_code == 409 and conflict.json()["code"] == "idempotency_conflict"
            monkeypatch.setattr("server.preview.REGISTRY_VERSION", "du06.cache-test")
            versioned = client.post(f"/api/projects/{pid}/preview-jobs",
                json={**body, "idempotency_key": "registry-version"}, headers=_csrf(client))
            assert versioned.status_code == 202
            assert versioned.json()["job"]["input_hash"] != new.json()["job"]["input_hash"]
            assert worker.run_once()


def test_du06_preview_restart_cancel_and_lease_fencing_preserves_formal_output(tmp_path, monkeypatch):
    from dataclasses import replace
    from server.jobs import LeaseLost
    from server.preview import PreviewService
    from server.worker import JobContext
    from test_du05 import _worker
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(tmp_path, monkeypatch, provider, name="DU06Fence")
        with client:
            current = _add(client, pid, current, assets[0], key="add")
            export = _export(client, pid, current, key="formal")
            assert worker.run_once()
            ws = _workspace(client, pid)
            assert _job_by_id(ws, export["job"]["job_id"])["status"] == "succeeded"
            formal = ws["artifacts"][0]
            body = {"timeline_id": current["timeline"]["id"], "expected_revision": 2, "idempotency_key": "queued"}
            queued = client.post(f"/api/projects/{pid}/preview-jobs", json=body, headers=_csrf(client)).json()["job"]
            # A fresh Worker object on the same SQLite data handles the queued Job.
            restarted = _worker(app)
            assert restarted.run_once()
            assert _job_by_id(_workspace(client, pid), queued["job_id"])["status"] == "succeeded"
            clip = _clips(current["timeline"], "video")[0]
            current = _command(client, pid, current, [_effect(clip["id"], opacity=0.8)], key="advance")
            body.update(expected_revision=3, idempotency_key="cancel")
            cancel = client.post(f"/api/projects/{pid}/preview-jobs", json=body, headers=_csrf(client)).json()["job"]
            response = client.post(f"/api/projects/{pid}/jobs/{cancel['job_id']}/cancel", headers=_csrf(client))
            assert response.status_code == 200 and response.json()["status"] == "cancelled"
            assert client.get(formal["download_url"]).status_code == 200
            body["idempotency_key"] = "lease"
            fresh = client.post(f"/api/projects/{pid}/preview-jobs", json=body, headers=_csrf(client)).json()["job"]
            jobs = app.state.timeline_service.jobs
            claim = jobs.claim(worker_id="old-worker", lease_seconds=30, now=1000)
            assert claim.job_id == fresh["job_id"]
            assert jobs.recover(now=1030)["interrupted"] == 1
            # Render work may finish, but publication cannot pass the old lease.
            with pytest.raises(LeaseLost):
                PreviewService(app.state.timeline_service).render(claim, _NoCheckContext())
            assert jobs.get(_owner(app, pid), pid, fresh["job_id"]).status == "interrupted"
            assert _workspace(client, pid)["last_success_artifact_id"] == formal["artifact_id"]
            assert client.get(formal["download_url"]).status_code == 200


class _NoCheckContext:
    import threading
    cancel_event = threading.Event()
    def check(self, **_): pass


def _owner(app, pid):
    with app.state.database.read() as connection:
        return connection.execute("SELECT owner_id FROM projects WHERE project_id=?", (pid,)).fetchone()[0]


def test_du06_transition_rejects_short_multi_adjacency_and_explicit_ripple(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name="DU06Time", videos=2)
        with client:
            for i, asset in enumerate(assets):
                current = _add(client, pid, current, asset, key=f"add-{i}")
            current = _add(client, pid, current, assets[0], key="add-3")
            clips = _clips(current["timeline"], "video")
            current = _command(client, pid, current, [{"type": "subtitle", "text": "独立字幕",
                "timeline_start": 4_000_000, "timeline_end": 5_000_000}], key="cue")
            t = {"type": "set_transition", "clip_id": clips[0]["id"], "to_clip_id": clips[1]["id"],
                 "transition_type": "cross_dissolve", "duration_us": 1_000_000, "ripple_mode": "linked"}
            current = _command(client, pid, current, [t], key="t1")
            assert current["timeline"]["duration_us"] == 5_000_000
            assert _clips(current["timeline"], "subtitle")[0]["timeline_start"] == 4_000_000
            _command(client, pid, current, [{**t, "clip_id": clips[1]["id"], "to_clip_id": clips[2]["id"]}],
                     key="multi-too-long", expected_status=422)
            _command(client, pid, current, [{**t, "duration_us": 2_000_000}], key="too-long", expected_status=422)
            _command(client, pid, current, [{**t, "duration_us": 1}], key="too-short", expected_status=422)
            _command(client, pid, current, [{**t, "to_clip_id": clips[2]["id"]}], key="not-neighbor", expected_status=422)
            # Replacing a 1s overlap with 0.5s returns 0.5s exactly once, including
            # explicitly selected independent downstream subtitles.
            current = _command(client, pid, current, [{**t, "duration_us": 500_000,
                "ripple_mode": "all_downstream"}], key="change-overlap")
            assert _clips(current["timeline"], "video")[1]["timeline_start"] == 1_500_000
            assert _clips(current["timeline"], "video")[2]["timeline_start"] == 3_500_000
            assert _clips(current["timeline"], "subtitle")[0]["timeline_start"] == 4_500_000
            assert current["timeline"]["duration_us"] == 5_500_000
