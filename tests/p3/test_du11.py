"""DU11 controlled generation. Loopback/fake providers are not real acceptance."""
from __future__ import annotations

import json
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, create_app
from server.generation_models import GenerationAdoptRequest
from server.generation_provider import ProviderResult, ProviderSubmission
from server.services import ServiceError
from server.worker import Worker

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


class FakeProvider:
    def __init__(self, media: Path) -> None:
        self.media = media
        self.submit_calls = 0
        self.query_calls = 0
        self.cancel_calls = 0
        self.empty = False
        self.submit_error: ServiceError | None = None
        self.query_error: ServiceError | None = None

    def submit(self, request: dict[str, Any], references: list[str]) -> ProviderSubmission:
        self.submit_calls += 1
        assert not references
        if self.submit_error:
            raise self.submit_error
        return ProviderSubmission(task_id=f"fake-task-{self.submit_calls}", request_id="fake-request")

    def query(self, task_id: str) -> ProviderResult:
        self.query_calls += 1
        if self.query_error:
            raise self.query_error
        return ProviderResult(
            task_id=task_id, status="SUCCEEDED", video_url=f"fixture://{task_id}",
            request_id="fake-request", usage={"duration": 2, "video_count": 1},
        )

    def download(self, url: str, target: Path) -> None:
        target.write_bytes(b"" if self.empty else self.media.read_bytes())

    def cancel(self, task_id: str) -> None:
        self.cancel_calls += 1
        raise ServiceError(409, "provider_cancel_unsupported", "Provider不支持取消")


def _video(path: Path) -> Path:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "color=c=navy:s=1280x720:r=30:d=2",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    app = create_app(data_dir=tmp_path / "data#workspace", secure_cookies=False)
    provider = FakeProvider(_video(tmp_path / "provider-result.mp4"))
    with TestClient(app, base_url=ORIGIN, raise_server_exceptions=False) as client:
        assert client.post("/api/auth/register", headers={"Origin": ORIGIN}, json={
            "username": "du11-owner", "password": PASSWORD,
        }).status_code == 201
        headers = {"Origin": ORIGIN, "X-CSRF-Token": client.cookies[CSRF_COOKIE]}
        project = client.post("/api/projects", headers=headers, json={
            "name": "DU11", "start_mode": "assets", "idempotency_key": "du11-project",
        }).json()
        app.state.generation_service.provider = provider
        yield app, client, headers, project["project_id"], provider


def _project(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}")
    assert response.status_code == 200, response.text
    return response.json()


def _enable(client: TestClient, project_id: str, headers: dict[str, str], purposes=None) -> dict[str, Any]:
    response = client.post(f"/api/projects/{project_id}/generation/policy", headers=headers, json={
        "enabled": True, "allowed_purposes": purposes or ["broll"],
        "expected_revision": _project(client, project_id)["project_revision"],
        "idempotency_key": uuid.uuid4().hex,
    })
    assert response.status_code == 200, response.text
    return response.json()


def _new_request(client: TestClient, project_id: str, headers: dict[str, str], **changes: Any) -> dict[str, Any]:
    timeline_response = client.get(f"/api/projects/{project_id}/timeline")
    assert timeline_response.status_code == 200, timeline_response.text
    timeline = timeline_response.json()["timeline"]
    payload = {
        "purpose": "broll", "mode": "text_to_video", "prompt": "蓝色校园空镜，固定镜头",
        "negative_prompt": "", "duration_us": 2_000_000, "size": "1280*720",
        "reference_asset_ids": [], "target_track_id": "video-v1", "target_timeline_start": None,
        "expected_revision": _project(client, project_id)["project_revision"],
        "expected_timeline_revision": timeline["revision"], "idempotency_key": uuid.uuid4().hex,
        **changes,
    }
    response = client.post(f"/api/projects/{project_id}/generation/requests", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()["request"]


def _authorize(client: TestClient, project_id: str, headers: dict[str, str], request: dict[str, Any]):
    response = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/authorize",
        headers=headers, json={
            "request_fingerprint": request["request_fingerprint"],
            "expected_revision": _project(client, project_id)["project_revision"],
            "expected_timeline_revision": request["timeline_revision"], "idempotency_key": uuid.uuid4().hex,
        },
    )
    assert response.status_code == 202, response.text
    return response.json()


def _run_jobs(app: Any) -> None:
    worker = Worker(app.state.settings, app.state.database, app.state.project_service, {
        **app.state.generation_service.handlers(), **app.state.timeline_service.handlers(),
    })
    for _ in range(8):
        if not worker.run_once():
            return
    raise AssertionError("job queue did not become idle")


def _get_request(client: TestClient, project_id: str, request_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/generation")
    assert response.status_code == 200, response.text
    return next(item for item in response.json()["requests"] if item["request_id"] == request_id)


@pytest.mark.parametrize("purpose", ["broll", "transition", "intro_outro", "explainer"])
def test_controlled_generate_preview_adopt_and_real_export(env, purpose) -> None:
    app, client, headers, project_id, provider = env
    create_payload = {
        "purpose": "broll", "mode": "text_to_video", "prompt": "不应发送",
        "duration_us": 2_000_000, "size": "1280*720", "reference_asset_ids": [],
        "target_track_id": "video-v1", "target_timeline_start": None,
        "expected_revision": 1, "expected_timeline_revision": 1, "idempotency_key": "blocked-generation",
    }
    blocked = client.post(f"/api/projects/{project_id}/generation/requests", headers=headers, json=create_payload)
    assert blocked.status_code == 403 and blocked.json()["code"] == "generation_disabled"
    assert provider.submit_calls == 0

    _enable(client, project_id, headers, [purpose])
    request = _new_request(client, project_id, headers, purpose=purpose)
    assert request["purpose"] == purpose
    assert request["status"] == "awaiting_approval" and request["job_id"] is None
    authorized = _authorize(client, project_id, headers, request)
    job_id = authorized["job"]["job_id"]
    assert authorized["created"] is True and authorized["job"]["status"] == "queued"
    assert provider.submit_calls == 0

    _run_jobs(app)
    ready = _get_request(client, project_id, request["request_id"])
    assert ready["status"] == "ready_for_review" and ready["candidate_asset_id"]
    assert provider.submit_calls == 1 and provider.query_calls == 1
    candidate = client.get(
        f"/api/projects/{project_id}/assets/{ready['candidate_asset_id']}/media"
    )
    assert candidate.status_code == 200 and len(candidate.content) > 1000
    snapshot = client.get(f"/api/projects/{project_id}/generation").json()
    assert snapshot["usage"]["generated_duration_us"] == 2_000_000
    assert snapshot["usage"]["adopted_generated_duration_us"] == 0
    asset = next(a for a in client.get(f"/api/projects/{project_id}/assets").json()["assets"]
                 if a["asset_id"] == ready["candidate_asset_id"])
    assert asset["origin"] == "generated"
    assert asset["provenance"]["review_status"] == "candidate"
    assert asset["provenance"]["provider_task_id"] == "fake-task-1"
    assert asset["provenance"]["license"] == "provider_terms_unverified"

    current = client.get(f"/api/projects/{project_id}/timeline").json()
    premature = client.post(f"/api/projects/{project_id}/commands", headers=headers, json={
        "timeline_id": current["timeline"]["id"], "expected_revision": current["timeline"]["revision"],
        "idempotency_key": uuid.uuid4().hex,
        "commands": [{"type": "add_clip", "track_id": "video-v1", "asset_id": ready["candidate_asset_id"],
                      "loop": False, "audio_mode": "linked"}],
    })
    assert premature.status_code == 422 and premature.json()["code"] == "generation_review_required"
    adopted = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/adopt",
        headers=headers, json={
            "timeline_id": current["timeline"]["id"], "expected_revision": current["timeline"]["revision"],
            "expected_project_revision": _project(client, project_id)["project_revision"],
            "idempotency_key": uuid.uuid4().hex,
        },
    )
    assert adopted.status_code == 200, adopted.text
    persisted = _get_request(client, project_id, request["request_id"])
    assert persisted["status"] == "adopted" and persisted["adopted_clip_ids"]
    timeline = adopted.json()["timeline"]["timeline"]
    generated_clips = [clip for track in timeline["tracks"] for clip in track["clips"]
                       if clip.get("asset_id") == ready["candidate_asset_id"]]
    assert generated_clips
    usage = client.get(f"/api/projects/{project_id}/generation").json()["usage"]
    assert usage["adopted_generated_duration_us"] == 2_000_000
    assert usage["timeline_duration_us"] == 2_000_000

    exported = client.post(f"/api/projects/{project_id}/export-jobs", headers=headers, json={
        "timeline_id": timeline["id"], "expected_revision": timeline["revision"],
        "idempotency_key": uuid.uuid4().hex, "normalization_authorization_id": None,
    })
    assert exported.status_code == 202, exported.text
    _run_jobs(app)
    job = client.get(f"/api/projects/{project_id}/jobs/{exported.json()['job']['job_id']}").json()
    assert job["status"] == "succeeded", job
    artifacts = client.get(f"/api/projects/{project_id}/artifacts").json()["artifacts"]
    assert len(artifacts) == 1
    download = client.get(f"/api/projects/{project_id}/artifacts/{artifacts[0]['artifact_id']}/download")
    assert download.status_code == 200 and len(download.content) > 1000


def test_policy_race_blocks_queued_submit_and_generic_retry(env) -> None:
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    authorized = _authorize(client, project_id, headers, request)
    project = _project(client, project_id)
    disabled = client.post(f"/api/projects/{project_id}/generation/policy", headers=headers, json={
        "enabled": False, "allowed_purposes": ["broll"], "expected_revision": project["project_revision"],
        "idempotency_key": uuid.uuid4().hex,
    })
    assert disabled.status_code == 200
    _run_jobs(app)
    job = authorized["job"]
    failed = client.get(f"/api/projects/{project_id}/jobs/{job['job_id']}").json()
    assert failed["status"] == "failed" and failed["error_code"] == "generation_disabled"
    assert provider.submit_calls == 0
    retry = client.post(f"/api/projects/{project_id}/jobs/{job['job_id']}/retry", headers=headers, json={
        "expected_revision": _project(client, project_id)["project_revision"], "idempotency_key": uuid.uuid4().hex,
    })
    assert retry.status_code == 409 and retry.json()["code"] == "generation_new_authorization_required"


def test_empty_candidate_and_unknown_submit_never_silently_retry(env) -> None:
    app, client, headers, project_id, provider = env
    provider.empty = True
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    authorized = _authorize(client, project_id, headers, request)
    _run_jobs(app)
    failed = client.get(f"/api/projects/{project_id}/jobs/{authorized['job']['job_id']}").json()
    assert failed["status"] == "failed" and failed["error_code"] == "invalid_media"
    assert client.get(f"/api/projects/{project_id}/assets").json()["assets"] == []

    provider.empty = False
    provider.submit_error = ServiceError(504, "generation_submit_unknown", "提交结果未知", retryable=False)
    second = _new_request(client, project_id, headers)
    _authorize(client, project_id, headers, second)
    _run_jobs(app)
    assert provider.submit_calls == 2
    assert _get_request(client, project_id, second["request_id"])["status"] == "reconcile_required"


def test_purpose_permission_and_regenerate_require_new_authorization(env) -> None:
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers)
    bad = client.post(f"/api/projects/{project_id}/generation/requests", headers=headers, json={
        "purpose": "transition", "mode": "text_to_video", "prompt": "未授权用途",
        "duration_us": 2_000_000, "size": "1280*720", "reference_asset_ids": [],
        "target_track_id": "video-v1", "target_timeline_start": None,
        "expected_revision": 2, "expected_timeline_revision": 1, "idempotency_key": uuid.uuid4().hex,
    })
    assert bad.status_code == 403 and bad.json()["code"] == "generation_purpose_disabled"
    request = _new_request(client, project_id, headers)
    _authorize(client, project_id, headers, request)
    _run_jobs(app)
    request = _get_request(client, project_id, request["request_id"])
    discard_key = uuid.uuid4().hex
    discarded = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/discard",
        headers=headers, json={"idempotency_key": discard_key},
    )
    assert discarded.status_code == 200, discarded.text
    assert discarded.json()["request"]["status"] == "discarded"
    replay = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/discard",
        headers=headers, json={"idempotency_key": discard_key},
    )
    assert replay.status_code == 200 and replay.json()["request"]["status"] == "discarded"
    candidate_id = request["candidate_asset_id"]
    current = client.get(f"/api/projects/{project_id}/timeline").json()["timeline"]
    assert _get_request(client, project_id, request["request_id"])["status"] == "discarded"
    late_adopt = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/adopt",
        headers=headers, json={
            "timeline_id": current["id"], "expected_revision": current["revision"],
            "expected_project_revision": _project(client, project_id)["project_revision"],
            "idempotency_key": uuid.uuid4().hex,
        },
    )
    assert late_adopt.status_code == 409
    direct_add = client.post(f"/api/projects/{project_id}/commands", headers=headers, json={
        "timeline_id": current["id"], "expected_revision": current["revision"],
        "idempotency_key": uuid.uuid4().hex,
        "commands": [{"type": "add_clip", "track_id": "video-v1", "asset_id": candidate_id,
                      "loop": False, "audio_mode": "linked"}],
    })
    assert direct_add.status_code == 422 and direct_add.json()["code"] == "generation_review_required"
    regenerated = _new_request(client, project_id, headers, regeneration_of=request["request_id"])
    assert regenerated["status"] == "awaiting_approval"
    assert provider.submit_calls == 1


def test_other_user_cannot_read_or_authorize_generation(env) -> None:
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    other = TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)
    assert other.post("/api/auth/register", headers={"Origin": ORIGIN}, json={
        "username": "du11-other", "password": PASSWORD,
    }).status_code == 201
    other_headers = {"Origin": ORIGIN, "X-CSRF-Token": other.cookies[CSRF_COOKIE]}
    assert other.get(f"/api/projects/{project_id}/generation").status_code == 404
    denied = other.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/authorize",
        headers=other_headers, json={
            "request_fingerprint": request["request_fingerprint"], "expected_revision": 2,
            "expected_timeline_revision": 1, "idempotency_key": uuid.uuid4().hex,
        },
    )
    assert denied.status_code == 404
    assert provider.submit_calls == 0


def test_ai_suggestion_is_separate_from_paid_video_submission(env, monkeypatch) -> None:
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers)
    monkeypatch.setattr(app.state.generation_service.agents, "_call_provider", lambda *args: json.dumps({
        "suggestions": [{
            "purpose": "broll", "prompt": "图书馆窗外校园空镜", "rationale": "补充场景转换",
            "duration_us": 2_000_000, "reference_asset_ids": [],
        }],
    }))
    created = client.post(f"/api/projects/{project_id}/generation/suggestion-jobs", headers=headers, json={
        "instruction": "为当前项目建议一个补充空镜", "expected_revision": _project(client, project_id)["project_revision"],
        "idempotency_key": uuid.uuid4().hex,
    })
    assert created.status_code == 202, created.text
    _run_jobs(app)
    job = client.get(f"/api/projects/{project_id}/jobs/{created.json()['job']['job_id']}").json()
    assert job["status"] == "succeeded" and job["result"]["suggestions"][0]["purpose"] == "broll"
    assert provider.submit_calls == 0


def test_policy_and_authorization_replays_never_duplicate_submit_or_revision(env) -> None:
    app, client, headers, project_id, provider = env
    policy_key = uuid.uuid4().hex
    policy_body = {
        "enabled": True, "allowed_purposes": ["broll"], "expected_revision": 1,
        "idempotency_key": policy_key,
    }
    first = client.post(f"/api/projects/{project_id}/generation/policy", headers=headers, json=policy_body)
    replay = client.post(f"/api/projects/{project_id}/generation/policy", headers=headers, json=policy_body)
    assert first.status_code == 200 and first.json()["created"] is True
    assert replay.status_code == 200 and replay.json()["created"] is False
    assert _project(client, project_id)["project_revision"] == 2

    request = _new_request(client, project_id, headers)
    authorize_key = uuid.uuid4().hex
    authorize_body = {
        "request_fingerprint": request["request_fingerprint"],
        "expected_revision": _project(client, project_id)["project_revision"],
        "expected_timeline_revision": request["timeline_revision"], "idempotency_key": authorize_key,
    }
    path = f"/api/projects/{project_id}/generation/requests/{request['request_id']}/authorize"
    authorized = client.post(path, headers=headers, json=authorize_body)
    assert authorized.status_code == 202
    _run_jobs(app)
    replayed = client.post(path, headers=headers, json=authorize_body)
    assert replayed.status_code == 200 and replayed.json()["created"] is False
    assert replayed.json()["job"]["job_id"] == authorized.json()["job"]["job_id"]
    assert provider.submit_calls == 1


def test_auto_mode_still_waits_for_explicit_authorization(env) -> None:
    app, client, headers, project_id, provider = env
    with app.state.database.write() as connection:
        state = json.loads(connection.execute(
            "SELECT state_json FROM projects WHERE project_id = ?", (project_id,),
        ).fetchone()[0])
        state["workflow_mode"] = "auto"
        connection.execute(
            "UPDATE projects SET state_json = ? WHERE project_id = ?",
            (json.dumps(state), project_id),
        )
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    assert request["status"] == "awaiting_approval" and request["job_id"] is None
    _run_jobs(app)
    assert provider.submit_calls == 0
    assert client.get(f"/api/projects/{project_id}/jobs").json()["jobs"] == []


def test_worker_recovery_reconciles_original_task_without_new_submission(env) -> None:
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    authorized = _authorize(client, project_id, headers, request)
    claimed = app.state.job_service.claim(worker_id="worker-before-restart")
    assert claimed and claimed.job_id == authorized["job"]["job_id"]
    submission = provider.submit({}, [])
    app.state.generation_service._mark_provider_task(claimed, submission.task_id)
    with app.state.database.write() as connection:
        connection.execute("UPDATE jobs SET lease_expires_at = 0 WHERE job_id = ?", (claimed.job_id,))
    worker = Worker(app.state.settings, app.state.database, app.state.project_service,
                    app.state.generation_service.handlers())
    recovered = worker.recover()
    assert recovered["interrupted"] == 1 and recovered["generation_reconcile_required"] == 1
    uncertain = _get_request(client, project_id, request["request_id"])
    assert uncertain["status"] == "reconcile_required" and uncertain["provider_task_id"] == submission.task_id
    assert provider.submit_calls == 1

    reconciled = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/reconcile",
        headers=headers, json={"idempotency_key": uuid.uuid4().hex},
    )
    assert reconciled.status_code == 202, reconciled.text
    base = f"/api/projects/{project_id}/generation/requests/{request['request_id']}"
    app.state.generation_service.recover_interrupted()
    pending = _get_request(client, project_id, request["request_id"])
    assert pending["status"] == "queued"
    assert pending["job_id"] == reconciled.json()["job"]["job_id"]
    rejected = client.post(f"{base}/discard", headers=headers, json={"idempotency_key": uuid.uuid4().hex})
    assert rejected.status_code == 409
    duplicate = client.post(f"{base}/reconcile", headers=headers, json={"idempotency_key": uuid.uuid4().hex})
    assert duplicate.status_code == 200 and duplicate.json()["created"] is False
    assert duplicate.json()["job"]["job_id"] == pending["job_id"]
    _run_jobs(app)
    ready = _get_request(client, project_id, request["request_id"])
    assert ready["status"] == "ready_for_review" and ready["candidate_asset_id"]
    assert provider.submit_calls == 1


def test_query_unknown_uses_reconcile_without_resubmit(env) -> None:
    app, client, headers, project_id, provider = env
    provider.query_error = ServiceError(504, "generation_query_unknown", "结果未知", retryable=True)
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    _authorize(client, project_id, headers, request)
    _run_jobs(app)
    uncertain = _get_request(client, project_id, request["request_id"])
    assert uncertain["status"] == "reconcile_required" and uncertain["provider_task_id"] == "fake-task-1"
    assert provider.submit_calls == 1
    disabled = client.post(f"/api/projects/{project_id}/generation/policy", headers=headers, json={
        "enabled": False, "allowed_purposes": [],
        "expected_revision": _project(client, project_id)["project_revision"],
        "idempotency_key": uuid.uuid4().hex,
    })
    assert disabled.status_code == 200
    provider.query_error = None
    reconciled = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/reconcile",
        headers=headers, json={"idempotency_key": uuid.uuid4().hex},
    )
    assert reconciled.status_code == 202, reconciled.text
    _run_jobs(app)
    assert _get_request(client, project_id, request["request_id"])["status"] == "ready_for_review"
    assert provider.submit_calls == 1


def test_lost_adopt_response_can_retry_without_duplicate_clip(env, monkeypatch) -> None:
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    _authorize(client, project_id, headers, request)
    _run_jobs(app)
    ready = _get_request(client, project_id, request["request_id"])
    service = app.state.generation_service
    owner = client.get("/api/auth/me").json()["user"]["user_id"]
    current = client.get(f"/api/projects/{project_id}/timeline").json()["timeline"]
    original = service.timelines.execute

    def lose_response(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("simulated response loss after committed Timeline")

    monkeypatch.setattr(service.timelines, "execute", lose_response)
    with pytest.raises(RuntimeError, match="simulated response loss"):
        service.adopt(owner, project_id, request["request_id"], GenerationAdoptRequest(
            timeline_id=current["id"], expected_revision=current["revision"],
            expected_project_revision=_project(client, project_id)["project_revision"],
            idempotency_key=uuid.uuid4().hex,
        ))
    monkeypatch.setattr(service.timelines, "execute", original)
    assert _get_request(client, project_id, request["request_id"])["status"] == "adopting"
    latest_timeline = client.get(f"/api/projects/{project_id}/timeline").json()["timeline"]
    replay = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/adopt",
        headers=headers, json={
            "timeline_id": latest_timeline["id"], "expected_revision": latest_timeline["revision"],
            "expected_project_revision": _project(client, project_id)["project_revision"],
            "idempotency_key": uuid.uuid4().hex,
        },
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["request"]["status"] == "adopted"
    final = client.get(f"/api/projects/{project_id}/timeline").json()["timeline"]
    matches = [clip for track in final["tracks"] if track["kind"] == "video"
               for clip in track["clips"] if clip.get("asset_id") == ready["candidate_asset_id"]]
    assert len(matches) == 1
    assert provider.submit_calls == 1


def test_generic_cancel_cannot_desynchronize_generation_request(env) -> None:
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    authorized = _authorize(client, project_id, headers, request)
    job_id = authorized["job"]["job_id"]
    generic = client.post(f"/api/projects/{project_id}/jobs/{job_id}/cancel", headers=headers)
    assert generic.status_code == 409 and generic.json()["code"] == "generation_cancel_via_request"
    key = uuid.uuid4().hex
    cancelled = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/cancel",
        headers=headers, json={"idempotency_key": key},
    )
    assert cancelled.status_code == 200 and cancelled.json()["request"]["status"] == "cancelled"
    replay = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/cancel",
        headers=headers, json={"idempotency_key": key},
    )
    assert replay.status_code == 200
    assert _get_request(client, project_id, request["request_id"])["status"] == "cancelled"
    assert client.get(f"/api/projects/{project_id}/jobs/{job_id}").json()["status"] == "cancelled"
    _run_jobs(app)
    assert provider.submit_calls == 0


class BlockingProvider(FakeProvider):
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


def test_inflight_cancel_compensates_worker_and_request_consistently(env) -> None:
    app, client, headers, project_id, provider = env
    blocking = BlockingProvider(provider.media)
    app.state.generation_service.provider = blocking
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    authorized = _authorize(client, project_id, headers, request)
    worker = Worker(app.state.settings, app.state.database, app.state.project_service,
                    app.state.generation_service.handlers())
    thread = threading.Thread(target=worker.run_once)
    thread.start()
    assert blocking.query_entered.wait(10)
    cancelled = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/cancel",
        headers=headers, json={"idempotency_key": uuid.uuid4().hex},
    )
    assert cancelled.status_code == 200 and cancelled.json()["request"]["status"] == "cancelling"
    blocking.release_query.set()
    thread.join(timeout=20)
    assert not thread.is_alive()
    current = _get_request(client, project_id, request["request_id"])
    job = client.get(f"/api/projects/{project_id}/jobs/{authorized['job']['job_id']}").json()
    assert job["status"] == "cancelled"
    assert current["status"] == "reconcile_required" and current["provider_task_id"]
    assert blocking.submit_calls == 1


def test_crash_after_asset_commit_reuses_candidate_on_reconcile(env, monkeypatch) -> None:
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    _authorize(client, project_id, headers, request)
    original = app.state.asset_service.register_generated

    def crash_after_commit(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("crash after Asset commit before request candidate pointer")

    monkeypatch.setattr(app.state.asset_service, "register_generated", crash_after_commit)
    _run_jobs(app)
    monkeypatch.setattr(app.state.asset_service, "register_generated", original)
    worker = Worker(app.state.settings, app.state.database, app.state.project_service,
                    app.state.generation_service.handlers())
    worker.recover()
    before = client.get(f"/api/projects/{project_id}/assets").json()["assets"]
    assert len(before) == 1
    reconciled = client.post(
        f"/api/projects/{project_id}/generation/requests/{request['request_id']}/reconcile",
        headers=headers, json={"idempotency_key": uuid.uuid4().hex},
    )
    assert reconciled.status_code == 202, reconciled.text
    _run_jobs(app)
    after = client.get(f"/api/projects/{project_id}/assets").json()["assets"]
    current = _get_request(client, project_id, request["request_id"])
    assert len(after) == 1 and after[0]["asset_id"] == before[0]["asset_id"]
    assert current["status"] == "ready_for_review"
    assert current["candidate_asset_id"] == before[0]["asset_id"]
    assert provider.submit_calls == 1

def test_discard_rolls_back_asset_when_receipt_fails(env, monkeypatch) -> None:
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    _authorize(client, project_id, headers, request)
    _run_jobs(app)
    request_id = request["request_id"]
    ready = _get_request(client, project_id, request_id)
    assert ready["status"] == "ready_for_review"
    url = f"/api/projects/{project_id}/generation/requests/{request_id}/discard"
    body = {"idempotency_key": uuid.uuid4().hex}

    def fail_receipt(*args):
        raise RuntimeError("receipt write failed")

    with monkeypatch.context() as patch:
        patch.setattr(app.state.generation_service, "_record_action", fail_receipt)
        assert client.post(url, headers=headers, json=body).status_code == 500

    def review_status():
        assets = client.get(f"/api/projects/{project_id}/assets").json()["assets"]
        return next(a["provenance"]["review_status"] for a in assets
                    if a["asset_id"] == ready["candidate_asset_id"])

    assert _get_request(client, project_id, request_id)["status"] == "ready_for_review"
    assert review_status() == "candidate"
    assert client.post(url, headers=headers, json=body).json()["request"]["status"] == "discarded"
    assert review_status() == "discarded"
    assert provider.submit_calls == 1


def test_cancel_reconcile_rollback_and_retry(env, monkeypatch) -> None:
    app, client, headers, project_id, provider = env
    provider.query_error = ServiceError(504, "generation_query_unknown", "timeout", retryable=True)
    _enable(client, project_id, headers)
    request = _new_request(client, project_id, headers)
    _authorize(client, project_id, headers, request)
    _run_jobs(app)
    base = f"/api/projects/{project_id}/generation/requests/{request['request_id']}"
    response = client.post(f"{base}/reconcile", headers=headers, json={"idempotency_key": uuid.uuid4().hex})
    assert response.status_code == 202
    job_id = response.json()["job"]["job_id"]
    body = {"idempotency_key": uuid.uuid4().hex}

    def fail_receipt(*args):
        raise RuntimeError("receipt write failed")

    with monkeypatch.context() as patch:
        patch.setattr(app.state.generation_service, "_record_action", fail_receipt)
        assert client.post(f"{base}/cancel", headers=headers, json=body).status_code == 500
    assert client.get(f"/api/projects/{project_id}/jobs/{job_id}").json()["status"] == "queued"
    cancelled = client.post(f"{base}/cancel", headers=headers, json=body)
    assert cancelled.json()["request"]["status"] == "reconcile_required"
    assert client.get(f"/api/projects/{project_id}/jobs/{job_id}").json()["status"] == "cancelled"
    provider.query_error = None
    assert client.post(f"{base}/reconcile", headers=headers,
                       json={"idempotency_key": uuid.uuid4().hex}).status_code == 202
    _run_jobs(app)
    assert _get_request(client, project_id, request["request_id"])["status"] == "ready_for_review"
    assert provider.submit_calls == 1


def test_image_purpose_cannot_fall_back_to_text(env) -> None:
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers, ["image_to_video"])
    timeline = client.get(f"/api/projects/{project_id}/timeline").json()["timeline"]
    response = client.post(f"/api/projects/{project_id}/generation/requests", headers=headers, json={
        "purpose": "image_to_video", "mode": "text_to_video", "prompt": "without reference",
        "duration_us": 2_000_000, "size": "1280*720", "reference_asset_ids": [],
        "target_track_id": "video-v1", "target_timeline_start": None,
        "expected_revision": _project(client, project_id)["project_revision"],
        "expected_timeline_revision": timeline["revision"], "idempotency_key": uuid.uuid4().hex,
    })
    assert response.status_code == 422 and response.json()["code"] == "generation_reference_required"
    assert provider.submit_calls == 0


@pytest.mark.parametrize("reply, expected", [
    ({"suggestions": [{"duration_us": 5}]}, 5_000_000),
    ([{"duration_seconds": "5"}], 5_000_000),
    ({"duration_us": "5000000"}, 5_000_000),
    ({"duration_us": 5.5}, None),
    ({"duration_us": True}, None),
    ({"duration_us": 16}, None),
    ({"duration_us": 5, "duration_seconds": 7}, None),
    ({"duration_us": 5, "purpose": "transition"}, None),
    ({"duration_us": 5, "reference_asset_ids": ["unknown"]}, None),
    ({"duration_us": 5, "authorize": True}, None),
])
def test_suggestion_provider_variants_never_submit(env, monkeypatch, reply, expected):
    app, client, headers, project_id, provider = env
    _enable(client, project_id, headers)
    items = reply if isinstance(reply, list) else reply.get("suggestions", [reply])
    for item in items:
        item.setdefault("purpose", "broll")
        item.update(prompt="校园图书馆", rationale="补足空镜")
    def respond(*args):
        return "```json\n" + json.dumps(reply) + "\n```"
    monkeypatch.setattr(app.state.generation_service.agents, "_call_provider", respond)
    base = f"/api/projects/{project_id}"
    created = client.post(base + "/generation/suggestion-jobs", headers=headers, json={
        "instruction": "五秒图书馆空镜", "expected_revision": _project(client, project_id)["project_revision"],
        "idempotency_key": uuid.uuid4().hex,
    })
    assert created.status_code == 202
    _run_jobs(app)
    job = client.get(base + "/jobs/" + created.json()["job"]["job_id"]).json()
    if expected is None:
        assert job["status"] == "failed" and job["error_code"] == "invalid_generation_suggestion"
        assert "校园图书馆" not in job["error_message"]
    else:
        assert job["status"] == "succeeded"
        assert job["result"]["suggestions"][0]["duration_us"] == expected
    assert not client.get(base + "/generation").json()["requests"]
    assert provider.submit_calls == 0


@pytest.mark.parametrize("at_submit", [False, True])
def test_switch_and_submit_are_serialized(env, monkeypatch, at_submit):
    from server.worker import JobContext

    app, client, headers, pid, provider = env
    _enable(client, pid, headers)
    request = _new_request(client, pid, headers)
    _authorize(client, pid, headers, request)
    attempts = []

    def disable():
        response = client.post(f"/api/projects/{pid}/generation/policy", headers=headers, json={
            "enabled": False, "allowed_purposes": [], "idempotency_key": uuid.uuid4().hex,
            "expected_revision": _project(client, pid)["project_revision"],
        })
        attempts.append((response.status_code, response.json().get("code"), provider.submit_calls))

    if at_submit:
        submit = provider.submit

        def concurrent_submit(*args):
            disable()
            return submit(*args)

        monkeypatch.setattr(provider, "submit", concurrent_submit)
    else:
        original = JobContext.check

        def concurrent_check(self, *, progress=None):
            original(self, progress=progress)
            if progress == 0.1 and not attempts:
                disable()

        monkeypatch.setattr(JobContext, "check", concurrent_check)
    _run_jobs(app)
    current = _get_request(client, pid, request["request_id"])
    if at_submit:
        assert attempts == [(409, "generation_submit_in_progress", 0)]
        assert current["status"] == "ready_for_review"
        disable()
        assert attempts[-1] == (200, None, 1)
    else:
        assert attempts == [(200, None, 0)]
        assert provider.submit_calls == 0 and current["error_code"] == "generation_disabled"


def test_failed_reconcile_cannot_restore_discarded_candidate(env):
    app, client, headers, pid, provider = env
    _enable(client, pid, headers)
    request = _new_request(client, pid, headers)
    _authorize(client, pid, headers, request)
    provider.query_error = ServiceError(504, "generation_query_unknown", "timeout", retryable=True)
    _run_jobs(app)
    base = f"/api/projects/{pid}"
    url = f"{base}/generation/requests/{request['request_id']}"

    def post(path, **fields):
        return client.post(path, headers=headers, json={"idempotency_key": uuid.uuid4().hex, **fields})

    job = post(url + "/reconcile").json()["job"]
    _run_jobs(app)
    assert post(url + "/discard").status_code == 200
    provider.query_error = None
    retry = post(f"{base}/jobs/{job['job_id']}/retry", expected_revision=_project(client, pid)["project_revision"])
    assert retry.status_code == 409 and retry.json()["code"] == "generation_reconcile_via_request"
    _run_jobs(app)
    assert _get_request(client, pid, request["request_id"])["status"] == "discarded"
    assert provider.submit_calls == 1 and provider.query_calls == 2


@pytest.mark.parametrize("retry", [False, True])
def test_adoption_conflict_keeps_candidate_reviewable(env, monkeypatch, retry):
    app, client, headers, pid, provider = env
    _enable(client, pid, headers)
    request = _new_request(client, pid, headers)
    _authorize(client, pid, headers, request)
    _run_jobs(app)
    base = f"/api/projects/{pid}"
    url = f"{base}/generation/requests/{request['request_id']}"
    timelines = app.state.generation_service.timelines
    execute = timelines.execute

    def adopt():
        timeline = client.get(base + "/timeline").json()["timeline"]
        return client.post(url + "/adopt", headers=headers, json={
            "timeline_id": timeline["id"], "expected_revision": timeline["revision"],
            "expected_project_revision": _project(client, pid)["project_revision"],
            "idempotency_key": uuid.uuid4().hex,
        })

    def concurrent_edit(*args, **kwargs):
        _enable(client, pid, headers, ["broll", "transition"])
        return execute(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(timelines, "execute", concurrent_edit)
        conflict = adopt()
    assert conflict.status_code == 409 and conflict.json()["code"] == "revision_conflict"
    assert _get_request(client, pid, request["request_id"])["status"] == "ready_for_review"
    asset = client.get(base + "/assets").json()["assets"][0]
    assert asset["provenance"]["review_status"] == "candidate"
    assert not any(t["clips"] for t in client.get(base + "/timeline").json()["timeline"]["tracks"])
    if retry:
        assert adopt().json()["request"]["status"] == "adopted"
    else:
        discarded = client.post(url + "/discard", headers=headers, json={"idempotency_key": uuid.uuid4().hex})
        assert discarded.json()["request"]["status"] == "discarded"
    assert provider.submit_calls == 1


def test_cancel_and_crash_before_provider_id_requires_manual_review(env):
    app, client, headers, pid, provider = env
    _enable(client, pid, headers)
    request = _new_request(client, pid, headers)
    _authorize(client, pid, headers, request)
    service = app.state.generation_service
    claimed = service.jobs.claim(worker_id="crash-after-submit")
    assert claimed is not None
    service._reserve_submit(claimed)
    provider.submit(request, [])  # worker dies before saving the returned task ID
    url = f"/api/projects/{pid}/generation/requests/{request['request_id']}"
    cancel = client.post(url + "/cancel", headers=headers, json={"idempotency_key": uuid.uuid4().hex})
    assert cancel.status_code == 200
    service.jobs.recover(now=2**32)
    service.recover_interrupted()
    current = _get_request(client, pid, request["request_id"])
    assert current["status"] == "reconcile_required"
    assert current["provider_task_id"] is None and "人工核对" in current["error_message"]
    _run_jobs(app)
    assert provider.submit_calls == 1 and provider.query_calls == 0
