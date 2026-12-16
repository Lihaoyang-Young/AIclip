"""Shared offline harness for DU-04 contract/migration probes.

No product/test files are modified; temporary data lives in the OS temp dir and
is removed by each probe. Provider/analysis/ASR calls go to the loopback stub
from tests/p3/test_du03_workflow.py (no paid product provider is contacted).
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def find_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "server" / "timeline.py").is_file() and (parent / "tests" / "p3" / "test_du03_workflow.py").is_file():
            return parent
    raise RuntimeError("repo root not found")


ROOT = find_root()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.p3.test_du03_workflow import (  # noqa: E402
    ORIGIN,
    PASSWORD,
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
)
from server.app import CSRF_COOKIE, create_app  # noqa: E402
from server.worker import Worker  # noqa: E402


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def make_workdir(name: str) -> Path:
    path = Path(tempfile.mkdtemp(prefix=f"aiclip-du04-contract-{name}-"))
    return path


def cleanup(path: Path) -> None:
    shutil.rmtree(path, ignore_errors=True)


def worker(app: Any, *, timeline_handlers: bool = True) -> Worker:
    handlers = dict(app.state.analysis_service.handlers())
    if timeline_handlers:
        handlers.update(app.state.timeline_service.handlers())
    return Worker(
        app.state.settings,
        app.state.database,
        app.state.project_service,
        handlers,
    )


def make_app(tmp: Path, provider: Provider | None = None, *, data_name: str = "data") -> Any:
    if provider is not None:
        os.environ["DASHSCOPE_API_KEY"] = "offline-test-key"
        os.environ["AICLIP_API_URL"] = provider.analysis_url
        os.environ["AICLIP_ASR_API_URL"] = provider.asr_url
        os.environ["AICLIP_PROVIDER_ALLOW_LOOPBACK"] = "1"
    os.environ["AICLIP_JOB_HEARTBEAT_SECONDS"] = "0.1"
    os.environ["AICLIP_JOB_LEASE_SECONDS"] = "10"
    os.environ["AICLIP_WORKER_POLL_SECONDS"] = "0.05"
    return create_app(
        web_dist=tmp / "no-dist",
        data_dir=tmp / data_name,
        secure_cookies=False,
    )


def timeline_get(client: Any, project_id: str) -> tuple[int, dict[str, Any]]:
    response = client.get(f"/api/projects/{project_id}/timeline")
    return response.status_code, response.json()


def timeline_command(
    client: Any,
    project_id: str,
    timeline: dict[str, Any],
    commands: list[dict[str, Any]],
    *,
    key: str,
) -> tuple[int, dict[str, Any]]:
    response = client.post(
        f"/api/projects/{project_id}/commands",
        json={
            "timeline_id": timeline["timeline"]["id"] if "timeline" in timeline else timeline["id"],
            "expected_revision": timeline["timeline"]["revision"] if "timeline" in timeline else timeline["revision"],
            "idempotency_key": key,
            "commands": commands,
        },
        headers=_csrf(client),
    )
    return response.status_code, response.json()


def clip_list(timeline: dict[str, Any], role: str) -> list[dict[str, Any]]:
    track = next(track for track in timeline["tracks"] if track["role"] == role)
    return sorted(track["clips"], key=lambda clip: (clip["timeline_start"], clip["id"]))


def job_by_id(client: Any, project_id: str, job_id: str) -> dict[str, Any]:
    workspace = _workspace(client, project_id)
    return next(job for job in workspace["jobs"] if job["job_id"] == job_id)


def git_state() -> dict[str, str]:
    import subprocess

    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.strip()
    status = subprocess.run(
        ["git", "status", "--short"], cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.splitlines()
    target_dirty = subprocess.run(
        ["git", "diff", "--name-only", "--",
         "server/timeline.py", "server/timeline_models.py", "server/plans.py",
         "server/analysis.py", "server/artifacts.py", "server/jobs.py",
         "server/assets.py", "server/worker.py"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout.splitlines()
    return {
        "head": head,
        "dirty_files": ",".join(status),
        "target_files_dirty": ",".join(target_dirty) or "(none)",
    }


def emit(title: str, payload: dict[str, Any]) -> None:
    import json

    print(json.dumps({"time_utc": now(), "probe": title, **payload}, ensure_ascii=True, indent=2, sort_keys=True))
