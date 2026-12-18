"""Offline Provider capability/URL/size probes; monkeypatched HTTP only."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from server.generation_provider import DashscopeGenerationProvider
from server.config import Settings
from server.services import ServiceError


def _settings(tmp_path: Path, **changes):
    base = Settings.from_env({}, data_dir=tmp_path / "data", secure_cookies=False)
    return replace(base, dashscope_api_key="offline-review-not-a-real-key", **changes)


def test_capabilities_and_cancel_are_explicit(tmp_path: Path) -> None:
    provider = DashscopeGenerationProvider(_settings(tmp_path))
    capability = provider.capabilities().providers[0]
    assert capability.configured and capability.modes == ["text_to_video"]
    assert capability.async_submit and capability.query and not capability.cancel
    assert capability.reference_transport == "not_required"
    with pytest.raises(ServiceError) as caught:
        provider.cancel("task-1")
    assert caught.value.status_code == 409 and caught.value.code == "provider_cancel_unsupported"


@pytest.mark.parametrize("url", [
    "http://dashscope.aliyuncs.com/api/v1/tasks/task-1",
    "https://dashscope.aliyuncs.com.evil.invalid/api/v1/tasks/task-1",
    "https://user:pass@dashscope.aliyuncs.com/api/v1/tasks/task-1",
    "http://127.0.0.1:19611/tasks/task-1",
])
def test_forbidden_query_url_never_reaches_http(tmp_path: Path, monkeypatch, url: str) -> None:
    provider = DashscopeGenerationProvider(_settings(
        tmp_path, generation_query_base_url=url.rsplit("/", 1)[0], provider_allow_loopback=False,
    ))
    monkeypatch.setattr("server.generation_provider.requests.get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("HTTP called")))
    with pytest.raises(ServiceError) as caught:
        provider.query("task-1")
    assert caught.value.code == "provider_url_forbidden"


def test_invalid_task_id_never_reaches_http(tmp_path: Path, monkeypatch) -> None:
    provider = DashscopeGenerationProvider(_settings(tmp_path))
    monkeypatch.setattr("server.generation_provider.requests.get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("HTTP called")))
    with pytest.raises(ServiceError) as caught:
        provider.query("../other-task")
    assert caught.value.status_code == 422 and caught.value.code == "provider_task_invalid"


class FakeDownload:
    def __init__(self, chunks: list[bytes], length: str | None) -> None:
        self.chunks = chunks
        self.headers = {} if length is None else {"Content-Length": length}
        self.status_code = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def iter_content(self, _size: int):
        yield from self.chunks


@pytest.mark.parametrize("declared", ["5", None])
def test_download_over_limit_is_rejected_and_file_removed(tmp_path: Path, monkeypatch, declared: str | None) -> None:
    provider = DashscopeGenerationProvider(_settings(
        tmp_path, provider_allow_loopback=True, max_upload_bytes=4,
    ))
    monkeypatch.setattr(
        "server.generation_provider.requests.get",
        lambda *a, **k: FakeDownload([b"123", b"45"], declared),
    )
    target = tmp_path / "candidate.mp4"
    with pytest.raises(ServiceError) as caught:
        provider.download("http://127.0.0.1:19611/generated-media", target)
    assert caught.value.status_code == 413 and caught.value.code == "generation_media_too_large"
    assert not target.exists()
