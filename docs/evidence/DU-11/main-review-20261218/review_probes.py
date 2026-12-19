"""Independent DU11 adversarial probes. All providers are local fakes; no network calls.

Run from the fixed review worktree with the project venv and FFmpeg on PATH:
python -m pytest docs/evidence/DU-11/main-review-20261218/review_probes.py -q --tb=short
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import threading
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server.generation_models import GenerationActionRequest
from server.generation_provider import ProviderResult
from server.services import ServiceError
from server.worker import Worker

ROOT = Path(__file__).resolve().parents[4]
SPEC = importlib.util.spec_from_file_location("du11_developer_test_helpers", ROOT / "tests/p3/test_du11.py")
assert SPEC and SPEC.loader
base = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(base)
env = base.env  # Reuse only fixtures/helpers; assertions below are independent.


def _variant(path: Path, *, width: int = 1280, height: int = 720, duration: int = 2) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c=navy:s={width}x{height}:r=30:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={duration}",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


@pytest.mark.parametrize("kind", ["empty", "garbage", "wrong_size", "wrong_duration"])
def test_candidate_rejection_matrix(env, tmp_path: Path, kind: str) -> None:
    app, client, headers, project_id, provider = env
    if kind == "wrong_size":
        payload = _variant(tmp_path / "wrong-size.mp4", width=640, height=360).read_bytes()
    elif kind == "wrong_duration":
        payload = _variant(tmp_path / "wrong-duration.mp4", duration=3).read_bytes()
    elif kind == "garbage":
        payload = b"this is not an MP4"
    else:
        payload = b""
    provider.download = lambda _url, target: target.write_bytes(payload)
    base._enable(client, project_id, headers)
    request = base._new_request(client, project_id, headers)
    authorized = base._authorize(client, project_id, headers, request)
    base._run_jobs(app)
    job = client.get(f"/api/projects/{project_id}/jobs/{authorized['job']['job_id']}").json()
    current = base._get_request(client, project_id, request["request_id"])
    assets = client.get(f"/api/projects/{project_id}/assets").json()["assets"]
    print("CANDIDATE_REJECT", kind, job["status"], job["error_code"], current["status"], len(assets))
    assert job["status"] == "failed" and job["error_code"] == "invalid_media"
    assert current["status"] == "failed" and current["candidate_asset_id"] is None
    assert assets == []


def test_policy_off_does_not_destroy_original_task_reconciliation(env) -> None:
    """AT049: a free status query must remain available after new generation is off."""
    app, client, headers, project_id, provider = env
    provider.query_error = ServiceError(504, "generation_query_unknown", "unknown", retryable=True)
    base._enable(client, project_id, headers)
    request = base._new_request(client, project_id, headers)
    base._authorize(client, project_id, headers, request)
    base._run_jobs(app)
    assert base._get_request(client, project_id, request["request_id"])["status"] == "reconcile_required"
    provider.query_error = None
    disabled = client.post(f"/api/projects/{project_id}/generation/policy", headers=headers, json={
        "enabled": False, "allowed_purposes": ["broll"],
        "expected_revision": base._project(client, project_id)["project_revision"],
        "idempotency_key": uuid.uuid4().hex,
    })
    assert disabled.status_code == 200
    reconciled = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/reconcile",
        headers=headers, json={"idempotency_key": uuid.uuid4().hex},
    )
    assert reconciled.status_code == 202, reconciled.text
    base._run_jobs(app)
    current = base._get_request(client, project_id, request["request_id"])
    job = client.get(f"/api/projects/{project_id}/jobs/{reconciled.json()['job']['job_id']}").json()
    print("OFF_RECONCILE", current["status"], current["error_code"], job["status"], job["error_code"],
          "submit", provider.submit_calls, "query", provider.query_calls)
    assert current["status"] == "ready_for_review", (
        "closing new generation must not strand an already-submitted Provider task; "
        f"actual request={current['status']}/{current['error_code']}, job={job['status']}/{job['error_code']}"
    )
    assert provider.submit_calls == 1


class BlockingProvider(base.FakeProvider):
    def __init__(self, media: Path) -> None:
        super().__init__(media)
        self.query_entered = threading.Event()
        self.release_query = threading.Event()

    def query(self, task_id: str) -> ProviderResult:
        self.query_calls += 1
        self.query_entered.set()
        assert self.release_query.wait(10), "test did not release query"
        return ProviderResult(
            task_id=task_id, status="SUCCEEDED", video_url=f"fixture://{task_id}",
            request_id="fake-request", usage={"duration": 2, "video_count": 1},
        )


def test_cancel_while_query_in_flight_cannot_leave_cancelled_job_with_ready_candidate(env) -> None:
    app, client, headers, project_id, provider = env
    blocking = BlockingProvider(provider.media)
    app.state.generation_service.provider = blocking
    base._enable(client, project_id, headers)
    request = base._new_request(client, project_id, headers)
    authorized = base._authorize(client, project_id, headers, request)
    worker = Worker(app.state.settings, app.state.database, app.state.project_service,
                    app.state.generation_service.handlers())
    thread = threading.Thread(target=worker.run_once)
    thread.start()
    assert blocking.query_entered.wait(10), "Provider query was not entered"
    cancelled = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/cancel",
        headers=headers, json={"idempotency_key": uuid.uuid4().hex},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["request"]["status"] == "cancelling"
    blocking.release_query.set()
    thread.join(timeout=20)
    assert not thread.is_alive()
    current = base._get_request(client, project_id, request["request_id"])
    job = client.get(f"/api/projects/{project_id}/jobs/{authorized['job']['job_id']}").json()
    print("INFLIGHT_CANCEL", current["status"], current["error_code"], current["candidate_asset_id"],
          job["status"], job["error_code"])
    assert job["status"] == "cancelled"
    assert current["status"] == "reconcile_required", (
        "cancelled Job and ready_for_review request are a split state; "
        f"candidate={current['candidate_asset_id']}"
    )


def test_candidate_publication_crash_does_not_duplicate_asset_on_reconcile(env, monkeypatch) -> None:
    app, client, headers, project_id, provider = env
    base._enable(client, project_id, headers)
    request = base._new_request(client, project_id, headers)
    base._authorize(client, project_id, headers, request)
    original = app.state.asset_service.register_generated

    def crash_after_commit(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("review: crash after Asset commit before request candidate pointer")

    monkeypatch.setattr(app.state.asset_service, "register_generated", crash_after_commit)
    base._run_jobs(app)
    monkeypatch.setattr(app.state.asset_service, "register_generated", original)
    worker = Worker(app.state.settings, app.state.database, app.state.project_service,
                    app.state.generation_service.handlers())
    worker.recover()
    before = client.get(f"/api/projects/{project_id}/assets").json()["assets"]
    current = base._get_request(client, project_id, request["request_id"])
    print("PUBLISH_CRASH_BEFORE_RECONCILE", len(before), current["status"], current["candidate_asset_id"])
    assert len(before) == 1 and current["status"] == "reconcile_required"
    reconciled = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/reconcile",
        headers=headers, json={"idempotency_key": uuid.uuid4().hex},
    )
    assert reconciled.status_code == 202, reconciled.text
    base._run_jobs(app)
    after = client.get(f"/api/projects/{project_id}/assets").json()["assets"]
    current = base._get_request(client, project_id, request["request_id"])
    print("PUBLISH_CRASH_AFTER_RECONCILE", len(after), current["status"], current["candidate_asset_id"],
          [item["asset_id"] for item in after])
    assert provider.submit_calls == 1
    assert len(after) == 1, "same request/provider task produced duplicate candidate Assets"


def test_fingerprint_csrf_owner_and_adopt_undo(env) -> None:
    app, client, headers, project_id, provider = env
    origin = base.ORIGIN
    no_csrf = {"Origin": origin}
    denied = client.post(f"/api/projects/{project_id}/generation/policy", headers=no_csrf, json={
        "enabled": True, "allowed_purposes": ["broll"], "expected_revision": 1,
        "idempotency_key": "missing-csrf-policy",
    })
    assert denied.status_code == 403 and denied.json()["code"] == "csrf_failed"
    base._enable(client, project_id, headers)
    request = base._new_request(client, project_id, headers)
    denied = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/authorize",
        headers=no_csrf, json={"request_fingerprint": request["request_fingerprint"],
            "expected_revision": 2, "expected_timeline_revision": 1, "idempotency_key": uuid.uuid4().hex},
    )
    assert denied.status_code == 403 and provider.submit_calls == 0
    owner = client.get("/api/auth/me").json()["user"]["user_id"]
    fingerprint_payload = {
        "owner_id": owner, "project_id": project_id, "purpose": request["purpose"], "mode": request["mode"],
        "prompt": request["prompt"], "negative_prompt": request["negative_prompt"],
        "duration_us": request["duration_us"], "size": request["size"],
        "reference_asset_ids": request["reference_asset_ids"],
        "reference_content_hashes": request["reference_content_hashes"],
        "source_suggestion_id": request["source_suggestion_id"], "regeneration_of": request["regeneration_of"],
        "timeline_id": request["timeline_id"], "timeline_revision": request["timeline_revision"],
        "target_track_id": request["target_track_id"], "target_timeline_start": request["target_timeline_start"],
        "provider": request["provider"], "model": request["model"],
    }
    canonical = json.dumps(fingerprint_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    assert hashlib.sha256(canonical.encode()).hexdigest() == request["request_fingerprint"]
    mismatch = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/authorize",
        headers=headers, json={"request_fingerprint": "0" * 64, "expected_revision": 2,
            "expected_timeline_revision": 1, "idempotency_key": uuid.uuid4().hex},
    )
    assert mismatch.status_code == 409 and mismatch.json()["code"] == "generation_authorization_mismatch"
    base._authorize(client, project_id, headers, request)
    base._run_jobs(app)
    current = base._get_request(client, project_id, request["request_id"])
    timeline = client.get(f"/api/projects/{project_id}/timeline").json()["timeline"]
    adopted = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/adopt",
        headers=headers, json={"timeline_id": timeline["id"], "expected_revision": timeline["revision"],
            "expected_project_revision": base._project(client, project_id)["project_revision"],
            "idempotency_key": uuid.uuid4().hex},
    )
    assert adopted.status_code == 200, adopted.text
    timeline = adopted.json()["timeline"]["timeline"]
    undone = client.post(f"/api/projects/{project_id}/commands", headers=headers, json={
        "timeline_id": timeline["id"], "expected_revision": timeline["revision"],
        "idempotency_key": uuid.uuid4().hex, "commands": [{"type": "undo"}],
    })
    assert undone.status_code == 200, undone.text
    remaining = [clip for track in undone.json()["timeline"]["tracks"] for clip in track["clips"]
                 if clip.get("asset_id") == current["candidate_asset_id"]]
    assert remaining == []
    other = TestClient(app, base_url=origin, raise_server_exceptions=False)
    assert other.post("/api/auth/register", headers={"Origin": origin}, json={
        "username": "review-other", "password": base.PASSWORD,
    }).status_code == 201
    other_headers = {"Origin": origin, "X-CSRF-Token": other.cookies[base.CSRF_COOKIE]}
    for action in ("cancel", "discard", "adopt", "reconcile"):
        payload = {"idempotency_key": uuid.uuid4().hex}
        if action == "adopt":
            payload.update({"timeline_id": timeline["id"], "expected_revision": timeline["revision"],
                            "expected_project_revision": 2})
        response = other.post(
            f"/api/projects/{project_id}/generation/requests/{request['request_id']}/{action}",
            headers=other_headers, json=payload,
        )
        assert response.status_code == 404, (action, response.text)
    assert provider.submit_calls == 1


def test_successful_adopt_is_persisted_not_just_returned(env) -> None:
    app, client, headers, project_id, provider = env
    base._enable(client, project_id, headers)
    request = base._new_request(client, project_id, headers)
    base._authorize(client, project_id, headers, request)
    base._run_jobs(app)
    timeline = client.get(f"/api/projects/{project_id}/timeline").json()["timeline"]
    adopted = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/adopt",
        headers=headers, json={"timeline_id": timeline["id"], "expected_revision": timeline["revision"],
            "expected_project_revision": base._project(client, project_id)["project_revision"],
            "idempotency_key": uuid.uuid4().hex},
    )
    assert adopted.status_code == 200, adopted.text
    persisted = base._get_request(client, project_id, request["request_id"])
    print("ADOPT_PERSISTENCE", adopted.json()["request"]["status"], persisted["status"],
          persisted["adopted_clip_ids"])
    assert adopted.json()["request"]["status"] == "adopted"
    assert persisted["status"] == "adopted" and persisted["adopted_clip_ids"]


def test_discard_is_persisted_and_blocks_later_adopt(env) -> None:
    app, client, headers, project_id, provider = env
    base._enable(client, project_id, headers)
    request = base._new_request(client, project_id, headers)
    base._authorize(client, project_id, headers, request)
    base._run_jobs(app)
    discarded = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/discard",
        headers=headers, json={"idempotency_key": uuid.uuid4().hex},
    )
    assert discarded.status_code == 200, discarded.text
    persisted = base._get_request(client, project_id, request["request_id"])
    timeline = client.get(f"/api/projects/{project_id}/timeline").json()["timeline"]
    late_adopt = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/adopt",
        headers=headers, json={"timeline_id": timeline["id"], "expected_revision": timeline["revision"],
            "expected_project_revision": base._project(client, project_id)["project_revision"],
            "idempotency_key": uuid.uuid4().hex},
    )
    late_timeline = client.get(f"/api/projects/{project_id}/timeline").json()["timeline"]
    late_clips = [clip for track in late_timeline["tracks"] for clip in track["clips"]
                  if clip.get("asset_id") == persisted["candidate_asset_id"]]
    print("DISCARD_PERSISTENCE", discarded.json()["request"]["status"], persisted["status"],
          "late_adopt", late_adopt.status_code, "late_clips", len(late_clips))
    assert discarded.json()["request"]["status"] == "discarded"
    assert persisted["status"] == "discarded"
    assert late_adopt.status_code == 409 and late_clips == []


def test_queued_cancel_is_persisted_not_just_returned(env) -> None:
    app, client, headers, project_id, provider = env
    base._enable(client, project_id, headers)
    request = base._new_request(client, project_id, headers)
    authorized = base._authorize(client, project_id, headers, request)
    cancelled = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/cancel",
        headers=headers, json={"idempotency_key": uuid.uuid4().hex},
    )
    assert cancelled.status_code == 200, cancelled.text
    persisted = base._get_request(client, project_id, request["request_id"])
    job = client.get(f"/api/projects/{project_id}/jobs/{authorized['job']['job_id']}").json()
    print("CANCEL_PERSISTENCE", cancelled.json()["request"]["status"], persisted["status"], job["status"])
    assert cancelled.json()["request"]["status"] == "cancelled" and job["status"] == "cancelled"
    assert persisted["status"] == "cancelled"
