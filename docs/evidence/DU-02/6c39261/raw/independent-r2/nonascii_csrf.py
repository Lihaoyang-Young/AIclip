"""Reviewer observation: non-ASCII CSRF cookie/header yields HTTP 500, not 403.

The ASGI TestClient/httpx cannot emit non-ASCII headers, so this script starts a
real Uvicorn process and sends latin-1 header bytes over http.client.
"""
from __future__ import annotations

import http.client
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du02")


def main() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])
    data_dir = Path(tempfile.mkdtemp(prefix="reviewer-nonascii-"))
    env = os.environ.copy()
    env.update({"AICLIP_DATA_DIR": str(data_dir), "AICLIP_SECURE_COOKIES": "0", "PYTHONIOENCODING": "utf-8"})
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "server.app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            try:
                if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=0.5).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.putrequest("POST", "/api/auth/logout")
        conn.putheader("Host", f"127.0.0.1:{port}")
        conn.putheader("Origin", f"http://127.0.0.1:{port}")
        conn.putheader("X-CSRF-Token", "\xe9")
        conn.putheader("Cookie", "aiclip_csrf=\xe9")
        conn.putheader("Content-Length", "0")
        conn.endheaders()
        response = conn.getresponse()
        body = response.read()
        print("status:", response.status)
        print("content-type:", response.getheader("content-type"))
        print("body:", body.decode("utf-8", "replace"))
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    sys.exit(main())
