"""DU-04 R1 proxy cache integrity, concurrent recovery and staging cleanup tests.

Real FastAPI + SQLite + Worker + FFmpeg/FFprobe/FFmpeg decode only; all media
is generated locally from lavfi, no provider/key/private media is used.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from core.filesystem import comparison_path, io_path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from server.app import CSRF_COOKIE, SESSION_COOKIE, create_app
from server.worker import Worker

PASSWORD = "Correct-horse-12345"
ORIGIN = "http://testserver"


def _client(app: Any) -> TestClient:
    return TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)


def _csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF_COOKIE)
    assert token
    return {"Origin": ORIGIN, "X-CSRF-Token": token}


def _register(client: TestClient, username: str) -> None:
    response = client.post(
        "/api/auth/register", json={"username": username, "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    assert response.status_code == 201, response.text


def _project(client: TestClient, name: str) -> dict[str, Any]:
    response = client.post(
        "/api/projects", json={"name": name, "start_mode": "assets", "idempotency_key": name},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _make_video(path: Path, *, color: str = "blue", duration: float = 1) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", f"color=c={color}:s=320x180:r=30:d={duration}",
        "-f", "lavfi", "-i", f"sine=frequency=700:sample_rate=48000:duration={duration}",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
        "-pix_fmt", "yuv420p", "-c:a", "aac", str(path),
    ], check=True, capture_output=True, timeout=60)
    return path


def _upload(
    client: TestClient, project_id: str, path: Path, *, key: str = "video-1",
) -> dict[str, Any]:
    current = client.get(f"/api/projects/{project_id}")
    assert current.status_code == 200, current.text
    response = client.post(
        f"/api/projects/{project_id}/assets",
        data={
            "expected_revision": str(current.json()["project_revision"]),
            "idempotency_key": key, "media_type": "video",
        },
        files={"file": (path.name, path.read_bytes(), "video/mp4")},
        headers=_csrf(client),
    )
    assert response.status_code == 201, response.text
    return response.json()


def _workspace(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/workspace")
    assert response.status_code == 200, response.text
    return response.json()


def _timeline(client: TestClient, project_id: str) -> dict[str, Any]:
    response = client.get(f"/api/projects/{project_id}/timeline")
    assert response.status_code == 200, response.text
    return response.json()


def _add_clip_and_export(
    client: TestClient, worker: Worker, project_id: str, asset: dict[str, Any],
) -> tuple[dict[str, Any], bytes]:
    timeline = _timeline(client, project_id)
    added = client.post(
        f"/api/projects/{project_id}/commands",
        json={
            "timeline_id": timeline["timeline"]["id"],
            "expected_revision": timeline["timeline"]["revision"],
            "idempotency_key": "proxy-recovery-artifact-clip",
            "commands": [{
                "type": "add_clip", "track_id": "video-v1", "asset_id": asset["asset_id"],
            }],
        },
        headers=_csrf(client),
    )
    assert added.status_code == 200, added.text
    current = added.json()
    export = client.post(
        f"/api/projects/{project_id}/export-jobs",
        json={
            "timeline_id": current["timeline"]["id"],
            "expected_revision": current["timeline"]["revision"],
            "idempotency_key": "proxy-recovery-artifact-export",
        },
        headers=_csrf(client),
    )
    assert export.status_code == 202, export.text
    assert worker.run_once() is True
    workspace = _workspace(client, project_id)
    job = next(
        job for job in workspace["jobs"] if job["job_id"] == export.json()["job"]["job_id"]
    )
    assert job["status"] == "succeeded", json.dumps(job, ensure_ascii=False)
    artifact = next(item for item in workspace["artifacts"] if item["job_id"] == job["job_id"])
    download = client.get(artifact["download_url"])
    assert download.status_code == 200
    return artifact, download.content


def _worker(app: Any) -> Worker:
    return Worker(
        app.state.settings, app.state.database, app.state.project_service,
        {**app.state.analysis_service.handlers(), **app.state.timeline_service.handlers()},
    )


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _probe(path: Path) -> dict[str, Any]:
    return json.loads(subprocess.run([
        "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
        "-of", "json", str(path),
    ], check=True, capture_output=True, timeout=60).stdout)


def _decode(path: Path) -> None:
    subprocess.run([
        "ffmpeg", "-v", "error", "-xerror", "-i", str(path), "-f", "null", "-",
    ], check=True, capture_output=True, timeout=60)


def _assert_valid_proxy(content: bytes, tmp_path: Path, label: str) -> Path:
    assert len(content) > 0
    path = tmp_path / f"proxy-{label}.mp4"
    path.write_bytes(content)
    _decode(path)
    probe = _probe(path)
    video = next(stream for stream in probe["streams"] if stream["codec_type"] == "video")
    audio = next(stream for stream in probe["streams"] if stream["codec_type"] == "audio")
    assert video["codec_name"] == "h264" and video["pix_fmt"] == "yuv420p"
    assert (video["width"], video["height"]) == (640, 360)
    assert audio["codec_name"] == "aac" and audio["sample_rate"] == "48000"
    return path


def _proxy_cache_files(app: Any, project_id: str) -> list[Path]:
    directory = io_path(app.state.settings.proxy_root / project_id, force_extended=True)
    if not directory.exists():
        return []
    return sorted(
        path for path in directory.glob("*.mp4")
        if path.is_file() and not path.name.startswith(".")
    )


def _proxy_request_with_cookies(
    app: Any, session: str, csrf: str, media_url: str, barrier: threading.Barrier | None = None,
) -> tuple[int, int, str, str]:
    with _client(app) as client:
        client.cookies.set(SESSION_COOKIE, session)
        client.cookies.set(CSRF_COOKIE, csrf)
        if barrier is not None:
            barrier.wait(timeout=20)
        response = client.get(media_url + "?proxy=1")
        return (
            response.status_code,
            len(response.content),
            _sha256(response.content),
            response.text[:200] if response.status_code != 200 else "",
        )


def _staging_files(app: Any, project_id: str) -> list[Path]:
    directory = io_path(app.state.settings.work_root / "proxies" / project_id, force_extended=True)
    if not directory.exists():
        return []
    return [path for path in directory.rglob("*") if path.is_file()]


# ---------------------------------------------------------------------------
# R04-R1-F04: corrupt non-zero / zero-byte proxy cache recovery
# ---------------------------------------------------------------------------


def test_corrupt_and_zero_byte_proxy_caches_are_repaired_with_real_media(
    tmp_path: Path,
) -> None:
    source = _make_video(tmp_path / "proxy-recovery-source.mp4")
    source_hash = _sha256(source.read_bytes())
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as owner, _client(app) as other:
        _register(owner, "ProxyRecoveryOwner")
        _register(other, "ProxyRecoveryOther")
        project = _project(owner, "ProxyRecovery")
        project_id = project["project_id"]
        asset = _upload(owner, project_id, source)

        first = owner.get(asset["media_url"] + "?proxy=1")
        assert first.status_code == 200, first.text
        good_bytes = first.content
        _assert_valid_proxy(good_bytes, tmp_path, "initial")
        cache_files = _proxy_cache_files(app, project_id)
        assert len(cache_files) == 1
        cache = cache_files[0]
        assert cache.read_bytes() == good_bytes
        assert other.get(asset["media_url"] + "?proxy=1").status_code == 404
        assert owner.get(asset["media_url"]).content == source.read_bytes()

        # Non-zero corruption with a different size must not be served as 200 bad bytes.
        corruption = b"not-a-valid-mp4-cache-corruption"
        cache.write_bytes(corruption)
        corrupted = owner.get(asset["media_url"] + "?proxy=1")
        assert corrupted.status_code == 200, corrupted.text
        assert corrupted.content != corruption
        assert _sha256(corrupted.content) != _sha256(corruption)
        _assert_valid_proxy(corrupted.content, tmp_path, "after-nonzero-corruption")
        assert cache.read_bytes() == corrupted.content
        assert _sha256(cache.read_bytes()) == _sha256(corrupted.content)

        # Same-size in-place corruption requires content-hash validation, not just stat size.
        same_size_corruption = bytes((index * 37) % 256 for index in range(len(good_bytes)))
        assert len(same_size_corruption) == len(good_bytes)
        assert same_size_corruption != good_bytes
        cache.write_bytes(same_size_corruption)
        repaired_same_size = owner.get(asset["media_url"] + "?proxy=1")
        assert repaired_same_size.status_code == 200, repaired_same_size.text
        assert repaired_same_size.content != same_size_corruption
        _assert_valid_proxy(repaired_same_size.content, tmp_path, "after-same-size-corruption")
        assert cache.read_bytes() == repaired_same_size.content

        # Zero-byte cache must recover instead of colliding with immutable publish -> 500.
        cache.write_bytes(b"")
        assert cache.stat().st_size == 0
        repaired_zero = owner.get(asset["media_url"] + "?proxy=1")
        assert repaired_zero.status_code == 200, repaired_zero.text
        assert repaired_zero.content != b""
        _assert_valid_proxy(repaired_zero.content, tmp_path, "after-zero-byte-cache")
        assert cache.stat().st_size > 0
        assert cache.read_bytes() == repaired_zero.content

        # Source media remains immutable and owner-scoped; staged derivatives are cleaned.
        assert _sha256(source.read_bytes()) == source_hash
        assert owner.get(asset["media_url"]).status_code == 200
        assert owner.get(asset["media_url"]).content == source.read_bytes()
        assert other.get(asset["media_url"] + "?proxy=1").status_code == 404
        assert _staging_files(app, project_id) == []


# ---------------------------------------------------------------------------
# Concurrent cold and corrupt-cache recovery consistency
# ---------------------------------------------------------------------------


def test_proxy_concurrent_cold_and_corrupt_cache_requests_are_consistent(
    tmp_path: Path,
) -> None:
    source = _make_video(tmp_path / "proxy-concurrency-source.mp4")
    source_hash = _sha256(source.read_bytes())
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    with _client(app) as owner:
        _register(owner, "ProxyConcurrencyOwner")
        session = owner.cookies.get(SESSION_COOKIE)
        csrf = owner.cookies.get(CSRF_COOKIE)
        assert session and csrf

        last_project_id = ""
        last_asset: dict[str, Any] | None = None
        for round_index in range(3):
            project = _project(owner, f"ProxyConcurrentRound{round_index}")
            project_id = project["project_id"]
            asset = _upload(owner, project_id, source, key=f"video-round-{round_index}")
            barrier = threading.Barrier(4)

            def call() -> tuple[int, int, str, str]:
                return _proxy_request_with_cookies(
                    app, session, csrf, asset["media_url"], barrier,
                )

            with ThreadPoolExecutor(max_workers=4) as executor:
                results = list(executor.map(lambda _index: call(), range(4)))
            assert all(item[0] == 200 for item in results), results
            assert len({item[2] for item in results}) == 1, results
            cache_files = _proxy_cache_files(app, project_id)
            assert len(cache_files) == 1
            proxy_bytes = cache_files[0].read_bytes()
            assert _sha256(proxy_bytes) == results[0][2]
            _assert_valid_proxy(proxy_bytes, tmp_path, f"round-{round_index}")
            assert _sha256(source.read_bytes()) == source_hash
            last_project_id, last_asset = project_id, asset

        assert last_asset is not None
        cache = _proxy_cache_files(app, last_project_id)[0]

        def concurrent_get(label: str) -> list[tuple[int, int, str, str]]:
            barrier = threading.Barrier(4)

            def call() -> tuple[int, int, str, str]:
                return _proxy_request_with_cookies(
                    app, session, csrf, last_asset["media_url"], barrier,
                )

            with ThreadPoolExecutor(max_workers=4) as executor:
                return list(executor.map(lambda _index: call(), range(4)))

        # Concurrent requests against a non-zero corrupted cache must all recover together.
        cache.write_bytes(b"concurrent-corrupted-proxy-cache")
        corrupt_results = concurrent_get("corrupt")
        assert all(item[0] == 200 for item in corrupt_results), corrupt_results
        assert len({item[2] for item in corrupt_results}) == 1, corrupt_results
        repaired = cache.read_bytes()
        assert _sha256(repaired) == corrupt_results[0][2]
        _assert_valid_proxy(repaired, tmp_path, "concurrent-corrupt-repair")

        # Concurrent requests against a zero-byte cache must also all recover without 500.
        cache.write_bytes(b"")
        zero_results = concurrent_get("zero")
        assert all(item[0] == 200 for item in zero_results), zero_results
        assert len({item[2] for item in zero_results}) == 1, zero_results
        repaired_zero = cache.read_bytes()
        assert repaired_zero and _sha256(repaired_zero) == zero_results[0][2]
        _assert_valid_proxy(repaired_zero, tmp_path, "concurrent-zero-repair")
        assert _sha256(source.read_bytes()) == source_hash
        assert _staging_files(app, last_project_id) == []


# ---------------------------------------------------------------------------
# R04-R1-F05: staging recovery, active producer grace, artifact safety
# ---------------------------------------------------------------------------


def test_proxy_staging_recovery_preserves_live_staging_active_producer_and_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = _make_video(tmp_path / "proxy-staging-source.mp4")
    source_hash = _sha256(source.read_bytes())
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    worker = _worker(app)
    with _client(app) as owner:
        _register(owner, "ProxyStagingOwner")
        project = _project(owner, "ProxyStaging")
        project_id = project["project_id"]
        asset = _upload(owner, project_id, source)
        artifact, artifact_bytes = _add_clip_and_export(owner, worker, project_id, asset)
        proxy = owner.get(asset["media_url"] + "?proxy=1")
        assert proxy.status_code == 200, proxy.text
        _assert_valid_proxy(proxy.content, tmp_path, "staging-baseline")
        assert worker.run_once() is False

        work_proxies = io_path(app.state.settings.work_root / "proxies", force_extended=True)
        work_proxies.mkdir(parents=True, exist_ok=True)
        old = time.time() - 3600
        legacy_orphan = work_proxies / "deadbeef-crash-leftover.mp4"
        legacy_orphan.write_bytes(b"simulated crashed legacy proxy staging")
        os.utime(legacy_orphan, (old, old))
        project_staging = work_proxies / project_id
        project_staging.mkdir(parents=True, exist_ok=True)
        old_project_leftover = project_staging / "old-project-leftover.mp4"
        old_project_leftover.write_bytes(b"old project proxy staging")
        os.utime(old_project_leftover, (old, old))
        fresh_leftover = project_staging / "fresh-project-leftover.mp4"
        fresh_leftover.write_bytes(b"fresh in-progress-like staging")
        unrelated = app.state.settings.data_dir / "keep-user-note.txt"
        unrelated.write_text("not a derivative", encoding="utf-8")
        unrelated_work = app.state.settings.work_root / "keep-user-work.txt"
        unrelated_work.write_text("not proxy staging", encoding="utf-8")

        recovered = worker.recover()
        assert recovered.get("proxy_staging_removed", 0) >= 2, recovered
        assert not legacy_orphan.exists()
        assert not old_project_leftover.exists()
        assert fresh_leftover.is_file()
        assert unrelated.read_text(encoding="utf-8") == "not a derivative"
        assert unrelated_work.read_text(encoding="utf-8") == "not proxy staging"

        # Last successful artifact and original media survive recovery.
        assert owner.get(artifact["download_url"]).content == artifact_bytes
        assert owner.get(asset["media_url"] + "?proxy=1").status_code == 200
        assert _sha256(owner.get(asset["media_url"]).content) == source_hash

        # Stale age override removes the now-old fresh leftover but never the cache/artifact.
        aged = app.state.asset_service.reconcile_files(now=time.time() + 1000)
        assert aged.get("proxy_staging_removed", 0) >= 1, aged
        assert not fresh_leftover.exists()
        assert owner.get(asset["media_url"] + "?proxy=1").status_code == 200
        assert owner.get(artifact["download_url"]).content == artifact_bytes
        assert _sha256(source.read_bytes()) == source_hash

        # Active producer staging is protected even if its mtime looks old.
        active_source = _make_video(tmp_path / "proxy-active-source.mp4", color="green")
        active_asset = _upload(owner, project_id, active_source, key="video-active")
        session = owner.cookies.get(SESSION_COOKIE)
        csrf = owner.cookies.get(CSRF_COOKIE)
        assert session and csrf
        import server.assets as assets_module

        original_run = assets_module._run
        started = threading.Event()
        release = threading.Event()
        seen_staging: list[Path] = []

        def gated_run(tool: str, label: str, args: list[str], *pargs: Any, **kwargs: Any) -> Any:
            if label == "生成浏览器代理":
                staging = Path(args[-1])
                seen_staging.append(staging)
                io_path(staging.parent).mkdir(parents=True, exist_ok=True)
                io_path(staging).write_bytes(b"in-progress proxy output")
                os.utime(io_path(staging), (old, old))
                started.set()
                if not release.wait(timeout=20):
                    raise RuntimeError("injected active proxy gate timeout")
            return original_run(tool, label, args, *pargs, **kwargs)

        monkeypatch.setattr(assets_module, "_run", gated_run)
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                _proxy_request_with_cookies,
                app, session, csrf, active_asset["media_url"],
            )
            try:
                assert started.wait(timeout=15), "proxy generation did not start"
                staging = seen_staging[0]
                assert comparison_path(staging.resolve().parent) == comparison_path((
                    app.state.settings.work_root / "proxies" / project_id
                ).resolve())
                assert staging.is_file()
                during = app.state.asset_service.reconcile_files(now=time.time())
                assert staging.is_file(), (during, staging)
                assert during.get("proxy_staging_removed", 0) == 0, during
                release.set()
                status, length, digest, error = future.result(timeout=30)
                assert status == 200 and length > 0, (status, error)
            finally:
                release.set()
        monkeypatch.setattr(assets_module, "_run", original_run)
        assert not staging.exists()
        repaired = owner.get(active_asset["media_url"] + "?proxy=1")
        assert repaired.status_code == 200
        _assert_valid_proxy(repaired.content, tmp_path, "active-producer-finished")
        assert _sha256(repaired.content) == digest
        assert owner.get(artifact["download_url"]).content == artifact_bytes
        assert _sha256(source.read_bytes()) == source_hash


def test_project_delete_reclaims_project_proxy_staging_and_cache_only(
    tmp_path: Path,
) -> None:
    source_a = _make_video(tmp_path / "delete-a.mp4", color="red")
    source_b = _make_video(tmp_path / "delete-b.mp4", color="blue")
    source_a_hash = _sha256(source_a.read_bytes())
    source_b_hash = _sha256(source_b.read_bytes())
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    worker = _worker(app)
    with _client(app) as owner:
        _register(owner, "ProxyDeleteOwner")
        project_a = _project(owner, "ProxyDeleteA")
        project_b = _project(owner, "ProxyDeleteB")
        pid_a, pid_b = project_a["project_id"], project_b["project_id"]
        asset_a = _upload(owner, pid_a, source_a)
        asset_b = _upload(owner, pid_b, source_b)
        proxy_a = owner.get(asset_a["media_url"] + "?proxy=1")
        proxy_b = owner.get(asset_b["media_url"] + "?proxy=1")
        assert proxy_a.status_code == 200 and proxy_b.status_code == 200
        _assert_valid_proxy(proxy_b.content, tmp_path, "other-project-before-delete")
        b_proxy_hash = _sha256(proxy_b.content)
        artifact_b, artifact_b_bytes = _add_clip_and_export(owner, worker, pid_b, asset_b)

        work_proxies = io_path(app.state.settings.work_root / "proxies", force_extended=True)
        old = time.time() - 3600
        legacy_orphan = work_proxies / "deadbeef-crash-leftover.mp4"
        work_proxies.mkdir(parents=True, exist_ok=True)
        legacy_orphan.write_bytes(b"old flat proxy staging")
        os.utime(legacy_orphan, (old, old))
        recovered = worker.recover()
        assert recovered.get("proxy_staging_removed", 0) >= 1
        assert not legacy_orphan.exists()

        staging_a = work_proxies / pid_a
        staging_b = work_proxies / pid_b
        staging_a.mkdir(parents=True, exist_ok=True)
        staging_b.mkdir(parents=True, exist_ok=True)
        leftover_a = staging_a / "project-a-leftover.mp4"
        keep_b = staging_b / "project-b-leftover.mp4"
        leftover_a.write_bytes(b"project a fresh leftover")
        keep_b.write_bytes(b"project b fresh leftover")
        cache_dir_a = io_path(app.state.settings.proxy_root / pid_a)
        cache_dir_b = io_path(app.state.settings.proxy_root / pid_b)
        assert cache_dir_a.exists() and cache_dir_b.exists()

        workspace_a = _workspace(owner, pid_a)
        deleted = owner.delete(
            f"/api/projects/{pid_a}?expected_revision={workspace_a['project']['project_revision']}",
            headers=_csrf(owner),
        )
        assert deleted.status_code == 204, deleted.text
        assert not cache_dir_a.exists()
        assert not staging_a.exists()
        assert not leftover_a.exists()
        assert keep_b.is_file()
        assert cache_dir_b.exists()

        # Other project's proxy cache, original media, media file and artifact survive.
        b_proxy_after = owner.get(asset_b["media_url"] + "?proxy=1")
        assert b_proxy_after.status_code == 200
        assert _sha256(b_proxy_after.content) == b_proxy_hash
        _assert_valid_proxy(b_proxy_after.content, tmp_path, "other-project-after-delete")
        assert owner.get(asset_b["media_url"]).content == source_b.read_bytes()
        assert owner.get(artifact_b["download_url"]).content == artifact_b_bytes
        assert _sha256(owner.get(artifact_b["download_url"]).content) == _sha256(artifact_b_bytes)
        # Source fixtures are untouched; deleted project's media is no longer readable.
        assert _sha256(source_a.read_bytes()) == source_a_hash
        assert _sha256(source_b.read_bytes()) == source_b_hash
        assert owner.get(asset_a["media_url"]).status_code in {404, 410}
