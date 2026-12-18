"""DU-05 contract/schema valid-invalid samples and OpenAPI synchronization."""
from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from server.app import create_app
from server.models import (
    AgentTaskCreateRequest,
    AuthorizationCreateRequest,
    AuthorizationResponse,
)
from server.timeline_models import (
    AgentContext,
    TimelineCommandRequest,
    TimelineHistoryResponse,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _context(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "project_id": "project-1",
        "active_stage": "editing",
        "timeline_revision": 3,
        "playhead_us": 32_000_000,
        "selected_clip_ids": ["clip-a"],
        "selected_track_id": "video-v1",
    }
    base.update(overrides)
    return base


def test_du05_command_request_valid_and_invalid_samples() -> None:
    valid_undo = TimelineCommandRequest.model_validate({
        "timeline_id": "timeline-1", "expected_revision": 3,
        "idempotency_key": "undo-1", "commands": [{"type": "undo"}],
        "context": _context(),
    })
    assert valid_undo.commands[0].type == "undo"
    assert valid_undo.authorization_refs == []
    valid_redo = TimelineCommandRequest.model_validate({
        "timeline_id": "timeline-1", "expected_revision": 3,
        "idempotency_key": "redo-1", "commands": [{"type": "redo"}],
    })
    assert valid_redo.commands[0].type == "redo"
    valid_agent_command = TimelineCommandRequest.model_validate({
        "timeline_id": "timeline-1", "expected_revision": 3,
        "idempotency_key": "trim-1",
        "commands": [{
            "type": "trim_clip", "clip_id": "clip-a",
            "source_in": 0, "source_out": 500_000,
        }],
        "authorization_refs": ["auth-1"],
    })
    assert valid_agent_command.authorization_refs == ["auth-1"]

    invalid_samples = [
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": "k", "commands": [{"type": "undo"}], "actor": "agent"},
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": "k", "commands": [{"type": "undo"}], "owner_id": "u"},
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": "k", "commands": [{"type": "trim_clip", "clip_id": "clip-a", "source_out": True}]},
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": "k", "commands": [{"type": "trim_clip", "clip_id": "clip-a", "source_out": "500000"}]},
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": "k", "commands": [{"type": "run_ffmpeg", "args": ["-y"]}]},
        {"timeline_id": "timeline-1", "expected_revision": True, "idempotency_key": "k", "commands": [{"type": "undo"}]},
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": " ", "commands": [{"type": "undo"}]},
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": "k", "commands": []},
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": "k", "commands": [{"type": "undo"}], "authorization_refs": ["auth-1", "auth-1"]},
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": "k", "commands": [{"type": "undo"}], "context": _context(active_stage="unknown")},
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": "k", "commands": [{"type": "undo"}], "context": _context(selected_clip_ids=["clip-a", "clip-a"])},
        {"timeline_id": "timeline-1", "expected_revision": 3, "idempotency_key": "k", "commands": [{"type": "undo"}], "context": _context(playhead_us=-1)},
    ]
    for sample in invalid_samples:
        with pytest.raises(ValidationError):
            TimelineCommandRequest.model_validate(sample)


def test_du05_agent_context_and_authorization_schema_samples() -> None:
    context = AgentContext.model_validate(_context())
    assert context.selected_clip_ids == ["clip-a"]
    assert context.explicit_references == []
    assert AgentContext.model_validate(_context(selected_time_range={"start_us": 0, "end_us": 500_000})).selected_time_range
    for bad_context in (
        _context(playhead_us=True),
        _context(timeline_revision=0),
        _context(project_id="../bad"),
        _context(selected_time_range={"start_us": 500_000, "end_us": 100_000}),
        _context(selected_clip_ids=["clip-a", "clip-a"]),
        _context(explicit_references=["a", "a"]),
        {**_context(), "region": {"x": 0.1}},
        {key: value for key, value in _context().items() if key != "active_stage"},
    ):
        with pytest.raises(ValidationError):
            AgentContext.model_validate(bad_context)

    task = AgentTaskCreateRequest.model_validate({
        "instruction": " 把选中片段缩短 ", "context": _context(),
        "expected_revision": 4, "idempotency_key": "agent-1",
    })
    assert task.instruction == "把选中片段缩短"
    for bad_task in (
        {"instruction": "   ", "context": _context(), "expected_revision": 4, "idempotency_key": "k"},
        {"instruction": "x", "context": _context(), "expected_revision": 4, "idempotency_key": "k", "actor": "agent"},
        {"instruction": "x", "context": _context(), "expected_revision": True, "idempotency_key": "k"},
        {"instruction": "x", "context": _context(), "expected_revision": 4, "idempotency_key": ""},
        {"instruction": "x\x00y", "context": _context(), "expected_revision": 4, "idempotency_key": "k"},
    ):
        with pytest.raises(ValidationError):
            AgentTaskCreateRequest.model_validate(bad_task)

    valid_authorization = AuthorizationCreateRequest.model_validate({
        "timeline_id": "timeline-1", "expected_revision": 4, "job_id": "job-1",
        "idempotency_key": "approve-1",
        "grants": [
            {"clip_id": "clip-a", "property": "volume"},
            {"clip_id": "clip-a", "property": "muted"},
        ],
    })
    assert [grant.property for grant in valid_authorization.grants] == ["volume", "muted"]
    for bad_authorization in (
        {"timeline_id": "timeline-1", "expected_revision": 4, "job_id": "job-1", "idempotency_key": "k", "grants": []},
        {"timeline_id": "timeline-1", "expected_revision": 4, "job_id": "job-1", "idempotency_key": "k", "grants": [{"clip_id": "clip-a", "property": "locked"}]},
        {"timeline_id": "timeline-1", "expected_revision": 4, "job_id": "job-1", "idempotency_key": "k", "grants": [{"clip_id": "clip-a", "property": "volume"}, {"clip_id": "clip-a", "property": "volume"}]},
        {"timeline_id": "timeline-1", "expected_revision": 4, "job_id": "job-1", "idempotency_key": "k", "grants": [{"clip_id": "clip-a", "property": "volume"}], "actor": "agent"},
        {"timeline_id": "timeline-1", "expected_revision": 4, "job_id": "job-1", "idempotency_key": "k", "grants": [{"clip_id": "clip-a", "property": "volume"}], "owner_id": "u"},
    ):
        with pytest.raises(ValidationError):
            AuthorizationCreateRequest.model_validate(bad_authorization)


def test_du05_openapi_exposes_versioned_contract_and_no_client_actor(tmp_path: Path) -> None:
    app = create_app(web_dist=tmp_path / "no-dist", data_dir=tmp_path / "data", secure_cookies=False)
    schema = app.openapi()
    assert schema["info"]["version"] == "3.0.0-du06"
    for path in (
        "/api/projects/{project_id}/timeline/history",
        "/api/projects/{project_id}/agent-tasks",
        "/api/projects/{project_id}/authorizations",
    ):
        assert path in schema["paths"], path
    models = schema["components"]["schemas"]
    for name in (
        "AgentTaskCreateRequest", "AgentContext", "AuthorizationCreateRequest",
        "AuthorizationRecord", "AuthorizationResponse", "TimelineHistoryResponse",
    ):
        assert name in models, name
    grants_property = models["AuthorizationGrantRequest"]["properties"]["property"]
    assert set(grants_property["enum"]) == {
        "asset_id", "source_in", "source_out", "timeline_start",
        "duration_us", "volume", "muted", "text", "playback_rate", "z_order",
        "effects.transform.scale", "keyframes.transform.scale",
        "effects.transform.position_x", "keyframes.transform.position_x",
        "effects.transform.position_y", "keyframes.transform.position_y",
        "effects.transform.opacity", "keyframes.transform.opacity",
        "effects.transform.crop_left", "keyframes.transform.crop_left",
        "effects.transform.crop_right", "keyframes.transform.crop_right",
        "effects.transform.crop_top", "keyframes.transform.crop_top",
        "effects.transform.crop_bottom", "keyframes.transform.crop_bottom",
        "effects.volume.gain", "keyframes.volume.gain",
        "effects.fade_in.start_us", "effects.fade_in.duration_us",
        "effects.fade_out.start_us", "effects.fade_out.duration_us",
        "effects.ducking.enabled", "effects.ducking.threshold_db", "effects.ducking.ratio",
        "effects.ducking.attack_ms", "effects.ducking.release_ms", "effects.ducking.amount_db",
        "effects.rotate.angle_deg", "keyframes.rotate.angle_deg",
        "effects.color.brightness", "effects.color.contrast", "effects.color.saturation", "effects.color.preset",
        "keyframes.color.brightness", "effects.blur.sigma",
        "transition",
        "audio_gain_policy", "visual_opacity_policy", "audio_master_policy",
        "effective.rotate.angle_deg", "effective.color.brightness",
        "effective.transform.scale", "effective.transform.position_x", "effective.transform.position_y",
        "effective.transform.opacity", "effective.transform.crop_left", "effective.transform.crop_right",
        "effective.transform.crop_top", "effective.transform.crop_bottom",
    }
    for model_name in (
        "TimelineCommandRequest", "AgentTaskCreateRequest", "AuthorizationCreateRequest",
    ):
        assert "actor" not in models[model_name]["properties"]
        assert "owner_id" not in models[model_name]["properties"]
    command_request = models["TimelineCommandRequest"]["properties"]
    assert "context" in command_request and "authorization_refs" in command_request
    assert models["TimelineCommandRequest"]["additionalProperties"] is False
    assert "details" in models["ErrorResponse"]["properties"]
    envelope = models["TimelineEnvelope"]["properties"]
    assert "history" in envelope
    command_response = models["TimelineCommandResponse"]["properties"]
    assert "history" in command_response
    # Local OpenAPI snapshot matches live app (script --check is non-mutating).
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "export_openapi.py"), "--check"],
        cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=60,
    )
    assert result.returncode == 0, result.stdout + result.stderr
