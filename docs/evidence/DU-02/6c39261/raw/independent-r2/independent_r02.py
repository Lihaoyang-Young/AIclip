"""Independent Reviewer reproduction for R02-01, R02-02, R02-04.

Run from repository root with the repo .venv Python. Writes no repo files.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import tempfile
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, SESSION_COOKIE, create_app

PASSWORD = "Reviewer-Passw0rd!"
ORIGIN = "http://testserver"
OH = {"Origin": ORIGIN}
results: list[str] = []


def check(label: str, condition: bool, detail: str = "") -> None:
    results.append(("PASS" if condition else "FAIL") + f" {label}" + (f" :: {detail}" if detail else ""))
    if not condition:
        raise AssertionError(label + " :: " + detail)


def client(app):
    return TestClient(app, base_url=ORIGIN)


def register(c, name):
    r = c.post("/api/auth/register", json={"username": name, "password": PASSWORD}, headers=OH)
    assert r.status_code == 201, r.text
    return r


def csrf(c):
    return {**OH, "X-CSRF-Token": c.cookies.get(CSRF_COOKIE)}


def create(c, name):
    r = c.post("/api/projects", json={
        "name": name, "start_mode": "idea", "idempotency_key": uuid.uuid4().hex,
    }, headers=csrf(c))
    assert r.status_code == 201, r.text
    return r.json()


def owner(c):
    r = c.get("/api/auth/me")
    assert r.status_code == 200
    return r.json()["user"]["user_id"]


NOW = "2026-12-14T00:00:00.000000Z"


def seed_rows(db, project, owner_id):
    pid = project["project_id"]
    asset_id = str(uuid.uuid4())
    job_id = str(uuid.uuid4())
    artifact_id = str(uuid.uuid4())
    with db.write() as con:
        con.execute(
            "INSERT INTO assets(asset_id, project_id, owner_id, media_type, origin, display_name, "
            "storage_key, content_hash, probe_json, source_range_json, provenance_json, created_at, updated_at) "
            "VALUES (?, ?, ?, 'video', 'upload', 'a.mp4', ?, ?, '{}', '{}', '{}', ?, ?)",
            (asset_id, pid, owner_id, f"media/{asset_id}.mp4", hashlib.sha256(b"x").hexdigest(), NOW, NOW),
        )
        con.execute(
            "INSERT INTO jobs(job_id, project_id, owner_id, type, status, input_revision, input_hash, "
            "created_at, updated_at) VALUES (?, ?, ?, 'render', 'succeeded', 1, ?, ?, ?)",
            (job_id, pid, owner_id, "0" * 64, NOW, NOW),
        )
        con.execute(
            "INSERT INTO artifacts(artifact_id, project_id, owner_id, job_id, kind, revision, storage_key, "
            "content_hash, size_bytes, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'video', 1, ?, ?, 3, 'ready', ?, ?)",
            (artifact_id, pid, owner_id, job_id, f"artifacts/{artifact_id}.mp4", "1" * 64, NOW, NOW),
        )
        con.execute(
            "INSERT INTO project_documents(project_id, owner_id, kind, revision, schema_version, "
            "payload_json, payload_hash, created_at, updated_at) VALUES (?, ?, 'conversation', 1, 1, '{}', ?, ?, ?)",
            (pid, owner_id, "2" * 64, NOW, NOW),
        )
        con.execute(
            "INSERT INTO analysis_cache(project_id, owner_id, cache_key, analysis_type, input_json, input_hash, "
            "model_json, prompt_hash, skill_json, parameters_json, analyzer_version, result_schema_version, "
            "result_schema_json, result_json, result_hash, status, created_at, updated_at) "
            "VALUES (?, ?, ?, 'analysis', '{}', ?, '{}', ?, '{}', '{}', 'a', 'r', '{\"type\":\"object\"}', "
            "'{\"ok\":true}', ?, 'ready', ?, ?)",
            (pid, owner_id, uuid.uuid4().hex, "3" * 64, "4" * 64, "5" * 64, NOW, NOW),
        )
    return asset_id, job_id, artifact_id


def counts(db, pid):
    with db.read() as con:
        return {
            table: con.execute(f"SELECT COUNT(*) FROM {table} WHERE project_id = ?", (pid,)).fetchone()[0]
            for table in ("assets", "jobs", "artifacts", "project_documents", "analysis_cache")
        }


def scenario_r0201(root: Path) -> None:
    tmp = root / "r0201"
    app = create_app(web_dist=tmp / "dist", data_dir=tmp / "data", secure_cookies=False)
    with client(app) as c:
        register(c, "ReviewOwner")
        uid = owner(c)
        target = create(c, "target")
        keep = create(c, "keep")
        seed_rows(app.state.database, target, uid)
        seed_rows(app.state.database, keep, uid)
        before_keep = counts(app.state.database, keep["project_id"])
        check("R02-01 seed target has all five tables", counts(app.state.database, target["project_id"]) == {
            "assets": 1, "jobs": 1, "artifacts": 1, "project_documents": 1, "analysis_cache": 1})

        # Final delete with no active job (job status=succeeded).
        r = c.delete(f"/api/projects/{target['project_id']}?expected_revision=1", headers=csrf(c))
        check("R02-01 final delete status 204", r.status_code == 204, r.text)
        check("R02-01 target rows all cleaned", counts(app.state.database, target["project_id"]) == {
            "assets": 0, "jobs": 0, "artifacts": 0, "project_documents": 0, "analysis_cache": 0},
            json.dumps(counts(app.state.database, target["project_id"])))
        with app.state.database.read() as con:
            tomb = con.execute("SELECT status, state_json FROM projects WHERE project_id = ?",
                               (target["project_id"],)).fetchone()
        check("R02-01 tombstone kept and status deleted",
              tomb is not None and tomb["status"] == "deleted" and json.loads(tomb["state_json"])["status"] == "deleted")
        check("R02-01 other project rows unchanged", counts(app.state.database, keep["project_id"]) == before_keep)
        check("R02-01 other project still readable",
              c.get(f"/api/projects/{keep['project_id']}").status_code == 200)

        # Mid-delete injected failure after artifacts/analysis_cache deletes -> whole txn rolls back.
        rb = create(c, "rollback")
        seed_rows(app.state.database, rb, uid)
        before = counts(app.state.database, rb["project_id"])
        with app.state.database.write() as con:
            con.execute("CREATE TRIGGER reviewer_reject_doc BEFORE DELETE ON project_documents "
                        "BEGIN SELECT RAISE(ABORT, 'reviewer injected failure'); END")
        try:
            try:
                app.state.project_service.delete(uid, rb["project_id"], expected_revision=1)
            except sqlite3.IntegrityError as exc:
                check("R02-01 injected failure raised", "reviewer injected failure" in str(exc), str(exc))
        finally:
            with app.state.database.write() as con:
                con.execute("DROP TRIGGER reviewer_reject_doc")
        with app.state.database.read() as con:
            status = con.execute("SELECT status FROM projects WHERE project_id = ?",
                                 (rb["project_id"],)).fetchone()[0]
        check("R02-01 rollback restores active project", status == "active", status)
        check("R02-01 rollback restores all target rows", counts(app.state.database, rb["project_id"]) == before,
              json.dumps(counts(app.state.database, rb["project_id"])))


def scenario_r0202(root: Path) -> None:
    for built in (False, True):
        tmp = root / f"r0202-{built}"
        dist = tmp / "dist"
        if built:
            dist.mkdir(parents=True)
            (dist / "index.html").write_text("<html>SPA</html>", encoding="utf-8")
        app = create_app(web_dist=dist, data_dir=tmp / "data", secure_cookies=False)
        with client(app) as c:
            for path in ("/api", "/api/", "/api/definitely-unknown"):
                for method in ("GET", "POST"):
                    r = c.request(method, path, follow_redirects=False)
                    ok = (r.status_code == 404
                          and r.headers["content-type"].startswith("application/json")
                          and r.json().get("code") == "api_not_found")
                    check(f"R02-02 built={built} {method} {path} -> JSON 404", ok,
                          f"{r.status_code} {r.headers.get('content-type')} {r.text[:80]}")


def scenario_r0204(root: Path) -> None:
    tmp = root / "r0204"
    app = create_app(web_dist=tmp / "dist", data_dir=tmp / "data", secure_cookies=False)
    with client(app) as c:
        register(c, "LogoutUser")
        session = c.cookies.get(SESSION_COOKIE)
        csrf_cookie = c.cookies.get(CSRF_COOKIE)
        headers = {**OH, "X-CSRF-Token": csrf_cookie}
        first = c.post("/api/auth/logout", headers=headers)
        check("R02-04 first logout 204", first.status_code == 204, first.text)
        check("R02-04 first logout clears both cookies", len(first.headers.get_list("set-cookie")) == 2,
              first.headers.get("set-cookie", ""))
        c.cookies.set(SESSION_COOKIE, session)
        c.cookies.set(CSRF_COOKIE, csrf_cookie)
        again = c.post("/api/auth/logout", headers=headers)
        check("R02-04 repeated logout 204", again.status_code == 204, again.text)
        cleared = again.headers.get_list("set-cookie")
        check("R02-04 repeated logout clears both cookies again", len(cleared) == 2, str(cleared))
        check("R02-04 old session me 401", c.get("/api/auth/me").status_code == 401)
        check("R02-04 old session projects 401", c.get("/api/projects").status_code == 401)
        check("R02-04 old session create 401", c.post("/api/projects", json={
            "name": "x", "start_mode": "idea", "idempotency_key": uuid.uuid4().hex}, headers=csrf(c)).status_code == 401)


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="reviewer-r02-"))
    print("temp root:", root)
    for name, fn in (("R02-01", scenario_r0201), ("R02-02", scenario_r0202), ("R02-04", scenario_r0204)):
        try:
            fn(root)
            print(f"== {name} completed ==")
        except AssertionError as exc:
            print(f"== {name} FAILED: {exc} ==")
    for line in results:
        print(line)
    return 0 if all(line.startswith("PASS") for line in results) else 1


if __name__ == "__main__":
    sys.exit(main())
