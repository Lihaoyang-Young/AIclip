"""INT-F01: restore captions and preserve detached audio under a deep data root."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from core.filesystem import io_path
from server.app import create_app
from tests.p3.test_du04_legacy_subtitles import provider_app
from tests.p3.test_du05_recovery_detached import (
    test_null_recovery_linked_edit_follows_parent_preserves_old_audio_and_history as _linked_recovery,
)


@pytest.mark.skipif(os.name != "nt", reason="Windows long-path regression")
@pytest.mark.parametrize("action", ["move", "delete"])
def test_deep_root_restores_linked_captions_and_preserves_old_audio(
    tmp_path: Path, provider_app: Any, action: str,
) -> None:
    provider, _ = provider_app
    data = tmp_path / "deep-recovery"
    while len(str(data)) < 348:
        data /= "ordinary-directory-segment"
    assert not str(data).startswith("\\\\?\\")
    app = create_app(web_dist=tmp_path / "no-dist-deep", data_dir=data, secure_cookies=False)
    assert app.state.settings.data_dir == data
    # Reuse the full real-media assertions, not a reduced JSON-only substitute.
    _linked_recovery(tmp_path, (provider, app), action)
    metadata = list(io_path(app.state.settings.work_root, force_extended=True).rglob("transcription_meta.json"))
    assert metadata
    assert all(len(str(path)) > 300 for path in metadata)
    assert all(path.read_bytes() for path in metadata)
