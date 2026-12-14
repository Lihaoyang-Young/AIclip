"""Independent real-Uvicorn HTTP reproduction for R02-02 and R02-04."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du02")
PASSWORD = "Reviewer-Real-12345"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def start(port: int, data_dir: Path):
    env = os.environ.copy()
    env.update({
        "AICLIP_DATA_DIR": str(data_dir),
        "AICLIP_SECURE_COOKIES": "0",
        "PYTHONIOENCODING": "utf-8",
    })
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "server.app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
    )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(proc.stdout.read() if proc.stdout else "uvicorn exited")
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=0.5).status_code == 200:
                return proc
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    proc.kill()
    raise RuntimeError("uvicorn startup timeout")


def main() -> int:
    port = free_port()
    origin = {"Origin": f"http://127.0.0.1:{port}", "Sec-Fetch-Site": "same-origin"}
    data_dir = Path(tempfile.mkdtemp(prefix="reviewer-real-"))
    proc = start(port, data_dir)
    failures = 0
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as c:
            print("web dist exists:", (ROOT / "web" / "dist" / "index.html").is_file())
            for path in ("/api", "/api/", "/api/reviewer-unknown"):
                for method in ("GET", "POST"):
                    r = c.request(method, path)
                    ok = (r.status_code == 404 and r.headers.get("content-type", "").startswith("application/json")
                          and r.json().get("code") == "api_not_found" and "text/html" not in r.headers.get("content-type", ""))
                    print(("PASS" if ok else "FAIL"), f"R02-02 real {method} {path}", r.status_code, r.headers.get("content-type"))
                    failures += 0 if ok else 1

            r = c.post("/api/auth/register", json={"username": "RealReview", "password": PASSWORD}, headers=origin)
            print(("PASS" if r.status_code == 201 else "FAIL"), "register real HTTP", r.status_code)
            failures += 0 if r.status_code == 201 else 1
            session = c.cookies.get("aiclip_session")
            csrf = c.cookies.get("aiclip_csrf")
            h = {**origin, "X-CSRF-Token": csrf}
            first = c.post("/api/auth/logout", headers=h)
            print(("PASS" if first.status_code == 204 else "FAIL"), "first logout", first.status_code,
                  "set-cookie-count", len(first.headers.get_list("set-cookie")))
            failures += 0 if first.status_code == 204 and len(first.headers.get_list("set-cookie")) == 2 else 1
            c.cookies.set("aiclip_session", session)
            c.cookies.set("aiclip_csrf", csrf)
            second = c.post("/api/auth/logout", headers=h)
            print(("PASS" if second.status_code == 204 else "FAIL"), "repeated logout", second.status_code,
                  "set-cookie-count", len(second.headers.get_list("set-cookie")))
            failures += 0 if second.status_code == 204 and len(second.headers.get_list("set-cookie")) == 2 else 1
            me = c.get("/api/auth/me")
            print(("PASS" if me.status_code == 401 else "FAIL"), "old session me", me.status_code)
            failures += 0 if me.status_code == 401 else 1
            print("db file exists:", (data_dir / "aiclip.sqlite3").is_file())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    print("failures:", failures)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
