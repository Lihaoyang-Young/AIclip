"""Pure typed validation and sample-level math tests for DU-07 DSP helpers.

These tests do not call FFmpeg; real DSP/FFmpeg normalization tests live in
test_du07_dsp_normalize.py.  The helpers here deliberately do not register any
Effect/IR schema (DU-06 owns that contract).
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from server import audio_dsp
from server.audio_dsp import (
    ALGORITHM_VERSION,
    PRESET_ID,
    AudioDspValidationError,
    GainKeyframe,
    NormalizationConfig,
    compile_gain_curve,
    crossfade_weights,
    fade_gain,
)


def test_normalization_config_is_explicit_frozen_and_strict():
    off = NormalizationConfig()
    assert off.mode == "off"
    assert off.allow_dynamic is False
    assert off.target_i_lufs == -16.0
    assert off.target_tp_dbtp == -1.5
    assert off.target_lra_lu == 11.0
    assert off.algorithm_version == ALGORITHM_VERSION
    assert off.preset_id == PRESET_ID

    enabled = NormalizationConfig(
        mode="normalize",
        target_i_lufs=-16,
        target_tp_dbtp=-1.5,
        target_lra_lu=11,
        allow_dynamic=True,
        algorithm_version=ALGORITHM_VERSION,
        preset_id=PRESET_ID,
    )
    assert enabled.target_i_lufs == -16.0
    assert enabled.allow_dynamic is True
    with pytest.raises(Exception):
        enabled.mode = "off"  # type: ignore[misc]
    with pytest.raises(Exception):
        enabled.allow_dynamic = False  # type: ignore[misc]

    invalid_kwargs = [
        {"mode": "on"},
        {"mode": True},
        {"allow_dynamic": 1},
        {"allow_dynamic": "true"},
        {"target_i_lufs": -15.0},
        {"target_i_lufs": float("nan")},
        {"target_i_lufs": float("inf")},
        {"target_i_lufs": True},
        {"target_tp_dbtp": -1.0},
        {"target_tp_dbtp": float("-inf")},
        {"target_tp_dbtp": False},
        {"target_lra_lu": 12.0},
        {"target_lra_lu": float("nan")},
        {"target_lra_lu": True},
        {"algorithm_version": "bounded_crest_normalizer_v1"},
        {"algorithm_version": ""},
        {"algorithm_version": True},
        {"preset_id": "client-preset"},
        {"preset_id": 1},
    ]
    for kwargs in invalid_kwargs:
        with pytest.raises(AudioDspValidationError) as raised:
            NormalizationConfig(**kwargs)  # type: ignore[arg-type]
        assert raised.value.code == "invalid_normalization_config"
        assert raised.value.message


def test_gain_curve_linear_hold_smoothstep_are_sample_level():
    points = [
        GainKeyframe(time_us=0, value=0.25, interpolation="linear"),
        GainKeyframe(time_us=1_000_000, value=1.0, interpolation="hold"),
        GainKeyframe(time_us=2_000_000, value=0.5, interpolation="linear"),
    ]
    curve = compile_gain_curve(points, duration_us=2_000_000, default_value=0.8)
    assert curve.duration_us == 2_000_000
    assert curve.sample_rate == 48_000
    assert curve.gain_at_sample(0) == pytest.approx(0.25)
    # 0.25 -> 1.0 linear over 1 s at sample 24000 -> 0.625
    assert curve.gain_at_sample(24_000) == pytest.approx(0.625, abs=1e-12)
    # hold keeps left keyframe value through [1s, 2s)
    assert curve.gain_at_sample(48_000) == pytest.approx(1.0)
    assert curve.gain_at_sample(71_999) == pytest.approx(1.0)
    assert curve.gain_at_sample(96_000) == pytest.approx(0.5)
    # after last point holds the tail value
    assert curve.gain_at_sample(200_000) == pytest.approx(0.5)

    smooth = compile_gain_curve(
        [
            GainKeyframe(time_us=0, value=0.0, interpolation="smoothstep"),
            GainKeyframe(time_us=1_000_000, value=1.0),
        ],
        duration_us=1_000_000,
    )
    u = 0.25
    assert smooth.gain_at_sample(12_000) == pytest.approx(3 * u * u - 2 * u * u * u, abs=1e-12)
    assert smooth.gain_at_sample(24_000) == pytest.approx(0.5, abs=1e-12)

    delayed = compile_gain_curve(
        [GainKeyframe(time_us=500_000, value=0.25), GainKeyframe(time_us=1_500_000, value=0.75)],
        duration_us=2_000_000,
        default_value=0.9,
    )
    assert delayed.gain_at_sample(0) == pytest.approx(0.9)
    assert delayed.gain_at_sample(23_999) == pytest.approx(0.9)
    assert delayed.gain_at_sample(24_000) == pytest.approx(0.25)
    assert delayed.gain_at_sample(48_000) == pytest.approx(0.5, abs=1e-12)
    assert delayed.gain_at_sample(96_000) == pytest.approx(0.75)

    empty = compile_gain_curve([], duration_us=1_000_000, default_value=1.5)
    assert empty.gain_at_sample(10) == pytest.approx(1.5)


def test_gain_curve_rejects_bad_types_bounds_order_and_duplicates():
    def code(call):
        with pytest.raises(AudioDspValidationError) as raised:
            call()
        return raised.value.code

    for kwargs in [
        {"time_us": True, "value": 1.0},
        {"time_us": -1, "value": 1.0},
        {"time_us": 0, "value": float("nan")},
        {"time_us": 0, "value": float("inf")},
        {"time_us": 0, "value": -0.01},
        {"time_us": 0, "value": 4.01},
        {"time_us": 0, "value": True},
        {"time_us": 0, "value": 1.0, "interpolation": "cubic"},
        {"time_us": 0, "value": 1.0, "interpolation": None},
    ]:
        assert code(lambda kwargs=kwargs: GainKeyframe(**kwargs)) == "invalid_normalization_config"

    bad_curves = [
        # duplicate time
        ([GainKeyframe(0, 0.2), GainKeyframe(0, 0.3)], 1_000_000, 48_000, 1.0),
        # out of order
        ([GainKeyframe(10, 0.2), GainKeyframe(5, 0.3)], 1_000_000, 48_000, 1.0),
        # out of range time
        ([GainKeyframe(0, 0.2), GainKeyframe(1_000_001, 0.3)], 1_000_000, 48_000, 1.0),
        # bool duration/sample rate/default
        ([], True, 48_000, 1.0),
        ([], 0, 48_000, 1.0),
        ([], 1_000_000, True, 1.0),
        ([], 1_000_000, 0, 1.0),
        ([], 1_000_000, 48_000, True),
        ([], 1_000_000, 48_000, float("nan")),
        ([], 1_000_000, 48_000, 4.1),
        ([], 1_000_000, 48_000, -0.1),
    ]
    for points, duration_us, sample_rate, default_value in bad_curves:
        assert code(
            lambda points=points, duration_us=duration_us, sample_rate=sample_rate,
            default_value=default_value: compile_gain_curve(
                points, duration_us=duration_us, sample_rate=sample_rate, default_value=default_value
            )
        ) == "invalid_normalization_config"

    curve = compile_gain_curve([], duration_us=100)
    for index in [True, -1, 1.0, "0"]:
        assert code(lambda index=index: curve.gain_at_sample(index)) == "invalid_argument"


def test_fade_gain_is_sample_level_monotonic_and_bounded():
    total = 100
    assert fade_gain(0, total, fade_in_samples=10, fade_out_samples=20) == pytest.approx(0.0)
    assert fade_gain(5, total, fade_in_samples=10, fade_out_samples=20) == pytest.approx(0.5)
    assert fade_gain(10, total, fade_in_samples=10, fade_out_samples=20) == pytest.approx(1.0)
    assert fade_gain(79, total, fade_in_samples=10, fade_out_samples=20) == pytest.approx(1.0)
    assert fade_gain(80, total, fade_in_samples=10, fade_out_samples=20) == pytest.approx(1.0)
    assert fade_gain(90, total, fade_in_samples=10, fade_out_samples=20) == pytest.approx(0.5)
    assert fade_gain(99, total, fade_in_samples=10, fade_out_samples=20) == pytest.approx(0.05)

    smooth_mid = fade_gain(5, total, fade_in_samples=10, curve="smoothstep")
    assert smooth_mid == pytest.approx(0.5)
    assert fade_gain(1, total, fade_in_samples=10, curve="smoothstep") == pytest.approx(
        3 * 0.1**2 - 2 * 0.1**3
    )
    assert fade_gain(0, total) == pytest.approx(1.0) == fade_gain(total - 1, total)

    def code(call):
        with pytest.raises(AudioDspValidationError) as raised:
            call()
        return raised.value.code

    bad = [
        lambda: fade_gain(True, total),
        lambda: fade_gain(0, True),
        lambda: fade_gain(0, 0),
        lambda: fade_gain(100, total),
        lambda: fade_gain(-1, total),
        lambda: fade_gain(0, total, fade_in_samples=True),
        lambda: fade_gain(0, total, fade_in_samples=-1),
        lambda: fade_gain(0, total, fade_in_samples=60, fade_out_samples=41),
        lambda: fade_gain(0, total, curve="cubic"),
        lambda: fade_gain(0, total, curve=True),
    ]
    for call in bad:
        assert code(call) == "invalid_argument"


def test_crossfade_weights_linear_and_equal_power():
    assert crossfade_weights(0, 10, "linear") == pytest.approx((1.0, 0.0))
    assert crossfade_weights(5, 10, "linear") == pytest.approx((0.5, 0.5))
    assert crossfade_weights(9, 10, "linear") == pytest.approx((0.1, 0.9))

    for position in range(10):
        out_gain, in_gain = crossfade_weights(position, 10, "equal_power")
        assert out_gain == pytest.approx(math.cos(math.pi * (position / 10) / 2), abs=1e-12)
        assert in_gain == pytest.approx(math.sin(math.pi * (position / 10) / 2), abs=1e-12)
        assert out_gain * out_gain + in_gain * in_gain == pytest.approx(1.0, abs=1e-12)

    assert crossfade_weights(0, 1) == pytest.approx((1.0, 0.0))

    def code(call):
        with pytest.raises(AudioDspValidationError) as raised:
            call()
        return raised.value.code

    for call in [
        lambda: crossfade_weights(True, 10),
        lambda: crossfade_weights(0, 0),
        lambda: crossfade_weights(10, 10),
        lambda: crossfade_weights(-1, 10),
        lambda: crossfade_weights(1.0, 10),
        lambda: crossfade_weights(1, True),
        lambda: crossfade_weights(1, 10, curve="cubic"),
        lambda: crossfade_weights(1, 10, curve=True),
    ]:
        assert code(call) == "invalid_argument"


def test_module_constants_and_preset_are_finite_and_frozen():
    preset = audio_dsp._preset_diagnostics()  # internal preset view
    text = json.dumps(preset, allow_nan=False, sort_keys=True)
    assert "-16.0" in text and "bounded_crest_normalizer_v2" in text
    assert preset["target_i_lufs"] == -16.0
    assert preset["pcm_i_tolerance_lu"] == 0.3
    assert preset["aac_i_tolerance_lu"] == 0.5
    assert preset["pcm_tp_max_dbtp"] == -1.4
    assert preset["aac_tp_max_dbtp"] == -1.0
    assert preset["max_attempts"] == 6
    assert preset["gain_bounds_db"] == [-24.0, 36.0]
    assert preset["per_step_gain_bounds_db"] == [-12.0, 18.0]
    assert preset["limiter_ceiling_bounds_dbfs"] == [-3.0, -1.5]
    assert preset["limiter_ceiling_initial_dbfs"] == -2.0
    assert preset["limiter_ceiling_step_db"] == 0.5
    assert preset["limiter_attack_ms"] == 1.0
    assert preset["limiter_release_ms"] == 25.0
    assert preset["limiter_asc"] == 0

    def walk(value):
        if isinstance(value, bool) or isinstance(value, int) or isinstance(value, str):
            return
        if isinstance(value, float):
            assert math.isfinite(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)
        else:
            raise AssertionError(type(value))

    walk(preset)
