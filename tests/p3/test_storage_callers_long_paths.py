"""Caller-level long-path red regressions: SQLite, analysis and browser media."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from core.analyzer import build_proxy, _data_uri
from core.schemas import Source
from server.app import create_app
from server.config import Settings
from server.database import Database, MigrationError
from tests.p3.test_du04_proxy_recovery import (
    _make_video, _project, _register, _upload,
)


def native(path: Path) -> Path:
    if os.name != "nt":
        return path
    value = os.path.abspath(path)
    if value.startswith("\\\\?\\"):
        return Path(value)
    return Path("\\\\?\\UNC\\" + value[2:] if value.startswith("\\\\") else "\\\\?\\" + value)


def padded(root: Path, minimum: int) -> Path:
    while len(str(root.absolute())) < minimum:
        root /= "caller-path-segment-012345"
    return root


def decode(path: Path) -> dict:
    subprocess.run(
        ["ffmpeg", "-v", "error", "-xerror", "-i", str(native(path)), "-f", "null", "-"],
        check=True, capture_output=True, timeout=60,
    )
    return json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(native(path))],
        check=True, capture_output=True, timeout=60,
    ).stdout)


@pytest.mark.parametrize("minimum", [215, 315])
def test_long_database_backup_restores_committed_wal(tmp_path: Path, minimum: int) -> None:
    settings = Settings(data_dir=padded(tmp_path / "data", minimum), secure_cookies=False)
    database = Database(settings)
    database.initialize()
    with database.write() as connection:
        connection.execute("CREATE TABLE long_path_evidence(value TEXT)")
        connection.execute("INSERT INTO long_path_evidence VALUES ('committed')")
    backup = database.create_backup()
    assert len(str(backup)) > 260
    # Verify actual recovery to a different deep pathname, not just existence.
    restored = padded(tmp_path / "restored", 315) / "restored.sqlite3"
    native(restored.parent).mkdir(parents=True)
    shutil.copyfile(native(backup), native(restored))
    with sqlite3.connect(native(restored)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("SELECT value FROM long_path_evidence").fetchall() == [("committed",)]
    assert database.path == settings.database_path
    assert not list(native(settings.backups_dir).glob("*.tmp-*"))


def test_backup_failure_retains_source_and_previous_backup(tmp_path: Path, monkeypatch) -> None:
    settings = Settings(data_dir=padded(tmp_path / "data", 215), secure_cookies=False)
    database = Database(settings)
    database.initialize()
    previous = database.create_backup()
    previous_hash = hashlib.sha256(native(previous).read_bytes()).hexdigest()
    original_connect = sqlite3.connect

    def fail_temporary(path, *args, **kwargs):
        if ".tmp-" in str(path):
            raise sqlite3.OperationalError("injected shared SQLite backup failure")
        return original_connect(path, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", fail_temporary)
    with pytest.raises(MigrationError, match="backup failed") as observed:
        database.create_backup()
    assert isinstance(observed.value.__cause__, sqlite3.OperationalError)
    assert "injected shared" in str(observed.value.__cause__)
    assert hashlib.sha256(native(previous).read_bytes()).hexdigest() == previous_hash
    assert not list(native(settings.backups_dir).glob("*.tmp-*"))
    with database.read() as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_analysis_proxy_real_long_output_and_data_uri(tmp_path: Path) -> None:
    source_path = _make_video(tmp_path / "source.mp4")
    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
    folder = padded(tmp_path / "analysis", 315)
    source = Source("video_01", source_path, 1, True, 0, 0, 1)
    output = build_proxy(source, folder)
    assert output == folder / "proxy_video_01.mp4"
    assert len(str(output)) > 300
    streams = decode(output)["streams"]
    assert any(item["codec_type"] == "video" for item in streams)
    assert _data_uri(output).startswith("data:video/mp4;base64,")
    assert hashlib.sha256(source_path.read_bytes()).hexdigest() == source_hash


def test_browser_long_proxy_download_failure_retention_and_owner(tmp_path: Path, monkeypatch) -> None:
    import server.assets as assets_module

    source = _make_video(tmp_path / "source.mp4")
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest()
    data = padded(tmp_path / "data", 170)
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=data, secure_cookies=False)
    with TestClient(app, raise_server_exceptions=True) as owner, TestClient(app) as other:
        _register(owner, "LongPathOwner")
        _register(other, "LongPathOther")
        project = _project(owner, "LongPathProxy")
        asset = _upload(owner, project["project_id"], source)
        response = owner.get(asset["media_url"] + "?proxy=1")
        assert response.status_code == 200, response.text
        downloaded = tmp_path / "proxy-download.mp4"
        downloaded.write_bytes(response.content)
        streams = decode(downloaded)["streams"]
        video = next(item for item in streams if item["codec_type"] == "video")
        assert (video["width"], video["height"], video["codec_name"]) == (640, 360, "h264")
        assert other.get(asset["media_url"] + "?proxy=1").status_code == 404
        with app.state.database.read() as connection:
            owner_id = connection.execute(
                "SELECT owner_id FROM projects WHERE project_id = ?", (project["project_id"],),
            ).fetchone()[0]
        cache, _ = app.state.asset_service.proxy_path(owner_id, project["project_id"], asset["asset_id"])
        old_bytes = native(cache).read_bytes()
        # Force rebuild while retaining the previously successful MP4 bytes.
        native(cache.with_name(cache.name + ".json")).write_text("{}", encoding="utf-8")
        def failed_render(*args, **kwargs):
            raise RuntimeError("injected browser proxy render failure")
        monkeypatch.setattr(assets_module, "_run", failed_render)
        failed = owner.get(asset["media_url"] + "?proxy=1")
        assert failed.status_code == 503 and failed.json()["code"] == "proxy_failed"
        assert native(cache).read_bytes() == old_bytes
        assert hashlib.sha256(source.read_bytes()).hexdigest() == source_hash
        assert owner.get(asset["media_url"]).status_code == 200
        staging = native(app.state.settings.work_root / "proxies" / project["project_id"])
        assert not list(staging.glob("*.lock"))
        assert not list(staging.glob("*.mp4"))


@pytest.mark.parametrize("value, expected", [
    ("C:\\short\\file", "C:\\short\\file"),
    ("C:\\" + "segment\\" * 40 + "file", "\\\\?\\C:\\" + "segment\\" * 40 + "file"),
    ("\\\\host\\share\\" + "segment\\" * 40 + "file",
     "\\\\?\\UNC\\host\\share\\" + "segment\\" * 40 + "file"),
    ("\\\\?\\C:\\existing\\file", "\\\\?\\C:\\existing\\file"),
    ("\\\\?\\UNC\\host\\share\\file", "\\\\?\\UNC\\host\\share\\file"),
])
def test_pure_windows_path_vectors_on_any_host(value: str, expected: str) -> None:
    from core.filesystem import windows_io_name
    assert windows_io_name(value) == expected
    assert windows_io_name(windows_io_name(value)) == expected


@pytest.mark.parametrize("value", ["relative", "C:relative", "\\rooted", "https://host/file", "C:\\bad\x00"])
def test_pure_path_rejects_non_filesystem_inputs(value: str) -> None:
    from core.filesystem import windows_io_name
    with pytest.raises(ValueError):
        windows_io_name(value)


def test_shared_hash_io_exception_is_not_silently_converted(tmp_path: Path, monkeypatch) -> None:
    from server.cache import hash_file
    original_open = Path.open
    target = padded(tmp_path / "data", 315) / "hash.bin"
    native(target.parent).mkdir(parents=True)
    native(target).write_bytes(b"previous")
    error = OSError("injected shared read failure")
    def broken_open(path, mode="r", *args, **kwargs):
        if path.name == "hash.bin" and mode == "rb":
            raise error
        return original_open(path, mode, *args, **kwargs)
    monkeypatch.setattr(Path, "open", broken_open)
    with pytest.raises(OSError, match="shared read failure") as observed:
        hash_file(target)
    assert observed.value is error


def test_backup_failure_after_real_copy_cleans_own_pending(tmp_path: Path, monkeypatch) -> None:
    from core.filesystem import io_path
    settings = Settings(data_dir=padded(tmp_path / "data", 215), secure_cookies=False)
    database = Database(settings)
    database.initialize()
    previous = database.create_backup()
    previous_bytes = native(previous).read_bytes()
    original = database._connect_raw
    calls = 0
    class InterruptedSnapshot(sqlite3.Connection):
        def backup(self, target, *args, **kwargs):
            super().backup(target, *args, **kwargs)
            raise sqlite3.OperationalError("injected after real backup copy")
    def connect():
        nonlocal calls
        calls += 1
        if calls == 2:
            return sqlite3.connect(io_path(database.path), factory=InterruptedSnapshot)
        return original()
    monkeypatch.setattr(database, "_connect_raw", connect)
    with pytest.raises(MigrationError) as observed:
        database.create_backup()
    assert "after real backup copy" in str(observed.value.__cause__)
    assert native(previous).read_bytes() == previous_bytes
    assert not list(native(settings.backups_dir).glob("*.tmp-*"))


def test_long_timeline_export_and_download_are_fully_decodable(tmp_path: Path) -> None:
    from tests.p3.test_du04_proxy_recovery import _add_clip_and_export, _worker
    source = _make_video(tmp_path / "timeline-source.mp4")
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=padded(tmp_path / "data", 215), secure_cookies=False)
    with TestClient(app, raise_server_exceptions=True) as owner:
        _register(owner, "LongTimelineOwner")
        project = _project(owner, "LongTimelineExport")
        asset = _upload(owner, project["project_id"], source)
        _, content = _add_clip_and_export(owner, _worker(app), project["project_id"], asset)
        downloaded = tmp_path / "timeline-download.mp4"
        downloaded.write_bytes(content)
        streams = decode(downloaded)["streams"]
        video = next(item for item in streams if item["codec_type"] == "video")
        assert (video["width"], video["height"], video["r_frame_rate"]) == (1280, 720, "30/1")


def test_reconcile_long_orphan_really_removes_bytes_but_keeps_active(tmp_path: Path) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=padded(tmp_path / "data", 215), secure_cookies=False)
    with TestClient(app, raise_server_exceptions=True):
        service = app.state.asset_service
        orphan = app.state.settings.media_root / "orphan" / ("x" * 100 + ".mp4")
        active = app.state.settings.work_root / "proxies" / "project" / ("a" * 32 + "-" + "b" * 32 + ".mp4")
        dead = active.with_name("dead-" + "c" * 64 + ".mp4")
        for path in [orphan, active, dead]:
            native(path.parent).mkdir(parents=True, exist_ok=True)
            native(path).write_bytes(b"synthetic staging")
            old = time.time() - 3600
            os.utime(native(path), (old, old))
        service._register_proxy_staging(active)
        try:
            result = service.reconcile_files()
            assert result["media_orphans_removed"] == 1
            assert result["proxy_staging_removed"] == 1
            assert not native(orphan).exists() and not native(dead).exists()
            assert native(active).read_bytes() == b"synthetic staging"
        finally:
            service._unregister_proxy_staging(active)


def test_real_subtitle_filter_long_quoted_filename_without_process_cwd(tmp_path: Path) -> None:
    from core.editor import render_with_options
    from core.schemas import Caption, Clip, EditPlan, RenderOptions
    source = _make_video(tmp_path / "subtitle-source.mp4")
    job = padded(tmp_path / "quote's [bracket], semicolon;", 315)
    plan = EditPlan(
        "campus_vlog_v1", (Clip("v1", 0, 1, "synthetic"),),
        (Caption("v1", 0, 1, "LONG PATH CAPTION"),),
    )
    result = render_with_options(plan, [Source("v1", source, 1, True, 0, 0, 1)], job, RenderOptions(subtitles=True))
    assert result.path == job / "output.mp4"
    assert result.subtitles_vtt and "LONG PATH CAPTION" in result.subtitles_vtt
    streams = decode(result.path)["streams"]
    assert any(item["codec_type"] == "video" for item in streams)
