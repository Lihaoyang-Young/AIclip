"""DU06 complete public Registry/command/authorization contract vectors."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from server.effects import Effect, registry, REGISTRY_VERSION, POLICY_PROPERTIES, EFFECT_PROPERTIES
from server.timeline_models import TimelineCommandRequest
from test_du05 import AgentProvider, _prepare_stack, _add, _clips, _command, _timeline, _csrf
from test_du06 import _effect


@pytest.mark.parametrize("effect", [
    {"registry_id": "unregistered", "version": 1},
    {"registry_id": "transform", "version": 2},
    {"registry_id": "transform", "version": True},
    {"registry_id": "transform", "version": 1.0},
    {"registry_id": "volume", "params": {"gain": False}},
    {"registry_id": "fade_in", "params": {"start_us": 0.5}},
    {"registry_id": "fade_out", "params": {"duration_us": 0}},
    {"registry_id": "fade_in", "keyframes": [{"property": "duration_us", "time_us": 0, "value": 1.0}]},
])
def test_du06_effect_strict_version_capability_and_type(effect):
    with pytest.raises(ValidationError):
        Effect.model_validate(effect)


def test_du06_public_registry_schema_units_authorization_and_generated_contract(tmp_path, monkeypatch):
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(tmp_path, monkeypatch, provider, name="DU06Schema")
        with client:
            response = client.get("/api/effects")
            assert response.status_code == 200
            actual = response.json()
            assert actual == registry()
            assert actual["version"] == REGISTRY_VERSION == "du08.1"
            assert [r["id"] for r in actual["effects"]] == [
                "transform", "volume", "fade_in", "fade_out", "ducking", "rotate", "color", "blur",
            ]
            for definition in actual["effects"]:
                schema = definition["parameters"]
                assert schema["additionalProperties"] is False
                assert set(schema["properties"]) == set(definition["units"])
                allowed_units = {
                    "microseconds", "ratio", "canvas_fraction", "degrees", "pixels",
                    "enum", "normalized_offset",
                }
                if definition["id"] == "ducking":
                    allowed_units |= {"boolean", "dBFS", "ms", "dB"}
                for prop, rule in schema["properties"].items():
                    assert "default" in rule
                    if definition["id"] == "ducking" and prop == "enabled":
                        assert rule["type"] == "boolean"
                    elif definition["id"] == "ducking" and prop == "ratio":
                        assert "exclusiveMinimum" in rule and "maximum" in rule
                    elif definition["id"] == "color" and prop == "preset":
                        assert set(rule["enum"]) == {"custom", "vivid", "mono", "soft"}
                    else:
                        assert "minimum" in rule and "maximum" in rule
                    assert definition["units"][prop] in allowed_units
            schema = app.openapi()
            assert schema["info"]["version"] == "3.0.0-du06"
            grants = schema["components"]["schemas"]["AuthorizationGrantRequest"]["properties"]["property"]["enum"]
            assert set(EFFECT_PROPERTIES + POLICY_PROPERTIES) <= set(grants)
            models = schema["components"]["schemas"]
            assert models["CurvePoint"]["additionalProperties"] is False
            assert models["CurvePoint"]["properties"]["interpolation"]["enum"] == ["linear", "hold", "smoothstep"]
            assert set(models["TimelineCommandRequest"]["properties"]) == {
                "timeline_id", "expected_revision", "idempotency_key", "commands", "context", "authorization_refs",
            }
            current = _add(client, pid, current, assets[0], key="add")
            audio = _clips(current["timeline"], "original")[0]
            bad = _command(client, pid, current, [_effect(audio["id"], opacity=0.5)],
                           key="wrong-track", expected_status=422)
            assert bad["code"] == "effect_track_mismatch"
            assert _timeline(client, pid)["timeline"]["revision"] == 2


@pytest.mark.parametrize("interpolation", ["linear", "hold", "smoothstep"])
def test_du06_api_trim_remaps_local_curve_and_undo_restores_original_points(tmp_path, monkeypatch, interpolation):
    from server.effects import sample, CurvePoint
    with AgentProvider() as provider:
        app, client, worker, pid, assets, current = _prepare_stack(
            tmp_path, monkeypatch, provider, name=f"DU06Trim{interpolation}")
        with client:
            current = _add(client, pid, current, assets[0], key="add")
            video = _clips(current["timeline"], "video")[0]
            points = [{"time_us": 0, "value": 0.0, "interpolation": interpolation},
                      {"time_us": 2_000_000, "value": 1.0}]
            current = _command(client, pid, current, [{"type": "set_keyframes",
                "clip_id": video["id"], "registry_id": "transform", "property": "opacity",
                "keyframes": points}], key="curve")
            original = _clips(current["timeline"], "video")[0]["effects"][0]["keyframes"]
            current = _command(client, pid, current, [{"type": "trim_clip", "clip_id": video["id"],
                "source_in": 500_000, "source_out": 1_500_000}], key="trim")
            remapped = _clips(current["timeline"], "video")[0]["effects"][0]["keyframes"]
            assert remapped[0]["time_us"] == 0 and remapped[-1]["time_us"] == 1_000_000
            parse = lambda ps: [CurvePoint.model_validate({k: v for k, v in p.items() if k != "property"}) for p in ps]
            for t in range(0, 1_000_001, 100_000):
                assert sample(parse(remapped), t) == pytest.approx(sample(parse(original), t + 500_000), abs=1e-12)
            current = _command(client, pid, current, [{"type": "undo"}], key="undo-trim")
            assert _clips(current["timeline"], "video")[0]["effects"][0]["keyframes"] == original
