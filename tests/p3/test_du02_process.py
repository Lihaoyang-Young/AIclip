"""DU-02 真实 Uvicorn 进程重启恢复，不以应用对象重建代替。"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

PASSWORD = "CorrectHorse123"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _start(root: Path, data_dir: Path, port: int) -> subprocess.Popen[str]:
    env = os.environ.copy()
    env.update({
        "AICLIP_DATA_DIR": str(data_dir),
        "AICLIP_SECURE_COOKIES": "0",
        "PYTHONIOENCODING": "utf-8",
    })
    process = subprocess.Popen(
        [
            sys.executable, "-m", "uvicorn", "server.app:app",
            "--host", "127.0.0.1", "--port", str(port),
        ],
        cwd=root,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if process.poll() is not None:
            output = process.stdout.read() if process.stdout else ""
            pytest.fail(f"Uvicorn 提前退出（{process.returncode}）：{output}")
        try:
            with httpx.Client(timeout=0.5) as client:
                if client.get(f"http://127.0.0.1:{port}/api/health").status_code == 200:
                    return process
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    output = process.stdout.read() if process.poll() is not None and process.stdout else ""
    process.kill()
    pytest.fail(f"Uvicorn 启动超时：{output}")
    raise AssertionError("unreachable")


def _stop(process: subprocess.Popen[str]) -> None:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def _mutation_headers(client: httpx.Client, origin: dict[str, str]) -> dict[str, str]:
    token = client.cookies.get("aiclip_csrf")
    assert token
    return {**origin, "X-CSRF-Token": token}


def test_real_uvicorn_process_restart_preserves_project(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    data_dir = tmp_path / "persistent"
    port = _free_port()
    origin = {"Origin": f"http://127.0.0.1:{port}", "Sec-Fetch-Site": "same-origin"}
    process = _start(root, data_dir, port)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as client:
            registered = client.post(
                "/api/auth/register",
                json={"username": "RestartOwner", "password": PASSWORD},
                headers=origin,
            )
            assert registered.status_code == 201, registered.text
            created = client.post(
                "/api/projects",
                json={"name": "重启前项目", "start_mode": "idea", "idempotency_key": "restart-1"},
                headers=_mutation_headers(client, origin),
            )
            assert created.status_code == 201, created.text
            project = created.json()
            patched = client.patch(
                f"/api/projects/{project['project_id']}",
                json={"active_stage": "editing", "expected_revision": 1},
                headers=_mutation_headers(client, origin),
            )
            assert patched.status_code == 200, patched.text
            saved = patched.json()
            assert saved["project_revision"] == 2
    finally:
        _stop(process)

    process = _start(root, data_dir, port)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as client:
            logged_in = client.post(
                "/api/auth/login",
                json={"username": "RestartOwner", "password": PASSWORD},
                headers=origin,
            )
            assert logged_in.status_code == 200, logged_in.text
            restored = client.get(f"/api/projects/{project['project_id']}", headers=origin)
            assert restored.status_code == 200, restored.text
            assert restored.json() == saved
    finally:
        _stop(process)
