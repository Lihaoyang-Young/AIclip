"""Persistent preview must support the same deep data roots as formal export."""
import os
import subprocess

import numpy as np
import pytest

from server.app import create_app
from tests.p3 import test_du05 as h


@pytest.mark.skipif(os.name != "nt", reason="Windows long-path regression")
def test_deep_preview_api_preserves_formal_output_and_reuses_cache(tmp_path, monkeypatch):
    with h.AgentProvider() as provider:
        h._prepare_stack(tmp_path, monkeypatch, provider, name="PreviewSetup", videos=0)
        data = tmp_path / "quote's [bracket];commands"
        while len(str(data)) < 340:
            data /= "ordinary-directory-segment"
        assert not str(data).startswith("\\\\?\\")
        app = create_app(web_dist=tmp_path / "no-dist-deep", data_dir=data, secure_cookies=False)
        assert app.state.settings.data_dir == data
        with h._client(app) as client:
            h._register(client, "DeepPreviewOwner")
            pid = h._project(client, "DeepPreview")["project_id"]
            h._set_stage(client, pid, "editing")
            current = h._timeline(client, pid)
            asset = h._upload(client, pid, h._video(tmp_path / "preview-source.mp4"),
                              h._project_get(client, pid)["project_revision"])
            current = h._add(client, pid, current, asset, key="add")
            worker = h._worker(app)
            export = h._export(client, pid, current, key="formal-first")
            assert worker.run_once()
            before = h._workspace(client, pid)
            formal = h._job_by_id(before, export["job"]["job_id"])
            assert formal["status"] == "succeeded", formal
            formal_url = f"/api/projects/{pid}/artifacts/{formal['result']['artifact_id']}/download"
            old_bytes = client.get(formal_url).content
            body = {"timeline_id": current["timeline"]["id"],
                    "expected_revision": current["timeline"]["revision"], "idempotency_key": "deep-preview"}
            response = client.post(f"/api/projects/{pid}/preview-jobs", json=body, headers=h._csrf(client))
            assert response.status_code == 202, response.text
            assert worker.run_once()
            after = h._workspace(client, pid)
            job = h._job_by_id(after, response.json()["job"]["job_id"])
            assert job["status"] == "succeeded", job
            output = tmp_path / "preview.mp4"
            preview_url = f"/api/projects/{pid}/artifacts/{job['result']['artifact_id']}/download"
            output.write_bytes(client.get(preview_url).content)
            h._decode(output)
            video = next(s for s in h._probe(output)["streams"] if s["codec_type"] == "video")
            assert (video["width"], video["height"]) == (640, 360)
            raw = subprocess.check_output([
                "ffmpeg", "-v", "error", "-ss", "0.5", "-i", str(output),
                "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
            ])
            assert np.frombuffer(raw, dtype=np.uint8).reshape(360, 640, 3).mean((0, 1))[0] > 240
            assert after["artifacts"] == before["artifacts"]
            assert client.get(formal_url).content == old_bytes
            cached = client.post(f"/api/projects/{pid}/preview-jobs",
                                json={**body, "idempotency_key": "cache"}, headers=h._csrf(client))
            assert cached.status_code == 200
            assert cached.json()["job"]["job_id"] == job["job_id"]
