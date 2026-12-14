"""Independent reviewer checks for R02-07 final commit.

Real Uvicorn HTTP, no TestClient for the negative paths.

Covers:
  A. normal CSRF still works (project create 201 with valid token)
  B. repeated logout remains safe (204 twice, two clearing Set-Cookie each)
  C. old session rejected on me/projects/create after logout (401)
  D. non-ASCII CSRF -> 403 csrf_failed on create and logout (no 500)
  E. rejected malformed token does not write a project and does not revoke session
  F. non-ASCII CSRF on PATCH/DELETE also 403, not 500
"""
from __future__ import annotations

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(r"C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du02")
PASSWORD = "Reviewer-Final-12345"
failures = 0


def check(ok: bool, label: str, detail: object = "") -> None:
    global failures
    print(("PASS" if ok else "FAIL"), label, detail)
    if not ok:
        failures += 1


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def start(port: int, data_dir: Path) -> subprocess.Popen[str]:
    env = os.environ.copy()
    env.update({
        "AICLIP_DATA_DIR": str(data_dir),
        "AICLIP_SECURE_COOKIES": "0",
        "PYTHONIOENCODING": "utf-8",
    })
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "server.app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError("uvicorn exited early")
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=0.5).status_code == 200:
                return proc
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    proc.kill()
    raise RuntimeError("uvicorn startup timeout")


def raw_post(port: int, path: str, *, csrf: str, cookie: str, body: bytes = b"") -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.putrequest("POST", path)
        conn.putheader("Host", f"127.0.0.1:{port}")
        conn.putheader("Origin", f"http://127.0.0.1:{port}")
        conn.putheader("Sec-Fetch-Site", "same-origin")
        conn.putheader("X-CSRF-Token", csrf)
        conn.putheader("Cookie", cookie)
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, json.loads(data) if data else {}
    finally:
        conn.close()


def raw_method(port: int, method: str, path: str, *, csrf: str, cookie: str, body: bytes = b"") -> tuple[int, dict]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.putrequest(method, path)
        conn.putheader("Host", f"127.0.0.1:{port}")
        conn.putheader("Origin", f"http://127.0.0.1:{port}")
        conn.putheader("Sec-Fetch-Site", "same-origin")
        conn.putheader("X-CSRF-Token", csrf)
        conn.putheader("Cookie", cookie)
        conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(len(body)))
        conn.endheaders(body)
        resp = conn.getresponse()
        data = resp.read()
        return resp.status, json.loads(data) if data else {}
    finally:
        conn.close()


def main() -> int:
    port = free_port()
    origin = {"Origin": f"http://127.0.0.1:{port}", "Sec-Fetch-Site": "same-origin"}
    data_dir = Path(tempfile.mkdtemp(prefix="reviewer-final-"))
    proc = start(port, data_dir)
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=10) as c:
            r = c.post("/api/auth/register", json={"username": "FinalReview", "password": PASSWORD}, headers=origin)
            check(r.status_code == 201, "A0 register", r.status_code)
            session = c.cookies.get("aiclip_session")
            csrf = c.cookies.get("aiclip_csrf")
            check(bool(session and csrf), "A0 cookies present")
            good = {**origin, "X-CSRF-Token": csrf}

            r = c.post("/api/projects", json={"name": "normal", "start_mode": "idea"}, headers=good)
            check(r.status_code == 201, "A1 normal CSRF create project", r.status_code)
            project_id = r.json().get("project_id") if r.status_code == 201 else None

            first = c.post("/api/auth/logout", headers=good)
            check(first.status_code == 204 and len(first.headers.get_list("set-cookie")) == 2,
                  "B1 first logout 204 + 2 clearing cookies", (first.status_code, len(first.headers.get_list("set-cookie"))))
            c.cookies.set("aiclip_session", session)
            c.cookies.set("aiclip_csrf", csrf)
            second = c.post("/api/auth/logout", headers=good)
            check(second.status_code == 204 and len(second.headers.get_list("set-cookie")) == 2,
                  "B2 repeated logout 204 + 2 clearing cookies", (second.status_code, len(second.headers.get_list("set-cookie"))))

            c.cookies.set("aiclip_session", session)
            c.cookies.set("aiclip_csrf", csrf)
            me = c.get("/api/auth/me")
            check(me.status_code == 401, "C1 old session me 401", me.status_code)
            projects = c.get("/api/projects")
            check(projects.status_code == 401, "C2 old session projects 401", projects.status_code)
            create = c.post("/api/projects", json={"name": "after-logout", "start_mode": "idea"}, headers=good)
            check(create.status_code == 401, "C3 old session create 401", create.status_code)

            c.cookies.clear()
            r = c.post("/api/auth/register", json={"username": "FinalReview2", "password": PASSWORD}, headers=origin)
            check(r.status_code == 201, "D0 register second user", r.status_code)
            session2 = c.cookies.get("aiclip_session")
            csrf2 = c.cookies.get("aiclip_csrf")
            cookie2 = f"aiclip_session={session2}; aiclip_csrf={csrf2}"

            status, payload = raw_post(port, "/api/projects", csrf="\xe9", cookie=cookie2,
                                       body=b'{"name":"must-not-save","start_mode":"idea"}')
            check(status == 403 and payload.get("code") == "csrf_failed",
                  "D1 non-ASCII CSRF create -> 403 csrf_failed", (status, payload.get("code")))

            status, payload = raw_post(port, "/api/auth/logout", csrf="\xe9", cookie=cookie2)
            check(status == 403 and payload.get("code") == "csrf_failed",
                  "D2 non-ASCII CSRF logout -> 403 csrf_failed", (status, payload.get("code")))

            c.cookies.set("aiclip_session", session2)
            c.cookies.set("aiclip_csrf", csrf2)
            me = c.get("/api/auth/me")
            check(me.status_code == 200, "E1 session survives rejected malformed CSRF", me.status_code)
            listed = c.get("/api/projects")
            check(listed.status_code == 200 and listed.json()["projects"] == [],
                  "E2 rejected create wrote nothing", listed.json() if listed.status_code == 200 else listed.status_code)

            h2 = {**origin, "X-CSRF-Token": csrf2}
            created = c.post("/api/projects", json={"name": "patch-target", "start_mode": "idea"}, headers=h2)
            check(created.status_code == 201, "F0 normal create for PATCH/DELETE", created.status_code)
            pid = created.json()["project_id"]

            cl = f"aiclip_session={session2}; aiclip_csrf={csrf2}"
            status, payload = raw_method(port, "PATCH", f"/api/projects/{pid}?expected_revision=1",
                                         csrf="\xe9", cookie=cl,
                                         body=b'{"name":"changed","expected_revision":1}')
            check(status == 403 and payload.get("code") == "csrf_failed",
                  "F1 non-ASCII CSRF PATCH -> 403 csrf_failed", (status, payload.get("code")))
            status, payload = raw_method(port, "DELETE", f"/api/projects/{pid}?expected_revision=1",
                                         csrf="\xe9\xff", cookie=cl)
            check(status == 403 and payload.get("code") == "csrf_failed",
                  "F2 non-ASCII CSRF DELETE -> 403 csrf_failed", (status, payload.get("code")))
            still = c.get(f"/api/projects/{pid}")
            check(still.status_code == 200 and still.json()["name"] == "patch-target",
                  "F3 rejected PATCH/DELETE changed nothing", still.status_code)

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
