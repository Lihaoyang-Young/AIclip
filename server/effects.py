"""DU06 Registry and deterministic scalar curves shared by IR and compiler.

Only numeric, allowlisted expressions are ever compiled to FFmpeg. Provider
strings cannot become filter expressions.
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from server.audio_dsp import (
    AAC_I_TOLERANCE_LU,
    AAC_TP_MAX_DBTP,
    AAC_BITRATE,
    ALGORITHM_VERSION,
    CEILING_INITIAL_DBFS,
    CEILING_MAX_DBFS,
    CEILING_MIN_DBFS,
    CEILING_STEP_DB,
    CHANNELS,
    GAIN_MAX_DB,
    GAIN_MIN_DB,
    LIMITER_ATTACK_MS,
    LIMITER_LATENCY,
    LIMITER_LEVEL,
    LIMITER_RELEASE_MS,
    LIMITER_ASC,
    MAX_ATTEMPTS,
    MAX_NORMALIZATION_SAMPLES,
    PCM_I_TOLERANCE_LU,
    PCM_TP_MAX_DBTP,
    PRESET_ID,
    SAMPLE_RATE,
    STEP_MAX_DB,
    STEP_MIN_DB,
    TARGET_I_LUFS,
    TARGET_LRA_LU,
    TARGET_TP_DBTP,
)

REGISTRY_VERSION = "du08.1"
TRANSFORM_DEFAULTS = {
    "scale": 1.0, "position_x": 0.0, "position_y": 0.0, "opacity": 1.0,
    "crop_left": 0.0, "crop_right": 0.0, "crop_top": 0.0, "crop_bottom": 0.0,
}
# DEFAULTS contains numeric properties eligible for shared scalar curves. Static
# Registry fields are listed separately so non-animatable values never acquire a
# keyframe protection path or silently become dynamic.
DEFAULTS = {
    "transform": TRANSFORM_DEFAULTS, "volume": {"gain": 1.0},
    "rotate": {"angle_deg": 0.0}, "color": {"brightness": 0.0},
}
STATIC_EFFECT_FIELDS = {
    "transform": tuple(TRANSFORM_DEFAULTS), "volume": ("gain",),
    "rotate": ("angle_deg",),
    "color": ("brightness", "contrast", "saturation", "preset"),
    "blur": ("sigma",),
}
DYNAMIC_PROPERTIES = {name: tuple(values) for name, values in DEFAULTS.items()}
RANGES = {
    "scale": (0.1, 4.0), "position_x": (-1.0, 1.0), "position_y": (-1.0, 1.0),
    "opacity": (0.0, 1.0), "crop_left": (0.0, 0.9), "crop_right": (0.0, 0.9),
    "crop_top": (0.0, 0.9), "crop_bottom": (0.0, 0.9), "gain": (0.0, 4.0),
    "angle_deg": (-180.0, 180.0), "brightness": (-1.0, 1.0),
}
DUCKING_FIELDS = ("enabled", "threshold_db", "ratio", "attack_ms", "release_ms", "amount_db")
EFFECT_PROPERTIES = tuple(
    f"effects.{registry}.{prop}"
    for registry, fields in STATIC_EFFECT_FIELDS.items() for prop in fields
) + tuple(
    f"keyframes.{registry}.{prop}"
    for registry, fields in DYNAMIC_PROPERTIES.items() for prop in fields
) + ("effects.fade_in.start_us", "effects.fade_in.duration_us",
     "effects.fade_out.start_us", "effects.fade_out.duration_us",
     *tuple(f"effects.ducking.{prop}" for prop in DUCKING_FIELDS), "transition")
POLICY_PROPERTIES = ("audio_gain_policy", "visual_opacity_policy") + tuple(
    f"effective.transform.{p}" for p in TRANSFORM_DEFAULTS
) + ("effective.rotate.angle_deg", "effective.color.brightness")
GLOBAL_POLICY_PROPERTIES = ("audio_master_policy",)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TransformParams(StrictModel):
    scale: float = Field(default=1.0, strict=True, ge=0.1, le=4, allow_inf_nan=False)
    position_x: float = Field(default=0.0, strict=True, ge=-1, le=1, allow_inf_nan=False)
    position_y: float = Field(default=0.0, strict=True, ge=-1, le=1, allow_inf_nan=False)
    opacity: float = Field(default=1.0, strict=True, ge=0, le=1, allow_inf_nan=False)
    crop_left: float = Field(default=0.0, strict=True, ge=0, le=0.9, allow_inf_nan=False)
    crop_right: float = Field(default=0.0, strict=True, ge=0, le=0.9, allow_inf_nan=False)
    crop_top: float = Field(default=0.0, strict=True, ge=0, le=0.9, allow_inf_nan=False)
    crop_bottom: float = Field(default=0.0, strict=True, ge=0, le=0.9, allow_inf_nan=False)

    @model_validator(mode="after")
    def crop_area(self) -> "TransformParams":
        if self.crop_left + self.crop_right >= 1 or self.crop_top + self.crop_bottom >= 1:
            raise ValueError("crop must retain a positive area")
        return self


class VolumeParams(StrictModel):
    gain: float = Field(default=1.0, strict=True, ge=0, le=4, allow_inf_nan=False)


class FadeParams(StrictModel):
    start_us: int = Field(default=0, strict=True, ge=0, le=7_200_000_000)
    duration_us: int = Field(default=1_000_000, strict=True, ge=1, le=7_200_000_000)


class DuckingParams(StrictModel):
    """Music-only automatic ducking against the processed original track."""

    enabled: bool = Field(default=True, strict=True)
    threshold_db: float = Field(default=-30.0, strict=True, ge=-60.0, le=-6.0, allow_inf_nan=False)
    ratio: float = Field(default=4.0, strict=True, gt=1.0, le=20.0, allow_inf_nan=False)
    attack_ms: float = Field(default=20.0, strict=True, ge=1.0, le=500.0, allow_inf_nan=False)
    release_ms: float = Field(default=250.0, strict=True, ge=20.0, le=2000.0, allow_inf_nan=False)
    amount_db: float = Field(default=12.0, strict=True, ge=1.0, le=24.0, allow_inf_nan=False)


class RotateParams(StrictModel):
    angle_deg: float = Field(default=0.0, strict=True, ge=-180.0, le=180.0, allow_inf_nan=False)


class ColorParams(StrictModel):
    brightness: float = Field(default=0.0, strict=True, ge=-1.0, le=1.0, allow_inf_nan=False)
    contrast: float = Field(default=1.0, strict=True, ge=0.0, le=2.0, allow_inf_nan=False)
    saturation: float = Field(default=1.0, strict=True, ge=0.0, le=2.0, allow_inf_nan=False)
    preset: Literal["custom", "vivid", "mono", "soft"] = "custom"


class BlurParams(StrictModel):
    sigma: float = Field(default=0.0, strict=True, ge=0.0, le=40.0, allow_inf_nan=False)


PARAM_MODELS = {
    "transform": TransformParams, "volume": VolumeParams,
    "fade_in": FadeParams, "fade_out": FadeParams, "ducking": DuckingParams,
    "rotate": RotateParams, "color": ColorParams, "blur": BlurParams,
}


class CurvePoint(StrictModel):
    time_us: int = Field(strict=True, ge=0, le=7_200_000_000)
    value: float = Field(strict=True, allow_inf_nan=False)
    interpolation: Literal["linear", "hold", "smoothstep"] = "linear"
    # Preserve exact easing on trims: normalized sub-domain of the original curve.
    curve_start: float = Field(default=0.0, strict=True, ge=0, lt=1, allow_inf_nan=False)
    curve_end: float = Field(default=1.0, strict=True, gt=0, le=1, allow_inf_nan=False)

    @model_validator(mode="after")
    def domain(self) -> "CurvePoint":
        if self.curve_end <= self.curve_start:
            raise ValueError("curve domain must increase")
        return self


class Keyframe(CurvePoint):
    property: str = Field(min_length=1, max_length=40)


class Effect(StrictModel):
    registry_id: Literal[
        "transform", "volume", "fade_in", "fade_out", "ducking",
        "rotate", "color", "blur",
    ]
    version: Literal[1] = 1
    params: dict[str, Any] = Field(default_factory=dict, json_schema_extra={
        "description": "Validated against the Registry schema selected by registry_id; unknown keys forbidden.",
        "anyOf": [model.model_json_schema() for model in PARAM_MODELS.values()],
    })
    keyframes: list[Keyframe] = Field(default_factory=list, max_length=900)

    @model_validator(mode="before")
    @classmethod
    def strict_version(cls, value: Any) -> Any:
        if isinstance(value, dict) and "version" in value and type(value["version"]) is not int:
            raise ValueError("effect version must be a strict integer")
        return value

    @model_validator(mode="after")
    def registered(self) -> "Effect":
        model = PARAM_MODELS[self.registry_id]
        parsed = model.model_validate(self.params)
        # Store only provided fields; readers obtain defaults from this Registry.
        self.params = parsed.model_dump(include=set(self.params))
        groups: dict[str, list[Keyframe]] = {}
        for point in self.keyframes:
            if point.property not in DYNAMIC_PROPERTIES.get(self.registry_id, {}):
                raise ValueError("unsupported dynamic property")
            low, high = RANGES[point.property]
            if not low <= point.value <= high:
                raise ValueError("keyframe value out of range")
            group = groups.setdefault(point.property, [])
            if group and point.time_us <= group[-1].time_us:
                raise ValueError("keyframe times must strictly increase per property")
            group.append(point)
            if len(group) > 100:
                raise ValueError("at most 100 keyframes per property")
        # Linear/hold/smoothstep are monotone, so checking the union of knot times
        # is enough for individual bounds. Crop sums can peak between unequal
        # smooth curves: conservatively require the sum of their maxima < 1.
        if self.registry_id == "transform":
            for a, b in (("crop_left", "crop_right"), ("crop_top", "crop_bottom")):
                maxima = [max([self.params.get(p, DEFAULTS["transform"][p])]
                              + [k.value for k in groups.get(p, [])]) for p in (a, b)]
                if sum(maxima) >= 1:
                    raise ValueError("animated crop must retain a positive area")
        return self


def defaults(effect: Effect) -> dict[str, Any]:
    return {**PARAM_MODELS[effect.registry_id]().model_dump(), **effect.params}


def _weight(point: CurvePoint, u: float) -> float:
    if point.interpolation == "hold":
        return 0.0
    if point.interpolation == "linear":
        return u
    a, b = point.curve_start, point.curve_end
    smooth = lambda x: x * x * (3 - 2 * x)
    return (smooth(a + (b - a) * u) - smooth(a)) / (smooth(b) - smooth(a))


def sample(points: list[CurvePoint], time_us: int, default: float = 0.0) -> float:
    if not points:
        return default
    if time_us <= points[0].time_us:
        return points[0].value
    for left, right in zip(points, points[1:]):
        if time_us < right.time_us:
            u = (time_us - left.time_us) / (right.time_us - left.time_us)
            return left.value + (right.value - left.value) * _weight(left, u)
    return points[-1].value


def value_at(effect: Effect, prop: str, time_us: int) -> float:
    return sample([p for p in effect.keyframes if p.property == prop], time_us,
                  float(defaults(effect)[prop]))


def remap_effects(effects: list[Effect], offset_us: int, duration_us: int) -> list[Effect]:
    """Intersect curves with [offset, offset+duration], preserving easing domains."""
    result = []
    for original in effects:
        effect = original.model_copy(deep=True)
        if effect.registry_id in {"fade_in", "fade_out"}:
            params = defaults(effect)
            start = int(params["start_us"]) - offset_us
            end = start + int(params["duration_us"])
            # A partial fade requires its original slope; represented as opacity
            # curves instead of silently stretching its duration.
            if start < 0 or end > duration_us:
                raise ValueError("trim intersects a fade; adjust/remove the fade in the same batch first")
            effect.params = {"start_us": start, "duration_us": end - start}
        frames: list[Keyframe] = []
        for prop in DEFAULTS.get(effect.registry_id, {}):
            points = [p for p in effect.keyframes if p.property == prop]
            if not points:
                continue
            times = sorted({offset_us, offset_us + duration_us}
                           | {p.time_us for p in points if offset_us < p.time_us < offset_us + duration_us})
            for index, time in enumerate(times):
                source = next((p for p in reversed(points) if p.time_us <= time), points[0])
                point = Keyframe(property=prop, time_us=time - offset_us,
                                 value=sample(points, time), interpolation=source.interpolation)
                if index + 1 < len(times) and points[0].time_us <= time < points[-1].time_us:
                    right = next(p for p in points if p.time_us > time)
                    span = right.time_us - source.time_us
                    width = source.curve_end - source.curve_start
                    point.curve_start = source.curve_start + width * (time - source.time_us) / span
                    point.curve_end = source.curve_start + width * (min(times[index + 1], right.time_us) - source.time_us) / span
                frames.append(point)
        effect.keyframes = frames
        result.append(Effect.model_validate(effect.model_dump()))
    return result


def retime_effects(effects: list[Effect], old_rate: Any, new_rate: Any) -> list[Effect]:
    """Preserve source-anchored curve events after a playback-rate change.

    Times live on the output-local clock.  A source event at old local time t
    moves to t*old_rate/new_rate.  Integer rounding happens once per timestamp;
    collapsing two knots is rejected rather than silently deleting user work.
    """
    numerator = old_rate.num * new_rate.den
    denominator = old_rate.den * new_rate.num

    def retime(value: int) -> int:
        return (value * numerator + denominator // 2) // denominator

    result: list[Effect] = []
    for original in effects:
        effect = original.model_copy(deep=True)
        if effect.registry_id in {"fade_in", "fade_out"}:
            params = defaults(effect)
            effect.params = {
                "start_us": retime(int(params["start_us"])),
                "duration_us": max(1, retime(int(params["duration_us"]))),
            }
        frames: list[Keyframe] = []
        for point in effect.keyframes:
            moved = point.model_copy(deep=True)
            moved.time_us = retime(point.time_us)
            frames.append(moved)
        effect.keyframes = frames
        result.append(Effect.model_validate(effect.model_dump()))
    return result


def expression(effect: Effect, prop: str, variable: str = "T") -> str:
    """Scalar FFmpeg expression; variable is local seconds, never user input."""
    points = [p for p in effect.keyframes if p.property == prop]
    if not points:
        return f"{float(defaults(effect)[prop]):.12g}"
    result = f"{points[-1].value:.12g}"
    for left, right in reversed(list(zip(points, points[1:]))):
        u = f"clip(({variable}-{left.time_us / 1e6:.12g})/{(right.time_us-left.time_us)/1e6:.12g},0,1)"
        if left.interpolation == "hold":
            value = f"{left.value:.12g}"
        else:
            if left.interpolation == "smoothstep":
                a, b = left.curve_start, left.curve_end
                z = f"({a:.12g}+{b-a:.12g}*({u}))"
                f_a, f_b = a*a*(3-2*a), b*b*(3-2*b)
                u = f"(({z})*({z})*(3-2*({z}))-{f_a:.12g})/{f_b-f_a:.12g}"
            value = f"({left.value:.12g}+{right.value-left.value:.12g}*({u}))"
        result = f"if(lt({variable},{right.time_us/1e6:.12g}),{value},{result})"
    return f"if(lt({variable},{points[0].time_us/1e6:.12g}),{points[0].value:.12g},{result})"


def _unit(name: str, field: str) -> str:
    if name == "ducking":
        return {
            "enabled": "boolean", "threshold_db": "dBFS", "ratio": "ratio",
            "attack_ms": "ms", "release_ms": "ms", "amount_db": "dB",
        }[field]
    if field.endswith("_us"):
        return "microseconds"
    if field.startswith(("position", "crop")):
        return "canvas_fraction"
    if field == "angle_deg":
        return "degrees"
    if field == "sigma":
        return "pixels"
    if field == "preset":
        return "enum"
    if field == "brightness":
        return "normalized_offset"
    return "ratio"


def normalization_policy() -> dict[str, Any]:
    """Server-frozen normalization preset/algorithm contract (not client editable)."""
    return {
        "scope": "full_final_mix",
        "preset_id": PRESET_ID,
        "algorithm_version": ALGORITHM_VERSION,
        "target_i_lufs": TARGET_I_LUFS,
        "pcm_i_tolerance_lu": PCM_I_TOLERANCE_LU,
        "aac_i_tolerance_lu": AAC_I_TOLERANCE_LU,
        "target_tp_dbtp": TARGET_TP_DBTP,
        "pcm_tp_max_dbtp": PCM_TP_MAX_DBTP,
        "aac_tp_max_dbtp": AAC_TP_MAX_DBTP,
        "target_lra_lu": TARGET_LRA_LU,
        "max_attempts": MAX_ATTEMPTS,
        "gain_bounds_db": [GAIN_MIN_DB, GAIN_MAX_DB],
        "per_step_gain_bounds_db": [STEP_MIN_DB, STEP_MAX_DB],
        "limiter_ceiling_initial_dbfs": CEILING_INITIAL_DBFS,
        "limiter_ceiling_bounds_dbfs": [CEILING_MIN_DBFS, CEILING_MAX_DBFS],
        "limiter_ceiling_step_db": CEILING_STEP_DB,
        "limiter_attack_ms": LIMITER_ATTACK_MS,
        "limiter_release_ms": LIMITER_RELEASE_MS,
        "limiter_level": LIMITER_LEVEL,
        "limiter_latency": LIMITER_LATENCY,
        "limiter_asc": LIMITER_ASC,
        "aac_bitrate": AAC_BITRATE,
        "sample_rate": SAMPLE_RATE,
        "channels": CHANNELS,
        "max_samples": MAX_NORMALIZATION_SAMPLES,
    }


def registry() -> dict[str, Any]:
    extended = {"rotate", "color", "blur"}
    transitions = {
        "hard_cut": (None, "internal"), "fade_in": (None, "internal"),
        "fade_out": (None, "internal"), "fade_black": (None, "internal"),
        "cross_dissolve": ("fade", "overlap"),
        "fade_white": ("fadewhite", "overlap"), "slide_left": ("slideleft", "overlap"),
        "wipe_left": ("wipeleft", "overlap"), "zoom_in": ("zoomin", "overlap"),
        "blur": ("hblur", "overlap"),
    }
    return {
        "version": REGISTRY_VERSION,
        "effects": [{
            "id": name, "version": 1, "parameters": model.model_json_schema(),
            "dynamic_properties": list(DYNAMIC_PROPERTIES.get(name, ())),
            "units": {key: _unit(name, key) for key in model.model_fields},
            "preview": "rendered" if name == "ducking" or name in extended else "approximate",
            "renderer": (
                "ffmpeg-du08" if name in extended
                else "ffmpeg-du07" if name == "ducking"
                else "ffmpeg-du06-du07" if name in {"fade_in", "fade_out"} else "ffmpeg-du06"
            ),
            "tests": (
                ["tests/p3/test_du08.py"] if name in extended
                else ["tests/p3/test_du07.py", "tests/p3/test_du07_r031.py"] if name == "ducking"
                else ["tests/p3/test_du06.py"] + (
                    ["tests/p3/test_du07.py"] if name in {"fade_in", "fade_out"} else []
                )
            ),
        } for name, model in PARAM_MODELS.items()],
        "transitions": [
            {"id": name, "preview": "rendered" if native or name == "fade_black" else "immediate",
             "timing": timing, "renderer": "ffmpeg-du08" if name in {
                 "fade_white", "slide_left", "wipe_left", "zoom_in", "blur",
             } else "ffmpeg-du06", **({"xfade": native} if native else {}),
             "tests": ["tests/p3/test_du08.py"] if name in {
                 "fade_white", "slide_left", "wipe_left", "zoom_in", "blur",
             } else ["tests/p3/test_du06.py"]}
            for name, (native, timing) in transitions.items()
        ],
        "interpolations": ["linear", "hold", "smoothstep"],
        "playback_rate": {
            "minimum": 0.25, "maximum": 4.0, "gui_presets": [0.5, 1.0, 2.0],
            "clock": "clip_local_output", "source_mapping": "source_in+local*rate",
            "linked_roles": ["video", "original", "source_subtitle"],
            "tests": ["tests/p3/test_du08.py"],
        },
        "layers": {
            "max_video_tracks": 4, "z_order_unique": True,
            "overlay_effects": ["transform", "rotate", "color", "blur"],
            "overlay_transform_properties": ["scale", "position_x", "position_y", "opacity"],
            "unsupported_overlay_features": ["transition", "crop", "fade_in", "fade_out"],
            "audio_modes": ["linked", "muted", "none"], "preview": "rendered",
            "tests": ["tests/p3/test_du08.py"],
        },
        "normalization": {
            **normalization_policy(),
            "allow_dynamic_is_internal_capability_only": True,
            "allow_dynamic_requires_single_use_authorization": True,
            "preview": "rendered",
            "renderer": "ffmpeg-du07",
            "tests": ["tests/p3/test_du07_r031.py"],
        },
    }


class RegistryResponse(StrictModel):
    """Registry payload carries complete JSON Schemas, not a parallel UI list."""
    version: str
    effects: list[dict[str, Any]]
    transitions: list[dict[str, Any]]
    interpolations: list[Literal["linear", "hold", "smoothstep"]]
    playback_rate: dict[str, Any] = Field(default_factory=dict)
    layers: dict[str, Any] = Field(default_factory=dict)
    normalization: dict[str, Any] = Field(default_factory=dict)
