"""DU-03 persistent Job and independent Worker tests; no provider calls."""

from __future__ import annotations

import hashlib
import io
import os
import sqlite3
import subprocess
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from core.filesystem import io_path

import pytest

from server.artifacts import ArtifactService
from server.config import Settings
from server.database import Database
from server.jobs import ClaimedJob, JobService, LeaseLost
from server.services import AuthService, ProjectService, ServiceError
from server.worker import JobContext, JobOutcome, Worker

PASSWORD = "Correct-horse-12345"


def _services(tmp_path: Path) -> tuple[Database, ProjectService, JobService, str, dict]:
    settings = Settings.from_env(data_dir=tmp_path / "jobs", secure_cookies=False)
    database = Database(settings)
    database.initialize()
    projects = ProjectService(database)
    owner = AuthService(database).register("JobOwner", PASSWORD).response.user.user_id
    project = projects.create(owner, "Jobs", "assets", "job-project")[0]
    return database, projects, JobService(database, projects), owner, project.model_dump()


def test_job_idempotency_permissions_cancel_and_retry(tmp_path: Path) -> None:
    database, projects, jobs, owner, project = _services(tmp_path)
    other = AuthService(database).register("OtherJobOwner", PASSWORD).response.user.user_id
    other_project = projects.create(other, "OtherJobs", "assets", "other-project")[0]
    first, created = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="assessment",
        input_data={"goal": "中文目标"}, expected_revision=1, idempotency_key="job-1",
    )
    assert created and first.status == "queued" and first.attempt == 1
    replay, created_again = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="assessment",
        input_data={"goal": "中文目标"}, expected_revision=1, idempotency_key="job-1",
    )
    assert not created_again and replay.job_id == first.job_id
    with pytest.raises(ServiceError, match="幂等键"):
        jobs.create(
            owner_id=owner, project_id=project["project_id"], job_type="assessment",
            input_data={"goal": "不同"}, expected_revision=1, idempotency_key="job-1",
        )
    active, active_created = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="assessment",
        input_data={"goal": "中文目标"}, expected_revision=1, idempotency_key="another-key",
    )
    assert not active_created and active.job_id == first.job_id
    assert len(jobs.list(owner, project["project_id"]).jobs) == 1
    with pytest.raises(ServiceError) as denied:
        jobs.get(other, project["project_id"], first.job_id)
    assert denied.value.status_code == 404
    with pytest.raises(ServiceError):
        jobs.get(other, other_project.project_id, first.job_id)

    cancelled = jobs.cancel(owner, project["project_id"], first.job_id)
    assert cancelled.status == "cancelled" and cancelled.finished_at is not None
    assert jobs.cancel(owner, project["project_id"], first.job_id).status == "cancelled"
    with pytest.raises(ServiceError, match="只有失败或中断"):
        jobs.retry(
            owner_id=owner, project_id=project["project_id"], job_id=first.job_id,
            expected_revision=1, idempotency_key="retry-cancelled",
        )

    running_job, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="render",
        input_data={"plan": 1}, expected_revision=1, idempotency_key="job-running",
    )
    claimed = jobs.claim(worker_id="worker-a", lease_seconds=30)
    assert claimed and claimed.job_id == running_job.job_id
    requested = jobs.cancel(owner, project["project_id"], running_job.job_id)
    assert requested.status == "running" and requested.cancel_requested is True
    assert jobs.cancel(owner, project["project_id"], running_job.job_id).cancel_requested
    assert jobs.heartbeat(claimed) is False
    completed_late = jobs.complete(claimed, {"must_not_publish": True})
    assert completed_late.status == "cancelled" and completed_late.result is None
    assert completed_late.error_code == "cancelled"
    assert completed_late.error_message == "任务已取消"

    cancel_failure, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="render",
        input_data={"plan": "cancel-from-ffmpeg"}, expected_revision=1,
        idempotency_key="cancel-from-ffmpeg",
    )
    cancel_claim = jobs.claim(worker_id="worker-a")
    assert cancel_claim and cancel_claim.job_id == cancel_failure.job_id
    jobs.cancel(owner, project["project_id"], cancel_failure.job_id)
    cancelled = jobs.fail(
        cancel_claim, code="internal_error", message="任务执行失败，可安全重试",
    )
    assert cancelled.status == "cancelled"
    assert cancelled.error_code == "cancelled" and cancelled.error_message == "任务已取消"

    failed_job, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="selection",
        input_data={"plan": 2}, expected_revision=1, idempotency_key="job-failed",
    )
    failed_claim = jobs.claim(worker_id="worker-a")
    assert failed_claim and failed_claim.job_id == failed_job.job_id
    failed = jobs.fail(failed_claim, code="provider_failed", message="可重试失败")
    assert failed.status == "failed" and failed.error_code == "provider_failed"
    retried, retry_created = jobs.retry(
        owner_id=owner, project_id=project["project_id"], job_id=failed_job.job_id,
        expected_revision=1, idempotency_key="retry-1",
    )
    assert retry_created and retried.job_id != failed_job.job_id
    assert retried.attempt == 2 and retried.retry_of_job_id == failed_job.job_id
    assert jobs.get(owner, project["project_id"], failed_job.job_id).status == "failed"
    retry_replay, new_again = jobs.retry(
        owner_id=owner, project_id=project["project_id"], job_id=failed_job.job_id,
        expected_revision=1, idempotency_key="retry-1",
    )
    assert not new_again and retry_replay.job_id == retried.job_id


def test_lease_fencing_recovery_and_delete_late_completion(tmp_path: Path) -> None:
    database, projects, jobs, owner, project = _services(tmp_path)
    created, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="render",
        input_data={"plan": 1}, expected_revision=1, idempotency_key="lease-job",
    )
    claimed = jobs.claim(worker_id="worker-a", lease_seconds=30, now=1_000)
    assert claimed and claimed.lease_generation == 1
    assert jobs.claim(worker_id="worker-b", now=1_001) is None
    with pytest.raises(LeaseLost):
        jobs.heartbeat(replace(claimed, lease_owner="worker-b"), now=1_001)
    assert jobs.recover(now=1_029)["interrupted"] == 0
    assert jobs.recover(now=1_030)["interrupted"] == 1
    interrupted = jobs.get(owner, project["project_id"], created.job_id)
    assert interrupted.status == "interrupted" and interrupted.error_code == "worker_interrupted"
    with pytest.raises(LeaseLost):
        jobs.complete(claimed, {"late": True})
    retried, _ = jobs.retry(
        owner_id=owner, project_id=project["project_id"], job_id=created.job_id,
        expected_revision=1, idempotency_key="lease-retry",
    )
    new_claim = jobs.claim(worker_id="worker-b", lease_seconds=30, now=2_000)
    assert new_claim and new_claim.job_id == retried.job_id
    assert jobs.complete(new_claim, {"ok": True}).status == "succeeded"

    late_job, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="render",
        input_data={"plan": 2}, expected_revision=1, idempotency_key="delete-late",
    )
    late_claim = jobs.claim(worker_id="worker-c", now=3_000)
    assert late_claim and late_claim.job_id == late_job.job_id
    status, deleting = projects.delete(owner, project["project_id"], expected_revision=1)
    assert status == 202 and deleting and deleting.status == "deleting"
    assert jobs.should_cancel(late_claim) is True
    assert jobs.complete(late_claim, {"late": True}).status == "cancelled"
    final_status, _ = projects.delete(owner, project["project_id"], expected_revision=2)
    assert final_status == 204
    with pytest.raises(LeaseLost):
        jobs.complete(late_claim, {"after_delete": True})
    with sqlite3.connect(database.path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM job_events").fetchone()[0] == 0


def test_worker_outcomes_waiting_approval_and_cooperative_cancel(tmp_path: Path) -> None:
    database, projects, jobs, owner, project = _services(tmp_path)
    settings = Settings.from_env(data_dir=tmp_path / "jobs", secure_cookies=False)
    calls = 0

    def handler(claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        nonlocal calls
        calls += 1
        context.check(progress=0.5)
        if claimed.input.get("wait") and claimed.attempt == 1 and calls == 1:
            return JobOutcome("waiting_approval", {"plan_revision": 1}, 0.8)
        return JobOutcome("succeeded", {"ok": True, "中文": "完成"})

    worker = Worker(settings, database, projects, {"fixture": handler})
    first, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="fixture",
        input_data={"wait": True}, expected_revision=1, idempotency_key="worker-wait",
    )
    assert worker.run_once() is True
    waiting = jobs.get(owner, project["project_id"], first.job_id)
    assert waiting.status == "waiting_approval" and waiting.result["plan_revision"] == 1
    jobs.requeue_after_approval(owner, project["project_id"], first.job_id)
    assert worker.run_once() is True
    assert jobs.get(owner, project["project_id"], first.job_id).status == "succeeded"

    cancel_job, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="fixture",
        input_data={"wait": False}, expected_revision=1, idempotency_key="worker-cancel",
    )
    original = worker.handlers["fixture"]

    def cancel_handler(claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        jobs.cancel(owner, project["project_id"], claimed.job_id)
        context.check()
        raise AssertionError("must not continue after cancellation")

    worker.handlers["fixture"] = cancel_handler
    assert worker.run_once() is True
    assert jobs.get(owner, project["project_id"], cancel_job.job_id).status == "cancelled"
    worker.handlers["fixture"] = original

    unsupported, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="unknown",
        input_data={}, expected_revision=1, idempotency_key="unsupported",
    )
    assert worker.run_once() is True
    failed = jobs.get(owner, project["project_id"], unsupported.job_id)
    assert failed.status == "failed" and failed.error_code == "unsupported_job_type"


def _wait_for_file(path: Path, timeout: float = 10) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if path.exists():
            return
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {path}")


def _wait_for_job(jobs: JobService, owner: str, project: str, job_id: str, status: str) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        current = jobs.get(owner, project, job_id)
        if current.status == status:
            return
        if current.status in {"failed", "cancelled", "interrupted"} and current.status != status:
            raise AssertionError(f"unexpected {current.status}: {current.error_message}")
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not reach {status}")


def test_recovery_preserves_ready_artifact_and_removes_pending_or_orphan_files(
    tmp_path: Path,
) -> None:
    database, projects, jobs, owner, project = _services(tmp_path)
    settings = Settings.from_env(data_dir=tmp_path / "jobs", secure_cookies=False)
    artifacts = ArtifactService(database, settings, projects, jobs)
    now = "2026-12-14T08:00:00Z"

    ready_job, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="render",
        input_data={"kind": "ready"}, expected_revision=1, idempotency_key="ready-job",
    )
    ready_claim = jobs.claim(worker_id="ready-worker", now=1, lease_seconds=30)
    assert ready_claim and ready_claim.job_id == ready_job.job_id
    jobs.complete(ready_claim, {"artifact": "ready"})

    pending_job, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="render",
        input_data={"kind": "pending"}, expected_revision=1, idempotency_key="pending-job",
    )
    pending_claim = jobs.claim(worker_id="crashing-worker", now=10, lease_seconds=1)
    assert pending_claim and pending_claim.job_id == pending_job.job_id

    def add_file(artifact_id: str, job_id: str, payload: bytes, status: str) -> Path:
        digest = hashlib.sha256(payload).hexdigest()
        key = f"{project['project_id']}/{artifact_id}.mp4"
        path, created = artifacts.store.publish(
            key, io.BytesIO(payload), expected_sha256=digest, expected_size=len(payload),
        )
        assert created
        with database.write() as connection:
            connection.execute(
                "INSERT INTO artifacts(artifact_id, project_id, owner_id, job_id, kind, "
                "revision, storage_key, content_hash, size_bytes, status, created_at, "
                "updated_at, mime_type, metadata_json) VALUES (?, ?, ?, ?, 'render', 1, ?, ?, "
                "?, ?, ?, ?, 'video/mp4', '{}')",
                (
                    artifact_id, project["project_id"], owner, job_id, key, digest,
                    len(payload), status, now, now,
                ),
            )
        return io_path(path)

    ready_path = add_file("a" * 32, ready_job.job_id, b"verified-ready", "ready")
    pending_path = add_file("b" * 32, pending_job.job_id, b"incomplete-pending", "pending")
    orphan_path = io_path(artifacts.store.resolve(f"{project['project_id']}/orphan.mp4"))
    orphan_path.parent.mkdir(parents=True, exist_ok=True)
    orphan_path.write_bytes(b"unregistered-orphan")

    worker = Worker(settings, database, projects)
    recovered = worker.recover()
    assert recovered["interrupted"] == 1 and recovered["artifacts_failed"] == 1
    assert recovered["orphan_files_removed"] == 2
    assert ready_path.read_bytes() == b"verified-ready"
    assert not pending_path.exists() and not orphan_path.exists()
    listed = artifacts.list(owner, project["project_id"]).artifacts
    assert [artifact.artifact_id for artifact in listed] == ["a" * 32]
    downloaded, _ = artifacts.download_path(owner, project["project_id"], "a" * 32)
    downloaded = io_path(downloaded)
    assert downloaded.read_bytes() == b"verified-ready"
    with pytest.raises(ServiceError) as unavailable:
        artifacts.download_path(owner, project["project_id"], "b" * 32)
    assert unavailable.value.status_code == 409
    assert unavailable.value.code == "artifact_not_ready"


def test_worker_enforces_analysis_render_and_total_concurrency_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AICLIP_WORKER_CONCURRENCY", "4")
    monkeypatch.setenv("AICLIP_ANALYSIS_CONCURRENCY", "2")
    monkeypatch.setenv("AICLIP_RENDER_CONCURRENCY", "1")
    monkeypatch.setenv("AICLIP_WORKER_POLL_SECONDS", "0.02")
    database, projects, jobs, owner, project = _services(tmp_path)
    settings = Settings.from_env(data_dir=tmp_path / "jobs", secure_cookies=False)
    lock = threading.Lock()
    active = {"assessment": 0, "render": 0, "total": 0}
    maximum = {"assessment": 0, "render": 0, "total": 0}

    def handler(claimed: ClaimedJob, context: JobContext) -> JobOutcome:
        with lock:
            active[claimed.type] += 1
            active["total"] += 1
            for key in (claimed.type, "total"):
                maximum[key] = max(maximum[key], active[key])
        try:
            time.sleep(0.2)
            context.check()
            return JobOutcome("succeeded", {"index": claimed.input["index"]})
        finally:
            with lock:
                active[claimed.type] -= 1
                active["total"] -= 1

    worker = Worker(
        settings, database, projects, {"assessment": handler, "render": handler},
    )
    created = []
    for index in range(8):
        job_type = "assessment" if index % 2 == 0 else "render"
        job, was_created = jobs.create(
            owner_id=owner, project_id=project["project_id"], job_type=job_type,
            input_data={"index": index}, expected_revision=1,
            idempotency_key=f"concurrency-{index}",
        )
        assert was_created
        created.append(job)
    errors = []

    def run() -> None:
        try:
            worker.run_forever()
        except Exception as exc:  # Surface background failure in the assertion.
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            current = [jobs.get(owner, project["project_id"], job.job_id) for job in created]
            if all(job.status == "succeeded" for job in current):
                break
            if any(job.status in {"failed", "cancelled", "interrupted"} for job in current):
                raise AssertionError([(job.type, job.status, job.error_message) for job in current])
            time.sleep(0.03)
        else:
            raise AssertionError("concurrency jobs did not finish")
    finally:
        worker.stop()
        thread.join(timeout=10)
    assert not thread.is_alive() and errors == []
    assert maximum["assessment"] == 2 and maximum["render"] == 1
    assert 1 <= maximum["total"] <= 4
    assert all(
        jobs.get(owner, project["project_id"], job.job_id).status == "succeeded"
        for job in created
    )


def test_real_worker_process_interrupted_then_retry_succeeds(tmp_path: Path) -> None:
    database, projects, jobs, owner, project = _services(tmp_path)
    root = Path(__file__).resolve().parents[2]
    started = tmp_path / "worker.started"
    marker = tmp_path / "worker.done"
    created, _ = jobs.create(
        owner_id=owner, project_id=project["project_id"], job_type="fixture_process",
        input_data={"started": str(started), "marker": str(marker)},
        expected_revision=1, idempotency_key="process-job",
    )
    environment = os.environ.copy()
    environment.update({
        "AICLIP_DATA_DIR": str(database.settings.data_dir),
        "AICLIP_SECURE_COOKIES": "0",
        "AICLIP_WORKER_POLL_SECONDS": "0.05",
        "AICLIP_JOB_LEASE_SECONDS": "2",
        "AICLIP_JOB_HEARTBEAT_SECONDS": "0.2",
        "PYTHONIOENCODING": "utf-8",
    })
    command = [sys.executable, "tests/p3/worker_fixture.py"]
    process = subprocess.Popen(command, cwd=root, env=environment)
    try:
        _wait_for_file(started)
        assert jobs.get(owner, project["project_id"], created.job_id).status == "running"
    finally:
        process.kill()
        process.wait(timeout=10)
    recovered = jobs.recover(now=int(time.time()) + 5)
    assert recovered["interrupted"] == 1
    assert not marker.exists()
    retried, _ = jobs.retry(
        owner_id=owner, project_id=project["project_id"], job_id=created.job_id,
        expected_revision=1, idempotency_key="process-retry",
    )
    subprocess.run(
        [*command, "--once"], cwd=root, env=environment, check=True, timeout=20,
    )
    _wait_for_job(jobs, owner, project["project_id"], retried.job_id, "succeeded")
    assert marker.read_text(encoding="utf-8") == retried.job_id
    assert jobs.get(owner, project["project_id"], created.job_id).status == "interrupted"
