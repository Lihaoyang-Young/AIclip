"""Regression checks for explicit real-Provider acceptance tools (no real calls)."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BROWSER_TOOL = ROOT / "scripts" / "du03_real_acceptance.mjs"
MEDIA_TOOL = ROOT / "scripts" / "du03_verify_real_media.py"


def test_real_browser_tool_rejects_output_outside_ignored_runtime(tmp_path: Path) -> None:
    tool_root = tmp_path / "without-web-dependencies"
    isolated_tool = tool_root / "scripts" / BROWSER_TOOL.name
    isolated_tool.parent.mkdir(parents=True)
    shutil.copyfile(BROWSER_TOOL, isolated_tool)
    destination = tmp_path / "not-ignored-evidence"
    result = subprocess.run(
        ["node", str(isolated_tool), "s1", str(destination)],
        cwd=tool_root, capture_output=True, encoding="utf-8", errors="replace", timeout=30,
    )
    assert result.returncode != 0
    assert "subdirectory of the ignored repository runtime/" in result.stderr
    assert "ERR_MODULE_NOT_FOUND" not in result.stderr
    assert not destination.exists()
    assert not (tool_root / "web").exists()
    assert "local-auth.do-not-share.json" not in BROWSER_TOOL.read_text(encoding="utf-8")


def _workspace(media: Path, *, subtitles: bool = True) -> dict:
    content = media.read_bytes()
    result = {
        "warnings": ["synthetic ASR warning"],
        "subtitles_vtt": "WEBVTT\n\n00:00:00.000 --> 00:00:00.900\nReal dialogue\n",
    }
    if not subtitles:
        result["subtitles_vtt"] = None
    return {
        "last_success_artifact_id": "artifact-1",
        "render_options": {
            "subtitles": True, "keep_original": True, "fade": False, "music_asset_id": None,
        },
        "edit_plan": {
            "revision": 1,
            "clips": [{"source_id": "video_01", "start_us": 0, "end_us": 1_000_000}],
        },
        "artifacts": [{
            "artifact_id": "artifact-1", "job_id": "render-1", "revision": 1,
            "content_hash": hashlib.sha256(content).hexdigest(), "size_bytes": len(content),
        }],
        "jobs": [{
            "job_id": "render-1", "type": "render", "status": "succeeded", "result": result,
        }],
    }


def _make_media(path: Path) -> None:
    subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-y",
        "-f", "lavfi", "-i", "color=c=blue:s=1280x720:r=30:d=1",
        "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:duration=1",
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "48000", "-ac", "2", str(path),
    ], check=True, capture_output=True, timeout=60)


def _verify(media: Path, workspace: Path, output: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([
        sys.executable, str(MEDIA_TOOL), "--media", str(media), "--workspace", str(workspace),
        "--output-dir", str(output), "--target-seconds", "1",
    ], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace", timeout=120)


def test_real_media_verifier_binds_render_job_and_requires_frozen_subtitles(tmp_path: Path) -> None:
    media = tmp_path / "real.mp4"
    _make_media(media)
    workspace = tmp_path / "workspace.json"
    workspace.write_text(json.dumps(_workspace(media)), encoding="utf-8")
    passed = _verify(media, workspace, tmp_path / "valid")
    assert passed.returncode == 0, passed.stderr
    report = json.loads((tmp_path / "valid" / "media-validation.json").read_text(encoding="utf-8"))
    assert report["render_job_id"] == "render-1"
    assert report["subtitle_cue_count"] == 1 and report["subtitles_required"] is True
    assert report["render_warnings"] == ["synthetic ASR warning"]
    assert report["media"] == "real.mp4" and str(tmp_path) not in report["media"]
    private_variants = (
        str(tmp_path), str(tmp_path).replace("\\", "/"),
        json.dumps(str(tmp_path))[1:-1],
    )
    for evidence_file in (tmp_path / "valid").rglob("*"):
        if evidence_file.suffix in {".log", ".json"}:
            text = evidence_file.read_text(encoding="utf-8")
            assert all(variant not in text for variant in private_variants), evidence_file.name
    assert "filename" not in json.loads((tmp_path / "valid" / "ffprobe.json").read_text(encoding="utf-8"))["format"]

    missing = _workspace(media, subtitles=False)
    workspace.write_text(json.dumps(missing), encoding="utf-8")
    rejected = _verify(media, workspace, tmp_path / "missing-subtitles")
    assert rejected.returncode != 0
    assert "Frozen options require subtitles" in rejected.stderr
    assert "synthetic ASR warning" in rejected.stderr
    assert not (tmp_path / "missing-subtitles" / "media-validation.json").exists()

    missing["edit_plan"] = None
    workspace.write_text(json.dumps(missing), encoding="utf-8")
    wrong_snapshot = _verify(media, workspace, tmp_path / "wrong-snapshot")
    assert wrong_snapshot.returncode != 0
    assert "before any later assessment" in wrong_snapshot.stderr
    assert "Traceback" not in wrong_snapshot.stderr
