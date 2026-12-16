"""DU-07 reusable audio DSP helpers: bounded loudness normalization + sample math.

This module is a production *internal* implementation intended to be called by
the existing server-side ``TimelineRenderer`` after the complete final mix is
assembled and before AAC encapsulation.  It is not a second HTTP/CLI render
entry, does not read/write Timeline IR, and deliberately does not depend on the
future DU-06 Registry/keyframe/preview schema.  ``input_path`` and output
destinations must be server-derived trusted paths inside the caller's isolated
work directory (never raw client-supplied paths/FFmpeg expressions).

Security / authorization contract
---------------------------------
``NormalizationConfig.allow_dynamic`` is only a *server-verified capability
flag*.  It is NOT the final user authorization.  Before constructing a config
with ``allow_dynamic=True`` (or enabling normalization at all), the unified
command/job service must verify owner/project/timeline revision, protected
attributes (including manual volume/keyframes/fades/ducking/legacy Clip.volume),
exact old/new digests, one-time authorization, locks and CAS.  This module must
never be used to bypass those checks.  With ``allow_dynamic=False`` and a
dynamic render required, ``normalize_audio`` rejects before any dynamic render
and leaves existing outputs untouched.

All processing uses real FFmpeg/FFprobe from PATH, strict finite typed inputs
(``bool`` rejected), streaming fixed-size PCM buffers (no whole-file arrays),
known-format forced demuxers, bounded attempts/gain/ceiling, independent
PCM/AAC R128 remeasurement, strict JSON-safe public diagnostics (no bare
NaN/Infinity, no paths, no stderr/secrets), cancellation/timeout checks, a
private frozen source and rotated working pair, and one atomic reference
publication after validation. ``normalization_type`` from loudnorm is
recorded as measurement metadata only and never used as the processing mode.
"""
from __future__ import annotations

import array
import hashlib
import json
import logging
import math
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Literal

LOGGER = logging.getLogger(__name__)

SCHEMA_VERSION = "du07.audio_dsp.v2"
ALGORITHM_VERSION = "bounded_crest_normalizer_v2"
PRESET_ID = "du07_frozen_v1"

SAMPLE_RATE = 48_000
CHANNELS = 2
TARGET_I_LUFS = -16.0
PCM_I_TOLERANCE_LU = 0.3
AAC_I_TOLERANCE_LU = 0.5
TARGET_TP_DBTP = -1.5
PCM_TP_MAX_DBTP = -1.4
AAC_TP_MAX_DBTP = -1.0
TARGET_LRA_LU = 11.0
MAX_ATTEMPTS = 6
GAIN_MIN_DB = -24.0
GAIN_MAX_DB = 36.0
STEP_MIN_DB = -12.0
STEP_MAX_DB = 18.0
LIMITER_ATTACK_MS = 1.0
LIMITER_RELEASE_MS = 25.0
LIMITER_LEVEL = 0
LIMITER_LATENCY = 1
LIMITER_ASC = 0
CEILING_INITIAL_DBFS = -2.0
CEILING_MIN_DBFS = -3.0
CEILING_MAX_DBFS = -1.5
CEILING_STEP_DB = 0.5
AAC_BITRATE = "192k"
LIMITER_TYPE = "sample_peak_lookahead_limiter_alimiter"

SILENCE_PEAK_THRESHOLD = 1e-8
BELOW_GATE_PEAK_THRESHOLD = 1e-4
MIN_R128_DURATION_S = 0.4
MIN_R128_SAMPLES = round(MIN_R128_DURATION_S * SAMPLE_RATE)
NO_PROGRESS_EPSILON_LU = 0.05
NO_PROGRESS_EPSILON_DBTP = 0.05
NO_PROGRESS_MIN_GAIN_INCREASE_DB = 0.5
LINEAR_VERIFY_MAX_ABS_ERROR = 1e-5

MAX_NORMALIZATION_SAMPLES = 2 * 60 * 60 * SAMPLE_RATE
MAX_GAIN_DURATION_US = 2 * 60 * 60 * 1_000_000
DEFAULT_TIMEOUT_S = 3600.0
MAX_TIMEOUT_S = 43200.0
DEFAULT_QUOTA_BYTES = 8 * 1024**3
MAX_QUOTA_BYTES = 64 * 1024**3
DISK_RESERVE_BYTES = 32 * 1024 * 1024

PCM_FRAME_BYTES = CHANNELS * 4
STREAM_CHUNK_BYTES = 16_384
STREAM_QUEUE_CHUNKS = 4
COMPARE_CHUNK_FRAMES = STREAM_CHUNK_BYTES // PCM_FRAME_BYTES
FILE_HASH_CHUNK_BYTES = 1024 * 1024
MAX_STDERR_CAPTURE_BYTES = 64 * 1024
MAX_STDOUT_CAPTURE_BYTES = 64 * 1024
MAX_INPUT_BYTES = 8 * 1024**3
MAX_MANIFEST_BYTES = 16 * 1024
VERSION_DIRECTORY = ".audio-versions"
MAX_PAIR_READ_BYTES = 128 + MAX_NORMALIZATION_SAMPLES * 8 + math.ceil(0.75 * MAX_NORMALIZATION_SAMPLES) + 65536 + MAX_MANIFEST_BYTES
_ACTIVE_WORKDIRS: set[tuple[int, int]] = set()
_ACTIVE_WORKDIRS_LOCK = threading.Lock()
MIN_10MS_WINDOW_FRAMES = SAMPLE_RATE // 100
HOP_5MS_FRAMES = SAMPLE_RATE // 200
STAGING_PREFIX = ".audio-dsp-"
_EPS = 1e-9


class AudioDspError(RuntimeError):
    """Public-safe DSP error: ``code`` and ``message`` never contain paths."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class AudioDspValidationError(AudioDspError):
    """Invalid arguments, config, media format, or policy input."""


class AudioDspResourceError(AudioDspError):
    """Quota/disk/output publication resource failure."""


class AudioDspCancelled(AudioDspError):
    """Cooperative cancellation requested by the caller/worker."""


class AudioDspTimeout(AudioDspError):
    """Overall normalization deadline exceeded."""


class _PipelineFailure(RuntimeError):
    """Internal FFmpeg/DSP stage failure converted to an explicit unmet result."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.code = code
        self.detail = detail


class _ToolResult:
    __slots__ = ("stdout", "stderr", "returncode")

    def __init__(self, stdout: bytes, stderr: bytes, returncode: int) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


# ---------------------------------------------------------------------------
# Validation and JSON helpers
# ---------------------------------------------------------------------------


def _finite_number(
    name: str,
    value: Any,
    *,
    code: str,
    minimum: float | None = None,
    maximum: float | None = None,
    exclusive_minimum: bool = False,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AudioDspValidationError(code, f"{name}必须为有限数值")
    try:
        parsed = float(value)
    except (OverflowError, ValueError) as exc:
        raise AudioDspValidationError(code, f"{name}必须为有限数值") from exc
    if not math.isfinite(parsed):
        raise AudioDspValidationError(code, f"{name}必须为有限数值")
    if minimum is not None:
        if exclusive_minimum and not parsed > minimum:
            raise AudioDspValidationError(code, f"{name}超出允许范围")
        if not exclusive_minimum and parsed < minimum:
            raise AudioDspValidationError(code, f"{name}超出允许范围")
    if maximum is not None and parsed > maximum:
        raise AudioDspValidationError(code, f"{name}超出允许范围")
    return parsed


def _strict_int(
    name: str,
    value: Any,
    *,
    code: str,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise AudioDspValidationError(code, f"{name}必须为整数")
    if minimum is not None and value < minimum:
        raise AudioDspValidationError(code, f"{name}超出允许范围")
    if maximum is not None and value > maximum:
        raise AudioDspValidationError(code, f"{name}超出允许范围")
    return value


def _parse_finite(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        try:
            parsed = float(value)
        except (OverflowError, ValueError):
            return None
        return parsed if math.isfinite(parsed) else None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = float(text)
        except ValueError:
            return None
        return parsed if math.isfinite(parsed) else None
    return None


def _round(value: float | None, digits: int = 6) -> float | None:
    if value is None or not math.isfinite(value):
        return None
    return round(float(value), digits)


def _db_amp(value: float | None) -> float | None:
    if value is None or value <= 0 or not math.isfinite(value):
        return None
    return _round(20.0 * math.log10(value))


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, str) or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, Path):
        raise TypeError("paths are not JSON-safe public DSP diagnostics")
    raise TypeError(f"unsupported public DSP JSON type: {type(value)!r}")


def _sanitize_measurement(raw: dict[str, Any]) -> dict[str, Any]:
    keys = ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    values: dict[str, float | None] = {}
    non_finite: dict[str, str] = {}
    for key in keys:
        raw_value = raw.get(key)
        parsed = _parse_finite(raw_value)
        values[key] = parsed
        if parsed is None:
            if isinstance(raw_value, str) and raw_value.strip():
                non_finite[key] = raw_value.strip()
            elif raw_value is not None:
                non_finite[key] = str(raw_value)
            else:
                non_finite[key] = "null"
    normalization_type = raw.get("normalization_type")
    if not isinstance(normalization_type, str):
        normalization_type = None
    return {
        "input_i": values["input_i"],
        "input_tp": values["input_tp"],
        "input_lra": values["input_lra"],
        "input_thresh": values["input_thresh"],
        "target_offset": values["target_offset"],
        # Measurement metadata only; never used to choose the processing mode.
        "normalization_type": normalization_type,
        "normalization_type_interpretation": "loudnorm_measurement_metadata_only",
        "non_finite_raw": non_finite,
    }


# ---------------------------------------------------------------------------
# Typed public config/result and pure sample-level math helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class NormalizationConfig:
    """Explicit normalization configuration with server-frozen preset bounds.

    ``allow_dynamic`` must only be set by the unified server command/job layer
    after it verified single-use authorization and protected properties.  This
    config cannot express a different target/tolerance or arbitrary FFmpeg
    expression.
    """

    mode: Literal["off", "normalize"] = "off"
    target_i_lufs: float = TARGET_I_LUFS
    target_tp_dbtp: float = TARGET_TP_DBTP
    target_lra_lu: float = TARGET_LRA_LU
    allow_dynamic: bool = False
    algorithm_version: str = ALGORITHM_VERSION
    preset_id: str = PRESET_ID

    def __post_init__(self) -> None:
        code = "invalid_normalization_config"
        if type(self.mode) is not str or self.mode not in ("off", "normalize"):
            raise AudioDspValidationError(code, "归一化模式必须为off或normalize")
        if type(self.allow_dynamic) is not bool:
            raise AudioDspValidationError(code, "allow_dynamic必须为布尔值")
        for field_name, value, expected in (
            ("target_i_lufs", self.target_i_lufs, TARGET_I_LUFS),
            ("target_tp_dbtp", self.target_tp_dbtp, TARGET_TP_DBTP),
            ("target_lra_lu", self.target_lra_lu, TARGET_LRA_LU),
        ):
            parsed = _finite_number(field_name, value, code=code)
            if parsed != expected:
                raise AudioDspValidationError(
                    code, "归一化目标/容差由服务端冻结preset固定，不能由调用方修改或扩大"
                )
            object.__setattr__(self, field_name, parsed)
        if type(self.algorithm_version) is not str or self.algorithm_version != ALGORITHM_VERSION:
            raise AudioDspValidationError(code, "不支持的归一化算法版本")
        if type(self.preset_id) is not str or self.preset_id != PRESET_ID:
            raise AudioDspValidationError(code, "不支持的归一化服务端preset")


@dataclass(frozen=True, slots=True)
class GainKeyframe:
    time_us: int
    value: float
    interpolation: Literal["linear", "hold", "smoothstep"] = "linear"

    def __post_init__(self) -> None:
        code = "invalid_normalization_config"
        if type(self.time_us) is not int or self.time_us < 0:
            raise AudioDspValidationError(code, "关键帧时间必须为非负整数微秒")
        if type(self.interpolation) is not str or self.interpolation not in (
            "linear", "hold", "smoothstep",
        ):
            raise AudioDspValidationError(code, "不支持的关键帧插值类型")
        object.__setattr__(
            self,
            "value",
            _finite_number("value", self.value, code=code, minimum=0.0, maximum=4.0),
        )


@dataclass(frozen=True, slots=True)
class GainCurve:
    points: tuple[GainKeyframe, ...]
    duration_us: int
    sample_rate: int = SAMPLE_RATE
    default_value: float = 1.0

    def gain_at_sample(self, sample_index: int) -> float:
        _strict_int("sample_index", sample_index, code="invalid_argument", minimum=0)
        points = self.points
        if not points:
            return self.default_value
        time_us = sample_index * 1_000_000.0 / self.sample_rate
        if time_us < points[0].time_us:
            return self.default_value
        if time_us >= points[-1].time_us:
            return points[-1].value
        left = points[0]
        right = points[1]
        for index in range(len(points) - 1):
            if points[index].time_us <= time_us < points[index + 1].time_us:
                left = points[index]
                right = points[index + 1]
                break
        span = right.time_us - left.time_us
        if span <= 0:
            return left.value
        u = _clamp((time_us - left.time_us) / span, 0.0, 1.0)
        if left.interpolation == "hold":
            return left.value
        if left.interpolation == "smoothstep":
            shaped = 3.0 * u * u - 2.0 * u * u * u
        else:
            shaped = u
        return left.value + (right.value - left.value) * shaped


def compile_gain_curve(
    points: Iterable[GainKeyframe],
    *,
    duration_us: int,
    sample_rate: int = SAMPLE_RATE,
    default_value: float = 1.0,
) -> GainCurve:
    """Validate/compile typed sample-level gain keyframes (no IR/Registry)."""

    code = "invalid_normalization_config"
    if isinstance(points, (str, bytes, dict)):
        raise AudioDspValidationError(code, "关键帧必须为类型化点序列")
    try:
        point_list = list(points)
    except TypeError as exc:
        raise AudioDspValidationError(code, "关键帧必须为类型化点序列") from exc
    if not all(isinstance(point, GainKeyframe) for point in point_list):
        raise AudioDspValidationError(code, "关键帧必须为GainKeyframe")
    _strict_int(
        "duration_us", duration_us, code=code, minimum=1, maximum=MAX_GAIN_DURATION_US,
    )
    _strict_int("sample_rate", sample_rate, code=code, minimum=1, maximum=192_000)
    checked_default = _finite_number(
        "default_value", default_value, code=code, minimum=0.0, maximum=4.0,
    )
    previous_time = -1
    for point in point_list:
        if point.time_us <= previous_time:
            raise AudioDspValidationError(code, "关键帧时间必须严格递增且不得重复")
        if point.time_us > duration_us:
            raise AudioDspValidationError(code, "关键帧时间不得超出片段时长")
        previous_time = point.time_us
    return GainCurve(
        points=tuple(point_list),
        duration_us=duration_us,
        sample_rate=sample_rate,
        default_value=checked_default,
    )


def _fade_curve(u: float, curve: str) -> float:
    if curve == "smoothstep":
        return 3.0 * u * u - 2.0 * u * u * u
    return u


def fade_gain(
    sample_index: int,
    total_samples: int,
    *,
    fade_in_samples: int = 0,
    fade_out_samples: int = 0,
    curve: Literal["linear", "smoothstep"] = "linear",
) -> float:
    """Sample-accurate linear amplitude fade multiplier in [0, 1]."""

    code = "invalid_argument"
    _strict_int("sample_index", sample_index, code=code, minimum=0)
    _strict_int("total_samples", total_samples, code=code, minimum=1)
    _strict_int("fade_in_samples", fade_in_samples, code=code, minimum=0)
    _strict_int("fade_out_samples", fade_out_samples, code=code, minimum=0)
    if sample_index >= total_samples:
        raise AudioDspValidationError(code, "sample_index超出片段样本范围")
    if fade_in_samples + fade_out_samples > total_samples:
        raise AudioDspValidationError(code, "淡入与淡出样本数之和不得超过片段长度")
    if type(curve) is not str or curve not in ("linear", "smoothstep"):
        raise AudioDspValidationError(code, "不支持的淡入淡出曲线")
    gain = 1.0
    if fade_in_samples and sample_index < fade_in_samples:
        gain *= _fade_curve(sample_index / fade_in_samples, curve)
    if fade_out_samples and sample_index >= total_samples - fade_out_samples:
        remaining = total_samples - sample_index
        gain *= _fade_curve(remaining / fade_out_samples, curve)
    return _clamp(gain, 0.0, 1.0)


def crossfade_weights(
    position: int,
    length: int,
    curve: Literal["linear", "equal_power"] = "linear",
) -> tuple[float, float]:
    """Return ``(outgoing_gain, incoming_gain)`` for one overlap sample."""

    code = "invalid_argument"
    _strict_int("position", position, code=code, minimum=0)
    _strict_int("length", length, code=code, minimum=1)
    if position >= length:
        raise AudioDspValidationError(code, "position必须小于交叉淡化长度")
    if type(curve) is not str or curve not in ("linear", "equal_power"):
        raise AudioDspValidationError(code, "不支持的交叉淡化曲线")
    u = position / length
    if curve == "equal_power":
        return (
            math.cos(math.pi * u / 2.0),
            math.sin(math.pi * u / 2.0),
        )
    return 1.0 - u, u


def _config_dict(config: NormalizationConfig) -> dict[str, Any]:
    return {
        "mode": config.mode,
        "target_i_lufs": config.target_i_lufs,
        "target_tp_dbtp": config.target_tp_dbtp,
        "target_lra_lu": config.target_lra_lu,
        "allow_dynamic": config.allow_dynamic,
        "algorithm_version": config.algorithm_version,
        "preset_id": config.preset_id,
    }


def _preset_diagnostics() -> dict[str, Any]:
    return {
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
        "min_r128_duration_s": MIN_R128_DURATION_S,
        "silence_peak_threshold": SILENCE_PEAK_THRESHOLD,
        "below_gate_peak_threshold": BELOW_GATE_PEAK_THRESHOLD,
        "no_progress_epsilon_lu": NO_PROGRESS_EPSILON_LU,
        "no_progress_epsilon_dbtp": NO_PROGRESS_EPSILON_DBTP,
        "no_progress_min_gain_increase_db": NO_PROGRESS_MIN_GAIN_INCREASE_DB,
        "linear_verify_max_abs_error": LINEAR_VERIFY_MAX_ABS_ERROR,
        "max_samples": MAX_NORMALIZATION_SAMPLES,
    }


def estimate_work_bytes(samples: int, *, input_bytes: int | None = None) -> int:
    """Peak additional disk: frozen source, rotated pair and bounded reference.

    Retained versions/orphans are counted separately as existing workdir bytes.
    Without source size, assume canonical float stereo WAV size for planning.
    """

    samples = _strict_int(
        "samples", samples, code="invalid_argument", minimum=1, maximum=MAX_NORMALIZATION_SAMPLES,
    )
    if input_bytes is None:
        input_bytes = 128 + samples * PCM_FRAME_BYTES
    _strict_int("input_bytes", input_bytes, code="invalid_argument", minimum=0, maximum=MAX_INPUT_BYTES)
    return input_bytes + 128 + samples * 8 + max(4096, math.ceil(0.75 * samples)) + 65536 + MAX_MANIFEST_BYTES


@dataclass(frozen=True, slots=True)
class NormalizationResult:
    schema_version: str
    algorithm_version: str
    preset: dict[str, Any]
    config: dict[str, Any]
    status: str
    mode: str
    target_met: bool
    failure_reason: str | None
    bypass_reason: str | None
    input_sha256: str | None
    canonical_input_pcm_sha256: str | None
    input_probe: dict[str, Any] | None
    input_stats: dict[str, Any] | None
    input_samples: int | None
    expected_samples: int | None
    input_measurement: dict[str, Any] | None
    mode_selection: dict[str, Any] | None
    attempts_used: int
    attempts: tuple[dict[str, Any], ...]
    final_output: dict[str, Any] | None
    outputs_published: bool
    output_pcm_sha256: str | None
    output_aac_sha256: str | None
    output_pcm_samples: int | None
    output_aac_decoded_samples: int | None
    dynamic_processing: dict[str, Any]
    diagnostics: dict[str, Any]
    pcm_output: Path | None = None
    aac_output: Path | None = None
    pair_manifest: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        return _json_safe({
            "schema_version": self.schema_version,
            "algorithm_version": self.algorithm_version,
            "preset": self.preset,
            "config": self.config,
            "status": self.status,
            "mode": self.mode,
            "target_met": self.target_met,
            "failure_reason": self.failure_reason,
            "bypass_reason": self.bypass_reason,
            "input_sha256": self.input_sha256,
            "canonical_input_pcm_sha256": self.canonical_input_pcm_sha256,
            "input_probe": self.input_probe,
            "input_stats": self.input_stats,
            "input_samples": self.input_samples,
            "expected_samples": self.expected_samples,
            "input_measurement": self.input_measurement,
            "mode_selection": self.mode_selection,
            "attempts_used": self.attempts_used,
            "attempts": list(self.attempts),
            "final_output": self.final_output,
            "outputs_published": self.outputs_published,
            "output_pcm_sha256": self.output_pcm_sha256,
            "output_aac_sha256": self.output_aac_sha256,
            "output_pcm_samples": self.output_pcm_samples,
            "output_aac_decoded_samples": self.output_aac_decoded_samples,
            "dynamic_processing": self.dynamic_processing,
            "diagnostics": self.diagnostics,
        })

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False)


# ---------------------------------------------------------------------------
# Execution context, cancellation/timeout, command and PCM stream handling
# ---------------------------------------------------------------------------


class _ExecutionContext:
    def __init__(
        self,
        *,
        cancel_event: Any,
        timeout_s: float,
        workdir: Path,
        input_path: Path,
    ) -> None:
        self.cancel_event = cancel_event
        self.timeout_s = timeout_s
        self.workdir = workdir
        self.input_path = input_path
        self.started = time.perf_counter()
        self.deadline = self.started + timeout_s
        self.commands: list[dict[str, Any]] = []
        self.tool_versions: dict[str, str] = {}
        self.estimated_peak_bytes: int | None = None
        self.quota_bytes: int | None = None
        self.existing_bytes_before: int | None = None
        self.disk_free_bytes_checked: int | None = None
        self.observed_staging_bytes_peak = 0
        self.observed_staging_files_peak = 0
        self.staging: Path | None = None
        self.scan_limit = MAX_NORMALIZATION_SAMPLES
        self.expected_samples: int | None = None
        self.source_fingerprint: tuple[int, ...] | None = None
        self.source_sha256: str | None = None
        self.snapshot_path: Path | None = None
        self.snapshot_bytes = 0
        self.media_sink: tuple[str, Path, int] | None = None
        self.published_pair: tuple[Path, Path, Path] | None = None
        self.validated_pair_hashes: tuple[str, str] | None = None
        self.result_factory: Callable[[Path, Path, Path], NormalizationResult] | None = None
        self._input_tokens = {str(input_path), str(input_path.resolve())}
        self._workdir_tokens = {str(workdir), str(workdir.resolve())}

    def check(self) -> None:
        if self.cancel_event is not None and self.cancel_event.is_set():
            raise AudioDspCancelled("cancelled", "归一化任务已取消，未发布输出")
        if time.perf_counter() >= self.deadline:
            raise AudioDspTimeout("timeout", "归一化处理超时，未发布输出")

    def elapsed_ms(self) -> float:
        return round((time.perf_counter() - self.started) * 1000.0, 3)

    def sanitize_argv(self, tokens: Iterable[Any]) -> list[str]:
        sanitized: list[str] = []
        for token in tokens:
            text = str(token)
            if text in self._input_tokens:
                sanitized.append("<input>")
                continue
            if any(
                text == root or text.startswith(root + os.sep) or text.startswith(root + "/")
                for root in self._workdir_tokens
            ):
                sanitized.append("<workdir-file>")
                continue
            for root in self._input_tokens:
                if root and root in text:
                    text = text.replace(root, "<input>")
            for root in self._workdir_tokens:
                if root and root in text:
                    text = text.replace(root, "<workdir-file>")
            if re.match(r"^[A-Za-z]:[\\/]", text) or text.startswith("\\\\") or text.startswith("//"):
                text = "<path>"
            sanitized.append(text)
        return sanitized

    def run_tool(self, stage: str, program: str, args: list[str]) -> _ToolResult:
        # Diagnostic stdout fails closed; stderr keeps a bounded tail including
        # loudnorm JSON. Media stdout is drained by the checked disk writer.
        output = bytearray()
        sink = self.media_sink if self.media_sink and self.media_sink[0] == stage else None
        with self.open_stream(stage, program, args) as stream:
            if sink:
                with sink[1].open("wb", buffering=0) as handle:
                    while chunk := stream.read(STREAM_CHUNK_BYTES):
                        _write_checked(self, handle, chunk, sink[2])
            else:
                while chunk := stream.read(STREAM_CHUNK_BYTES):
                    if len(output) + len(chunk) > MAX_STDOUT_CAPTURE_BYTES:
                        raise _PipelineFailure("tool_stdout_limit")
                    output.extend(chunk)
        return _ToolResult(bytes(output), bytes(stream._stderr), stream._proc.returncode)

    def open_stream(self, stage: str, program: str, args: list[str]) -> "_CommandStream":
        return _CommandStream(self, stage, program, [str(item) for item in args])

    def resource_diagnostics(self) -> dict[str, Any]:
        return {
            "estimated_peak_bytes": self.estimated_peak_bytes,
            "quota_bytes": self.quota_bytes,
            "workdir_existing_bytes_before": self.existing_bytes_before,
            "disk_free_bytes_checked": self.disk_free_bytes_checked,
            "disk_reserve_bytes": DISK_RESERVE_BYTES,
            "observed_staging_bytes_peak": self.observed_staging_bytes_peak,
            "observed_staging_files_peak": self.observed_staging_files_peak,
            "snapshot_bytes": self.snapshot_bytes,
            "max_input_bytes": MAX_INPUT_BYTES,
            "max_manifest_bytes": MAX_MANIFEST_BYTES,
            "hard_write_policy": "checked_before_each_write",
        }

    def diagnostics(self) -> dict[str, Any]:
        return {
            "tool_versions": dict(self.tool_versions),
            "commands": list(self.commands),
            "resource": self.resource_diagnostics(),
            "timeout_s": self.timeout_s,
            "elapsed_ms": self.elapsed_ms(),
            "result_json_policy": "strict_finite_no_paths_no_stderr",
        }


class _CommandStream:
    """Cancellable streaming subprocess wrapper with bounded fixed buffers."""

    def __init__(self, ctx: _ExecutionContext, stage: str, program: str, args: list[str]) -> None:
        self.ctx = ctx
        self.stage = stage
        self.program = program
        self.args = args
        self.record = {
            "stage": stage,
            "tool": program,
            "argv": ctx.sanitize_argv([program, *args]),
            "ok": False,
            "returncode": None,
            "elapsed_ms": 0.0,
        }
        self._started = time.perf_counter()
        self._queue: queue.Queue[Any] = queue.Queue(maxsize=STREAM_QUEUE_CHUNKS)
        self._eof_sentinel = object()
        self._stop = threading.Event()
        self._buffer = bytearray()
        self._eof = False
        self._finished = False
        self._stderr = bytearray()
        ctx.check()
        argv = [program, *args]
        try:
            self._proc = subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(ctx.workdir),
            )
        except FileNotFoundError as exc:
            raise AudioDspValidationError(
                "ffmpeg_unavailable", "缺少FFmpeg或FFprobe，无法执行音频处理",
            ) from exc
        except OSError as exc:
            raise AudioDspValidationError(
                "ffmpeg_unavailable", "无法启动FFmpeg或FFprobe",
            ) from exc
        self._stdout_thread = threading.Thread(target=self._read_stdout, daemon=True)
        self._stderr_thread = threading.Thread(target=self._read_stderr, daemon=True)
        self._stdout_thread.start()
        self._stderr_thread.start()

    def __enter__(self) -> "_CommandStream":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.close()
        return False

    def _safe_put(self, item: Any) -> None:
        while not self._stop.is_set():
            try:
                self._queue.put(item, timeout=0.05)
                return
            except queue.Full:
                continue

    def _read_stdout(self) -> None:
        try:
            assert self._proc.stdout is not None
            while not self._stop.is_set():
                chunk = self._proc.stdout.read(STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                self._safe_put(chunk)
        except Exception:
            pass
        finally:
            self._safe_put(self._eof_sentinel)

    def _read_stderr(self) -> None:
        try:
            assert self._proc.stderr is not None
            while True:
                chunk = self._proc.stderr.read(4096)
                if not chunk:
                    break
                self._stderr.extend(chunk)
                if len(self._stderr) > MAX_STDERR_CAPTURE_BYTES:
                    del self._stderr[:-MAX_STDERR_CAPTURE_BYTES]
        except Exception:
            pass

    def read(self, byte_count: int) -> bytes:
        while len(self._buffer) < byte_count and not self._eof:
            self.ctx.check()
            try:
                item = self._queue.get(timeout=0.05)
            except queue.Empty:
                continue
            if item is self._eof_sentinel:
                self._eof = True
                break
            self._buffer.extend(item)
        take = min(byte_count, len(self._buffer))
        if take == 0:
            if self._eof and not self._finished:
                self._finish()
            return b""
        data = bytes(self._buffer[:take])
        del self._buffer[:take]
        return data

    def _finish(self) -> None:
        if self._finished:
            return
        while True:
            self.ctx.check()
            try:
                self._proc.wait(timeout=0.05)
                break
            except subprocess.TimeoutExpired:
                continue
        self._finished = True
        self._stdout_thread.join(timeout=1.0)
        self._stderr_thread.join(timeout=1.0)
        for handle in (self._proc.stdout, self._proc.stderr):
            if handle is not None:
                handle.close()
        elapsed = round((time.perf_counter() - self._started) * 1000.0, 3)
        self.record["returncode"] = self._proc.returncode
        self.record["ok"] = self._proc.returncode == 0
        self.record["elapsed_ms"] = elapsed
        self.ctx.commands.append(self.record)
        if self._proc.returncode != 0:
            detail = self._stderr.decode("utf-8", "replace")[-2000:]
            LOGGER.debug("audio_dsp stream %s failed rc=%s: %s", self.stage, self._proc.returncode, detail)
            raise _PipelineFailure(self.stage, detail=detail)

    def close(self) -> None:
        if self._finished:
            return
        self._stop.set()
        try:
            if self._proc.poll() is None:
                self._proc.kill()
            try:
                self._proc.wait(timeout=1.0)
            except Exception:
                pass
        finally:
            self._stdout_thread.join(timeout=0.5)
            self._stderr_thread.join(timeout=0.5)
            for handle in (self._proc.stdout, self._proc.stderr):
                if handle is not None:
                    try:
                        handle.close()
                    except Exception:
                        pass
            self._finished = True
            self.record["returncode"] = self._proc.returncode
            self.record["ok"] = False
            self.record["elapsed_ms"] = round((time.perf_counter() - self._started) * 1000.0, 3)
            self.ctx.commands.append(self.record)


# ---------------------------------------------------------------------------
# Argument validation / paths
# ---------------------------------------------------------------------------


def _ordinary_path(raw: Any) -> Path:
    """Unify ordinary/extended Windows spellings before any side effects."""
    text = os.fspath(raw)
    if os.name == "nt":
        if text.startswith("\\\\?\\UNC\\"):
            text = "\\\\" + text[8:]
        elif text.startswith("\\\\?\\"):
            text = text[4:]
        if text.startswith(("\\\\.\\", "\\??\\")):
            raise AudioDspValidationError("invalid_output_path", "不支持设备命名空间路径")
        candidate = Path(text)
        if any(part.endswith((" ", ".")) and part not in (".", "..") for part in candidate.parts[1:]):
            raise AudioDspValidationError("invalid_output_path", "不支持有歧义的Windows路径")
    return Path(text)


def _same_path(left: Path, right: Path) -> bool:
    if os.path.normcase(str(left)) == os.path.normcase(str(right)):
        return True
    try:
        return os.path.samefile(left, right)
    except FileNotFoundError:
        return False
    except OSError as exc:
        # Cannot prove disjointness: do not publish under ambiguous identities.
        raise AudioDspValidationError("output_namespace_collision", "无法安全核对音频路径身份") from exc


@dataclass(frozen=True, slots=True)
class _PathPlan:
    reference: Path
    versions: Path


def _path_plan(source: Path, workdir: Path, pcm: Path, aac: Path) -> _PathPlan:
    reference = pcm.with_name(pcm.name + ".pair.json")
    reference = _validate_output_target(reference, workdir, source, reference.name)
    paths = (source, pcm, aac, reference)
    for index, left in enumerate(paths):
        if any(_same_path(left, right) for right in paths[index + 1:]):
            raise AudioDspValidationError("output_namespace_collision", "输入、逻辑输出和版本引用路径存在别名冲突")
    for path in (pcm, aac, reference):
        parts = path.relative_to(workdir).parts
        if any(part.casefold() == VERSION_DIRECTORY or
               part.casefold().startswith((STAGING_PREFIX, ".audio-ref-")) for part in parts):
            raise AudioDspValidationError("output_namespace_collision", "逻辑输出不能占用DSP私有版本或暂存命名空间")
    try:
        source_parts = source.relative_to(workdir).parts
    except ValueError:
        source_parts = ()
    if any(part.casefold().startswith((STAGING_PREFIX, ".audio-ref-")) for part in source_parts):
        raise AudioDspValidationError("output_namespace_collision", "输入不能占用活动DSP暂存命名空间")
    if reference.exists():
        try:
            _load_pair_reference(reference)
        except (OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
            raise AudioDspValidationError("output_namespace_collision", "已有引用路径包含未知或无效内容，拒绝接管") from exc
    versions = pcm.parent / VERSION_DIRECTORY
    if versions.is_symlink() or (versions.exists() and
                                 (not versions.is_dir() or versions.resolve() != versions.absolute())):
        raise AudioDspValidationError("output_namespace_collision", "版本命名空间已被未知文件或别名占用")
    # Sources in old immutable versions are deliberately allowed, read-only.
    # There is no filesystem guard path: .audio.lock is ordinary user content.
    return _PathPlan(reference, versions)


def _validate_input_path(raw: Any) -> Path:
    if isinstance(raw, bool) or not isinstance(raw, (str, os.PathLike)):
        raise AudioDspValidationError("invalid_argument", "输入音频路径无效")
    try:
        path = _ordinary_path(raw)
    except (TypeError, ValueError) as exc:
        raise AudioDspValidationError("invalid_argument", "输入音频路径无效") from exc
    if not path.exists() or not path.is_file():
        raise AudioDspValidationError("input_not_found", "输入音频不存在或不是文件")
    return path.resolve()


def _validate_workdir(raw: Any) -> Path:
    if isinstance(raw, bool) or not isinstance(raw, (str, os.PathLike)):
        raise AudioDspValidationError("invalid_workdir", "工作目录路径无效")
    try:
        path = _ordinary_path(raw)
    except (TypeError, ValueError) as exc:
        raise AudioDspValidationError("invalid_workdir", "工作目录路径无效") from exc
    if not path.exists() or not path.is_dir():
        raise AudioDspValidationError("invalid_workdir", "工作目录不存在或不是目录")
    return path.resolve()


def _validate_output_target(
    raw: Any, workdir: Path, input_path: Path, default_name: str,
) -> Path:
    if raw is None:
        candidate = workdir / default_name
    else:
        if isinstance(raw, bool) or not isinstance(raw, (str, os.PathLike)):
            raise AudioDspValidationError("invalid_output_path", "输出路径无效")
        try:
            candidate = _ordinary_path(raw)
        except (TypeError, ValueError) as exc:
            raise AudioDspValidationError("invalid_output_path", "输出路径无效") from exc
    if candidate.is_symlink():
        raise AudioDspValidationError("invalid_output_path", "输出路径不能是符号链接")
    resolved = candidate.resolve()
    try:
        resolved.relative_to(workdir)
    except ValueError as exc:
        raise AudioDspValidationError(
            "invalid_output_path", "输出路径必须位于调用者隔离工作目录内",
        ) from exc
    parent = resolved.parent
    if not parent.exists() or not parent.is_dir():
        raise AudioDspValidationError("invalid_output_path", "输出父目录不存在或不是目录")
    try:
        parent.resolve().relative_to(workdir)
    except ValueError as exc:
        raise AudioDspValidationError(
            "invalid_output_path", "输出路径必须位于调用者隔离工作目录内",
        ) from exc
    if resolved == input_path:
        raise AudioDspValidationError("invalid_output_path", "输出路径不能覆盖输入音频")
    if resolved.exists() and resolved.is_dir():
        raise AudioDspValidationError("invalid_output_path", "输出路径不能是目录")
    return resolved


def _validate_expected_samples(value: Any) -> int | None:
    if value is None:
        return None
    return _strict_int(
        "expected_samples", value, code="invalid_expected_samples",
        minimum=1, maximum=MAX_NORMALIZATION_SAMPLES,
    )


def _validate_timeout(value: Any) -> float:
    return _finite_number(
        "timeout_s", value, code="invalid_timeout",
        minimum=0.0, maximum=MAX_TIMEOUT_S, exclusive_minimum=True,
    )


def _validate_quota(value: Any) -> int:
    return _strict_int(
        "quota_bytes", value, code="invalid_quota", minimum=1, maximum=MAX_QUOTA_BYTES,
    )


def _validate_cancel_event(value: Any) -> Any:
    if value is None:
        return None
    if not callable(getattr(value, "is_set", None)):
        raise AudioDspValidationError("invalid_cancel_event", "cancel_event必须提供is_set()方法")
    return value


# ---------------------------------------------------------------------------
# FFmpeg command builders and independent measurement helpers
# ---------------------------------------------------------------------------


def _input_demux_args(input_path: Path) -> list[str]:
    head = b""
    try:
        with input_path.open("rb") as handle:
            head = handle.read(12)
    except OSError:
        head = b""
    if (
        (len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE")
        or input_path.suffix.lower() == ".wav"
    ):
        return ["-f", "wav"]
    return []


def _canonical_filters(channels: int) -> str:
    if channels == 1:
        pan = "pan=stereo|c0=c0|c1=c0"
    elif channels == 2:
        pan = "pan=stereo|c0=c0|c1=c1"
    else:
        raise AudioDspValidationError("unsupported_audio_format", "仅支持单声道或双声道音频输入")
    return f"{pan},aresample={SAMPLE_RATE},aformat=sample_fmts=flt:channel_layouts=stereo"


def _attempt_filter(
    channels: int,
    mode: str,
    gain_db: float | None,
    ceiling_db: float | None,
) -> str:
    base = _canonical_filters(channels)
    if mode == "bypass":
        return base
    if gain_db is None or not math.isfinite(gain_db):
        raise _PipelineFailure("invalid_render_gain")
    factor = 10.0 ** (gain_db / 20.0)
    if mode == "linear_gain":
        return f"{base},volume={factor:.12f},pan=stereo|c0=c0|c1=c1"
    if mode == "bounded_dynamic_crest":
        if ceiling_db is None or not math.isfinite(ceiling_db):
            raise _PipelineFailure("invalid_render_ceiling")
        ceiling_linear = 10.0 ** (ceiling_db / 20.0)
        return (
            f"{base},volume={factor:.12f},"
            f"alimiter=limit={ceiling_linear:.12f}:attack={LIMITER_ATTACK_MS:.1f}:"
            f"release={LIMITER_RELEASE_MS:.1f}:level={LIMITER_LEVEL}:"
            f"latency={LIMITER_LATENCY}:asc={LIMITER_ASC},"
            "pan=stereo|c0=c0|c1=c1"
        )
    raise _PipelineFailure("invalid_render_mode")


def _scan_raw_args(prefix: list[str], path: Path, filters: str) -> list[str]:
    return [
        "-hide_banner", "-nostdin", "-y", "-v", "error", "-xerror",
        *prefix, "-i", str(path), "-map", "0:a:0", "-vn", "-sn", "-dn",
        "-af", filters, "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS),
        "-c:a", "pcm_f32le", "-f", "f32le", "pipe:1",
    ]


def _scan_input_args(input_path: Path, channels: int, demux_args: list[str]) -> list[str]:
    return _scan_raw_args(demux_args, input_path, _canonical_filters(channels))


def _scan_rendered_args(pcm_path: Path) -> list[str]:
    return _scan_raw_args(["-f", "wav"], pcm_path, "pan=stereo|c0=c0|c1=c1")


def _scan_aac_args(aac_path: Path) -> list[str]:
    return _scan_raw_args(["-f", "mov"], aac_path, "pan=stereo|c0=c0|c1=c1")


def _loudnorm_expression() -> str:
    return (
        f"loudnorm=I={TARGET_I_LUFS:g}:TP={TARGET_TP_DBTP:g}:"
        f"LRA={TARGET_LRA_LU:g}:print_format=json"
    )


def _measure_r128(
    ctx: _ExecutionContext,
    path: Path,
    *,
    stage: str,
    kind: Literal["source", "pcm", "aac"],
    channels: int | None = None,
    demux_args: list[str] | None = None,
) -> dict[str, Any]:
    expression = _loudnorm_expression()
    if kind == "pcm":
        prefix = ["-f", "wav"]
        filters = expression
    elif kind == "aac":
        prefix = ["-f", "mov"]
        filters = f"pan=stereo|c0=c0|c1=c1,{expression}"
    else:
        if channels not in (1, 2):
            raise _PipelineFailure("invalid_measure_channels")
        prefix = list(demux_args or [])
        filters = f"{_canonical_filters(channels)},{expression}"
    args = [
        "-hide_banner", "-nostdin", "-y", "-v", "info", "-xerror",
        *prefix, "-i", str(path), "-map", "0:a:0", "-vn", "-sn", "-dn",
        "-af", filters, "-f", "null", "-",
    ]
    result = ctx.run_tool(stage, "ffmpeg", args)
    text = result.stderr.decode("utf-8", "replace")
    blocks = re.findall(r'\{\s*"input_i".*?\}', text, re.S)
    if not blocks:
        raise _PipelineFailure(stage, detail="loudnorm measurement JSON missing")
    try:
        parsed = json.loads(blocks[-1])
    except (TypeError, ValueError) as exc:
        raise _PipelineFailure(stage, detail="loudnorm measurement JSON invalid") from exc
    if not isinstance(parsed, dict):
        raise _PipelineFailure(stage, detail="loudnorm measurement JSON not object")
    return parsed


def _probe_input(
    ctx: _ExecutionContext, input_path: Path, demux_args: list[str],
) -> tuple[dict[str, Any], int, int]:
    args = [
        "-hide_banner", "-v", "error", *demux_args,
        "-show_entries",
        "stream=index,codec_type,codec_name,sample_rate,channels,channel_layout,duration:"
        "format=format_name,duration",
        "-of", "json", str(input_path),
    ]
    result = ctx.run_tool("probe_input", "ffprobe", args)
    try:
        data = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _PipelineFailure("probe_input", detail="ffprobe JSON invalid") from exc
    if not isinstance(data, dict):
        raise _PipelineFailure("probe_input", detail="ffprobe JSON not object")
    streams = data.get("streams")
    if not isinstance(streams, list):
        raise _PipelineFailure("probe_input", detail="ffprobe streams missing")
    audio = next(
        (stream for stream in streams if isinstance(stream, dict) and stream.get("codec_type") == "audio"),
        None,
    )
    if audio is None:
        raise _PipelineFailure("probe_input", detail="no audio stream")
    try:
        channels = int(audio.get("channels"))
        sample_rate = int(audio.get("sample_rate"))
    except (TypeError, ValueError) as exc:
        raise _PipelineFailure("probe_input", detail="audio stream metadata invalid") from exc
    if channels not in (1, 2) or sample_rate <= 0:
        raise AudioDspValidationError("unsupported_audio_format", "仅支持单声道或双声道音频输入")
    fmt = data.get("format") if isinstance(data.get("format"), dict) else {}
    probe = {
        "audio": {
            "codec_name": audio.get("codec_name") if isinstance(audio.get("codec_name"), str) else None,
            "sample_rate": sample_rate,
            "channels": channels,
            "channel_layout": (
                audio.get("channel_layout") if isinstance(audio.get("channel_layout"), str) else None
            ),
            "duration": _parse_finite(audio.get("duration")),
        },
        "format": {
            "format_name": fmt.get("format_name") if isinstance(fmt.get("format_name"), str) else None,
            "duration": _parse_finite(fmt.get("duration")),
        },
    }
    return probe, channels, sample_rate


def _probe_aac(
    ctx: _ExecutionContext, aac_path: Path, expected_samples: int,
) -> tuple[dict[str, Any], dict[str, bool]]:
    args = [
        "-hide_banner", "-v", "error", "-f", "mov",
        "-show_entries",
        "stream=index,codec_type,codec_name,sample_rate,channels,channel_layout,duration:"
        "format=format_name,duration",
        "-of", "json", str(aac_path),
    ]
    result = ctx.run_tool("probe_aac", "ffprobe", args)
    try:
        data = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _PipelineFailure("probe_aac", detail="ffprobe JSON invalid") from exc
    if not isinstance(data, dict):
        raise _PipelineFailure("probe_aac", detail="ffprobe JSON not object")
    streams = data.get("streams")
    if not isinstance(streams, list):
        raise _PipelineFailure("probe_aac", detail="ffprobe streams missing")
    audio = next(
        (stream for stream in streams if isinstance(stream, dict) and stream.get("codec_type") == "audio"),
        None,
    )
    if audio is None:
        raise _PipelineFailure("probe_aac", detail="no audio stream")
    fmt = data.get("format") if isinstance(data.get("format"), dict) else {}
    codec_name = audio.get("codec_name") if isinstance(audio.get("codec_name"), str) else None
    try:
        sample_rate = int(audio.get("sample_rate"))
    except (TypeError, ValueError):
        sample_rate = None
    try:
        channels = int(audio.get("channels"))
    except (TypeError, ValueError):
        channels = None
    duration = _parse_finite(fmt.get("duration"))
    expected_duration = expected_samples / float(SAMPLE_RATE)
    checks = {
        "codec_ok": codec_name == "aac",
        "sample_rate_ok": sample_rate == SAMPLE_RATE,
        "channels_ok": channels == CHANNELS,
        "duration_ok": duration is not None and abs(duration - expected_duration) <= 0.002,
    }
    checks["aac_probe_ok"] = all(checks.values())
    probe = {
        "audio": {
            "codec_name": codec_name,
            "sample_rate": sample_rate,
            "channels": channels,
            "channel_layout": (
                audio.get("channel_layout") if isinstance(audio.get("channel_layout"), str) else None
            ),
            "duration": _parse_finite(audio.get("duration")),
        },
        "format": {
            "format_name": fmt.get("format_name") if isinstance(fmt.get("format_name"), str) else None,
            "duration": duration,
        },
        "checks": checks,
    }
    return probe, checks


def _render_attempt(
    ctx: _ExecutionContext,
    input_path: Path,
    channels: int,
    demux_args: list[str],
    output_pcm: Path,
    mode: str,
    gain_db: float | None,
    ceiling_db: float | None,
    stage: str,
) -> str:
    filters = _attempt_filter(channels, mode, gain_db, ceiling_db)
    args = [
        "-hide_banner", "-nostdin", "-y", "-v", "error", "-xerror",
        *demux_args, "-i", str(input_path), "-map", "0:a:0", "-vn", "-sn", "-dn",
        "-af", filters, "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS),
        "-map_metadata", "-1", "-c:a", "pcm_f32le", "-f", "wav", "pipe:1",
    ]
    assert ctx.expected_samples is not None
    ctx.media_sink = (stage, output_pcm, 128 + ctx.expected_samples * PCM_FRAME_BYTES)
    try:
        ctx.run_tool(stage, "ffmpeg", args)
    finally:
        ctx.media_sink = None
    # FFmpeg cannot seek pipe:1: finalize RIFF/data/fact lengths ourselves,
    # through the same checked writer, before any strict (-xerror) re-read.
    with output_pcm.open("r+b", buffering=0) as handle:
        head = handle.read(128)
        size = os.fstat(handle.fileno()).st_size
        if head[:4] != b"RIFF" or head[8:12] != b"WAVE":
            raise _PipelineFailure("pcm_wave_header")
        offset = 12
        while offset + 8 <= len(head):
            kind = head[offset:offset + 4]
            chunk_size = struct.unpack_from("<I", head, offset + 4)[0]
            if kind == b"data":
                if size - offset - 8 != ctx.expected_samples * PCM_FRAME_BYTES:
                    raise _PipelineFailure("pcm_sample_count_mismatch")
                handle.seek(offset + 4)
                _write_checked(ctx, handle, struct.pack("<I", size - offset - 8), size)
                break
            if kind == b"fact" and chunk_size >= 4:
                handle.seek(offset + 8)
                _write_checked(ctx, handle, struct.pack("<I", ctx.expected_samples), size)
            offset += 8 + chunk_size + (chunk_size & 1)
        else:
            raise _PipelineFailure("pcm_wave_header")
        handle.seek(4)
        _write_checked(ctx, handle, struct.pack("<I", size - 8), size)
    return filters


def _encode_aac(ctx: _ExecutionContext, pcm_path: Path, aac_path: Path) -> None:
    from server.audio_dsp_mux import package_aac

    assert ctx.expected_samples is not None
    args = [
        "-hide_banner", "-nostdin", "-y", "-v", "error", "-xerror",
        "-f", "wav", "-i", str(pcm_path), "-map", "0:a:0", "-vn", "-sn", "-dn",
        "-c:a", "aac", "-b:a", AAC_BITRATE, "-ar", str(SAMPLE_RATE), "-ac", str(CHANNELS),
        "-map_metadata", "-1", "-profile:a", "aac_low", "-f", "adts", "pipe:1",
    ]
    cap = max(4096, math.ceil(0.75 * ctx.expected_samples)) + 65536
    try:
        with ctx.open_stream("encode_aac", "ffmpeg", args) as stream, aac_path.open("wb", buffering=0) as handle:
            package_aac(stream, handle, ctx.expected_samples,
                        lambda f, data: _write_checked(ctx, f, data, cap))
    except ValueError as exc:
        raise _PipelineFailure("aac_packaging", detail="invalid bounded AAC packets") from exc


def _hash_file_streaming(ctx: _ExecutionContext, path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as handle:
            while True:
                ctx.check()
                chunk = handle.read(FILE_HASH_CHUNK_BYTES)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError as exc:
        raise _PipelineFailure("hash_file", detail="file hash failed") from exc
    return digest.hexdigest()


def _directory_size(workdir: Path) -> int:
    total = 0
    for root, _dirs, files in os.walk(workdir):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                continue
    return total


def _disk_free_bytes(path: Path) -> int:
    return int(shutil.disk_usage(path).free)


def _track_staging(
    ctx: _ExecutionContext,
    staging: Path,
    workdir: Path,
    existing_bytes_before: int,
    quota_bytes: int,
) -> int:
    files = [path for path in staging.rglob("*") if path.is_file()]
    total = 0
    for path in files:
        try:
            total += path.stat().st_size
        except OSError as exc:
            raise _PipelineFailure("staging_stat", detail="cannot stat staging file") from exc
    ctx.observed_staging_files_peak = max(ctx.observed_staging_files_peak, len(files))
    ctx.observed_staging_bytes_peak = max(ctx.observed_staging_bytes_peak, total)
    if len(files) > 3:
        raise _PipelineFailure("work_files_exceeded")
    if existing_bytes_before + total > quota_bytes:
        raise AudioDspResourceError(
            "workdir_quota_exceeded", "工作目录配额不足，已中止归一化",
        )
    return total


def _write_checked(ctx: _ExecutionContext, handle: Any, data: bytes, cap: int) -> None:
    """Only disk writer: reject BEFORE extending any file."""
    ctx.check()
    size = os.fstat(handle.fileno()).st_size
    end = handle.tell() + len(data)
    if end > cap:
        raise AudioDspResourceError("output_size_limit", "音频输出超过已验证内容的硬上限")
    growth = max(0, end - size)
    if ctx.quota_bytes is not None and _directory_size(ctx.workdir) + growth > ctx.quota_bytes:
        raise AudioDspResourceError("workdir_quota_exceeded", "工作目录配额不足，未写入超额内容")
    if _disk_free_bytes(ctx.workdir) < growth + DISK_RESERVE_BYTES:
        raise AudioDspResourceError("insufficient_disk_space", "磁盘剩余空间不足，已停止写入")
    try:
        written = handle.write(data)
        if written != len(data):
            raise OSError("short write")
    except OSError as exc:
        raise AudioDspResourceError("write_failed", "无法写入私有音频工作文件") from exc
    if ctx.staging is not None and ctx.quota_bytes is not None:
        _track_staging(ctx, ctx.staging, ctx.workdir, 0, ctx.quota_bytes)


def _fingerprint(stat: os.stat_result) -> tuple[int, ...]:
    # Python/Windows stat and fstat disagree about ctime (creation vs change).
    # Use file identity, size and nanosecond mtime AND the full bounded SHA below.
    return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)


def _source_changed() -> AudioDspValidationError:
    return AudioDspValidationError("input_changed", "输入音频在处理期间发生变化，未发布输出")


def _freeze_source(ctx: _ExecutionContext, destination: Path, size: int) -> str:
    digest = hashlib.sha256()
    try:
        with ctx.input_path.open("rb") as source, destination.open("xb", buffering=0) as target:
            fingerprint = _fingerprint(os.fstat(source.fileno()))
            if fingerprint != _fingerprint(ctx.input_path.stat()) or fingerprint[2] != size:
                raise _source_changed()
            copied = 0
            while chunk := source.read(min(FILE_HASH_CHUNK_BYTES, size - copied + 1)):
                if copied + len(chunk) > size:
                    raise _source_changed()
                _write_checked(ctx, target, chunk, size)
                copied += len(chunk)
                digest.update(chunk)
            if copied != size or _fingerprint(os.fstat(source.fileno())) != fingerprint:
                raise _source_changed()
            if _fingerprint(ctx.input_path.stat()) != fingerprint:
                raise _source_changed()
        ctx.source_fingerprint = fingerprint
        ctx.source_sha256 = digest.hexdigest()
        ctx.snapshot_bytes = size
        ctx.snapshot_path = destination
        _verify_source(ctx)
        return digest.hexdigest()
    except OSError as exc:
        raise AudioDspValidationError("media_unreadable", "无法安全冻结输入音频") from exc


def _verify_source(ctx: _ExecutionContext) -> None:
    """Identity and bounded full digest recheck; only the snapshot is processed."""
    digest = hashlib.sha256()
    try:
        with ctx.input_path.open("rb") as source:
            if _fingerprint(os.fstat(source.fileno())) != ctx.source_fingerprint:
                raise _source_changed()
            if _fingerprint(ctx.input_path.stat()) != ctx.source_fingerprint:
                raise _source_changed()
            count = 0
            assert ctx.source_fingerprint is not None
            size = ctx.source_fingerprint[2]
            while chunk := source.read(min(FILE_HASH_CHUNK_BYTES, size - count + 1)):
                ctx.check()
                count += len(chunk)
                if count > size:
                    raise _source_changed()
                digest.update(chunk)
            if count != size or digest.hexdigest() != ctx.source_sha256:
                raise _source_changed()
            if (_fingerprint(os.fstat(source.fileno())) != ctx.source_fingerprint
                    or _fingerprint(ctx.input_path.stat()) != ctx.source_fingerprint):
                raise _source_changed()
    except OSError as exc:
        raise _source_changed() from exc


@contextmanager
def _workdir_guard(workdir: Path):
    """Own only kernel handles, NEVER open/adopt/delete a disk lock filename."""
    info = workdir.stat()
    key = (info.st_dev, info.st_ino)
    with _ACTIVE_WORKDIRS_LOCK:
        if key in _ACTIVE_WORKDIRS:
            raise AudioDspResourceError("workdir_busy", "隔离音频工作目录正被使用")
        _ACTIVE_WORKDIRS.add(key)
    try:
        if os.name == "nt":
            import ctypes
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
            kernel.CreateMutexW.restype = ctypes.c_void_p
            kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            kernel.ReleaseMutex.argtypes = [ctypes.c_void_p]
            kernel.CloseHandle.argtypes = [ctypes.c_void_p]
            name = "Local\\AIclip-DSP-Directory-" + hashlib.sha256(repr(key).encode("ascii")).hexdigest()
            handle = kernel.CreateMutexW(None, False, name)
            if not handle:
                raise AudioDspResourceError("workdir_lock_failed", "无法锁定隔离音频工作目录")
            acquired = False
            try:
                acquired = kernel.WaitForSingleObject(handle, 0) in (0, 0x80)
                if not acquired:
                    raise AudioDspResourceError("workdir_busy", "隔离音频工作目录正被使用")
                yield
            finally:
                if acquired:
                    kernel.ReleaseMutex(handle)
                kernel.CloseHandle(handle)
        else:
            import fcntl
            fd = os.open(workdir, os.O_RDONLY)
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError as exc:
                    raise AudioDspResourceError("workdir_busy", "隔离音频工作目录正被使用") from exc
                yield
            finally:
                os.close(fd)
    finally:
        with _ACTIVE_WORKDIRS_LOCK:
            _ACTIVE_WORKDIRS.discard(key)


# ---------------------------------------------------------------------------
# Streaming PCM scans and pair comparisons
# ---------------------------------------------------------------------------


def _new_stats_acc() -> dict[str, Any]:
    return {
        "samples": 0,
        "peak": 0.0,
        "sum_sq": 0.0,
        "left_peak": 0.0,
        "right_peak": 0.0,
        "left_sum_sq": 0.0,
        "right_sum_sq": 0.0,
        "block_energy": 0.0,
        "block_frames": 0,
        "prev_block_energy": None,
        "min_rms": None,
        "window_count": 0,
        "silence_windows": 0,
    }


def _scan_pcm_stream(
    ctx: _ExecutionContext,
    stage: str,
    args: list[str],
) -> dict[str, Any]:
    digest = hashlib.sha256()
    acc = _new_stats_acc()
    with ctx.open_stream(stage, "ffmpeg", args) as stream:
        while True:
            ctx.check()
            raw = stream.read(COMPARE_CHUNK_FRAMES * PCM_FRAME_BYTES)
            if not raw:
                break
            if len(raw) % PCM_FRAME_BYTES:
                raise _PipelineFailure(stage, detail="odd raw PCM frame bytes")
            limit = ctx.scan_limit if stage == "scan_input_canonical" else (ctx.expected_samples or MAX_NORMALIZATION_SAMPLES) + 2048
            if acc["samples"] + len(raw) // PCM_FRAME_BYTES > limit:
                if stage == "scan_input_canonical":
                    code = "input_too_long" if limit == MAX_NORMALIZATION_SAMPLES else "input_sample_count_mismatch"
                    raise AudioDspValidationError(code, "输入音频解码样本超过允许上限")
                raise _PipelineFailure("decoded_sample_limit")
            digest.update(raw)
            values = array.array("f")
            values.frombytes(raw)
            if sys.byteorder != "little":
                values.byteswap()
            samples = acc["samples"]
            peak = acc["peak"]
            sum_sq = acc["sum_sq"]
            left_peak = acc["left_peak"]
            right_peak = acc["right_peak"]
            left_sum_sq = acc["left_sum_sq"]
            right_sum_sq = acc["right_sum_sq"]
            block_energy = acc["block_energy"]
            block_frames = acc["block_frames"]
            prev_block_energy = acc["prev_block_energy"]
            min_rms = acc["min_rms"]
            window_count = acc["window_count"]
            silence_windows = acc["silence_windows"]
            for index in range(0, len(values), 2):
                left = values[index]
                right = values[index + 1]
                if not math.isfinite(left) or not math.isfinite(right):
                    raise _PipelineFailure(stage, detail="non-finite PCM sample")
                samples += 1
                abs_left = abs(left)
                abs_right = abs(right)
                if abs_left > left_peak:
                    left_peak = abs_left
                if abs_right > right_peak:
                    right_peak = abs_right
                frame_peak = abs_left if abs_left >= abs_right else abs_right
                if frame_peak > peak:
                    peak = frame_peak
                left_sq = left * left
                right_sq = right * right
                left_sum_sq += left_sq
                right_sum_sq += right_sq
                energy = 0.5 * (left_sq + right_sq)
                sum_sq += energy
                block_energy += energy
                block_frames += 1
                if block_frames == HOP_5MS_FRAMES:
                    if prev_block_energy is not None:
                        rms_value = math.sqrt(
                            max(0.0, (prev_block_energy + block_energy) / (2.0 * HOP_5MS_FRAMES))
                        )
                        window_count += 1
                        if rms_value <= 1e-4:
                            silence_windows += 1
                        if min_rms is None or rms_value < min_rms:
                            min_rms = rms_value
                    prev_block_energy = block_energy
                    block_energy = 0.0
                    block_frames = 0
            acc.update(
                samples=samples, peak=peak, sum_sq=sum_sq, left_peak=left_peak,
                right_peak=right_peak, left_sum_sq=left_sum_sq,
                right_sum_sq=right_sum_sq, block_energy=block_energy,
                block_frames=block_frames, prev_block_energy=prev_block_energy,
                min_rms=min_rms, window_count=window_count,
                silence_windows=silence_windows,
            )
    samples = acc["samples"]
    if samples <= 0:
        return {
            "samples": 0, "peak": 0.0, "rms": 0.0, "crest_db": None,
            "left_peak": 0.0, "right_peak": 0.0, "left_rms": 0.0, "right_rms": 0.0,
            "min_10ms_rms": None, "digital_silence_10ms_windows": 0,
            "total_10ms_windows": 0, "non_finite_samples": 0,
            "stream_sha256": digest.hexdigest(),
        }
    rms = math.sqrt(acc["sum_sq"] / samples)
    left_rms = math.sqrt(acc["left_sum_sq"] / samples)
    right_rms = math.sqrt(acc["right_sum_sq"] / samples)
    crest_db = _db_amp(acc["peak"] / rms) if acc["peak"] > 0 and rms > 0 else None
    return {
        "samples": samples,
        "peak": _round(acc["peak"], 9),
        "rms": _round(rms, 9),
        "crest_db": crest_db,
        "left_peak": _round(acc["left_peak"], 9),
        "right_peak": _round(acc["right_peak"], 9),
        "left_rms": _round(left_rms, 9),
        "right_rms": _round(right_rms, 9),
        "min_10ms_rms": _round(acc["min_rms"], 9),
        "digital_silence_10ms_windows": acc["silence_windows"],
        "total_10ms_windows": acc["window_count"],
        "non_finite_samples": 0,
        "stream_sha256": digest.hexdigest(),
    }


def _compare_linear(
    ctx: _ExecutionContext,
    input_path: Path,
    channels: int,
    demux_args: list[str],
    pcm_path: Path,
    gain_db: float,
    expected_samples: int,
) -> dict[str, Any]:
    factor = 10.0 ** (gain_db / 20.0)
    max_error = 0.0
    frames = 0
    with ctx.open_stream("compare_linear_input", "ffmpeg", _scan_input_args(input_path, channels, demux_args)) as in_stream, \
            ctx.open_stream("compare_linear_output", "ffmpeg", _scan_rendered_args(pcm_path)) as out_stream:
        while True:
            ctx.check()
            chunk_bytes = COMPARE_CHUNK_FRAMES * PCM_FRAME_BYTES
            raw_in = in_stream.read(chunk_bytes)
            raw_out = out_stream.read(chunk_bytes)
            if not raw_in and not raw_out:
                break
            if len(raw_in) != len(raw_out) or len(raw_in) % PCM_FRAME_BYTES:
                raise _PipelineFailure("compare_linear", detail="stream length mismatch")
            in_values = array.array("f")
            out_values = array.array("f")
            in_values.frombytes(raw_in)
            out_values.frombytes(raw_out)
            if sys.byteorder != "little":
                in_values.byteswap()
                out_values.byteswap()
            for index in range(0, len(in_values), 2):
                in_l = in_values[index]
                in_r = in_values[index + 1]
                out_l = out_values[index]
                out_r = out_values[index + 1]
                if not all(math.isfinite(v) for v in (in_l, in_r, out_l, out_r)):
                    raise _PipelineFailure("compare_linear", detail="non-finite PCM sample")
                error = max(
                    abs(out_l - in_l * factor),
                    abs(out_r - in_r * factor),
                )
                if error > max_error:
                    max_error = error
            frames += len(in_values) // 2
    if frames != expected_samples:
        raise _PipelineFailure("compare_linear", detail="compared sample count mismatch")
    return {
        "linear_max_abs_error": _round(max_error, 12),
        "linear_samples_compared": frames,
        "linear_within_tolerance": bool(max_error <= LINEAR_VERIFY_MAX_ABS_ERROR),
        "linear_tolerance": LINEAR_VERIFY_MAX_ABS_ERROR,
        "uniform_gain_db": _round(gain_db),
    }


def _compare_dynamic(
    ctx: _ExecutionContext,
    input_path: Path,
    channels: int,
    demux_args: list[str],
    pcm_path: Path,
    gain_db: float,
    expected_samples: int,
    *,
    input_stats: dict[str, Any],
    output_stats: dict[str, Any],
    input_measurement: dict[str, Any],
    output_measurement: dict[str, Any],
) -> dict[str, Any]:
    factor = 10.0 ** (gain_db / 20.0)
    max_reduction = 0.0
    reduced_samples = 0
    total_samples = 0
    limited_blocks = 0
    block_index: int | None = None
    block_reduced = False
    frames = 0
    with ctx.open_stream("compare_dynamic_input", "ffmpeg", _scan_input_args(input_path, channels, demux_args)) as in_stream, \
            ctx.open_stream("compare_dynamic_output", "ffmpeg", _scan_rendered_args(pcm_path)) as out_stream:
        while True:
            ctx.check()
            chunk_bytes = COMPARE_CHUNK_FRAMES * PCM_FRAME_BYTES
            raw_in = in_stream.read(chunk_bytes)
            raw_out = out_stream.read(chunk_bytes)
            if not raw_in and not raw_out:
                break
            if len(raw_in) != len(raw_out) or len(raw_in) % PCM_FRAME_BYTES:
                raise _PipelineFailure("compare_dynamic", detail="stream length mismatch")
            in_values = array.array("f")
            out_values = array.array("f")
            in_values.frombytes(raw_in)
            out_values.frombytes(raw_out)
            if sys.byteorder != "little":
                in_values.byteswap()
                out_values.byteswap()
            for index in range(0, len(in_values), 2):
                frame_index = frames + (index // 2)
                current_block = frame_index // MIN_10MS_WINDOW_FRAMES
                if block_index is None:
                    block_index = current_block
                elif current_block != block_index:
                    if block_reduced:
                        limited_blocks += 1
                    block_index = current_block
                    block_reduced = False
                in_l = in_values[index]
                in_r = in_values[index + 1]
                out_l = out_values[index]
                out_r = out_values[index + 1]
                if not all(math.isfinite(v) for v in (in_l, in_r, out_l, out_r)):
                    raise _PipelineFailure("compare_dynamic", detail="non-finite PCM sample")
                for ideal, actual in ((in_l * factor, out_l), (in_r * factor, out_r)):
                    total_samples += 1
                    ideal_abs = abs(ideal)
                    if ideal_abs <= 1e-9:
                        continue
                    actual_abs = abs(actual)
                    if actual_abs <= 1e-12:
                        reduction = 120.0
                    else:
                        reduction = 20.0 * math.log10(ideal_abs / actual_abs)
                    if reduction > 0.05:
                        reduced_samples += 1
                        block_reduced = True
                        capped = min(reduction, 120.0)
                        if capped > max_reduction:
                            max_reduction = capped
            frames += len(in_values) // 2
    if block_reduced:
        limited_blocks += 1
    if frames != expected_samples:
        raise _PipelineFailure("compare_dynamic", detail="compared sample count mismatch")
    return {
        "cumulative_gain_db": _round(gain_db),
        "input_sample_crest_db": input_stats.get("crest_db"),
        "output_sample_crest_db": output_stats.get("crest_db"),
        "input_rms_dbfs": _db_amp(input_stats.get("rms")),
        "output_rms_dbfs": _db_amp(output_stats.get("rms")),
        "input_peak_dbfs": _db_amp(input_stats.get("peak")),
        "output_peak_dbfs": _db_amp(output_stats.get("peak")),
        "ideal_linear_peak_dbfs": _db_amp(
            None if input_stats.get("peak") is None else input_stats["peak"] * factor
        ),
        "input_lra_raw_lu": input_measurement.get("input_lra"),
        "output_lra_raw_lu": output_measurement.get("input_lra"),
        "max_sample_reduction_db": _round(max_reduction),
        "samples_reduced_gt_0_05db": reduced_samples,
        "sample_fraction_reduced_gt_0_05db": (
            _round(reduced_samples / total_samples, 9) if total_samples else 0.0
        ),
        "limited_10ms_blocks": limited_blocks,
        "total_10ms_blocks_two_channels": 2 * ((expected_samples + MIN_10MS_WINDOW_FRAMES - 1) // MIN_10MS_WINDOW_FRAMES),
    }


# ---------------------------------------------------------------------------
# Checks, processing report, result assembly and publishing
# ---------------------------------------------------------------------------


def _pcm_checks(measurement: dict[str, Any], sample_count: int, expected_samples: int) -> dict[str, bool]:
    pcm_i = measurement.get("input_i")
    pcm_tp = measurement.get("input_tp")
    checks = {
        "pcm_i_ok": pcm_i is not None and abs(pcm_i - TARGET_I_LUFS) <= PCM_I_TOLERANCE_LU,
        "pcm_tp_ok": pcm_tp is not None and pcm_tp <= PCM_TP_MAX_DBTP,
        "pcm_sample_count_ok": sample_count == expected_samples,
    }
    checks["all_pcm_checks_ok"] = all(checks.values())
    return checks


def _aac_checks(
    measurement: dict[str, Any],
    probe_checks: dict[str, bool],
    decoded_samples: int,
    expected_samples: int,
) -> dict[str, bool]:
    aac_i = measurement.get("input_i")
    aac_tp = measurement.get("input_tp")
    checks = {
        "aac_i_ok": aac_i is not None and abs(aac_i - TARGET_I_LUFS) <= AAC_I_TOLERANCE_LU,
        "aac_tp_ok": aac_tp is not None and aac_tp <= AAC_TP_MAX_DBTP,
        "aac_sample_count_ok": decoded_samples == expected_samples,
        "aac_probe_ok": bool(probe_checks.get("aac_probe_ok")),
    }
    checks["all_target_checks_ok"] = all(checks.values())
    checks["all_aac_checks_ok"] = all(checks.values())
    return checks


def _limiter_dict(ceiling_db: float) -> dict[str, Any]:
    return {
        "type": LIMITER_TYPE,
        "ceiling_dbfs": ceiling_db,
        "ceiling_linear": _round(10.0 ** (ceiling_db / 20.0), 12),
        "attack_ms": LIMITER_ATTACK_MS,
        "release_ms": LIMITER_RELEASE_MS,
        "level": LIMITER_LEVEL,
        "latency": LIMITER_LATENCY,
        "asc": LIMITER_ASC,
    }


def _base_processing_report(
    *,
    applied: bool,
    mode: str,
    failure_reason: str | None,
    status: str,
) -> dict[str, Any]:
    return {
        "applied": applied,
        "algorithm": ALGORITHM_VERSION,
        "mode": mode,
        "requires_ui_authorization_for_dynamic_processing": bool(
            applied or failure_reason == "dynamic_processing_not_authorized"
        ),
        "requires_explicit_master_authorization": True,
        "limiter_parameters": None,
        "fidelity_claim": "not_processed",
        "reason": failure_reason or status,
    }


def _processing_report(
    *,
    status: str,
    result_mode: str,
    requested_mode: str,
    failure_reason: str | None,
    attempts: list[dict[str, Any]],
    expected_samples: int | None,
    last_gain_db: float | None,
    last_ceiling_db: float | None,
    last_linear_check: dict[str, Any] | None,
    last_dynamic_metrics: dict[str, Any] | None,
    dynamic_metrics_error: str | None,
) -> dict[str, Any]:
    dynamic_applied = any(attempt.get("mode") == "bounded_dynamic_crest" for attempt in attempts)
    if failure_reason == "dynamic_processing_not_authorized":
        report = _base_processing_report(
            applied=False, mode=result_mode, failure_reason=failure_reason, status=status,
        )
        report["fidelity_claim"] = "rejected_before_dynamic_render_authorization_required"
        report["requested_mode"] = requested_mode
        return report
    if dynamic_applied and failure_reason != "dynamic_processing_not_authorized":
        report = _base_processing_report(
            applied=True, mode=result_mode, failure_reason=failure_reason, status=status,
        )
        report["fidelity_claim"] = "dynamic_limiting_side_effects_reported"
        report["limiter_parameters"] = (
            _limiter_dict(last_ceiling_db) if last_ceiling_db is not None else None
        )
        report["notes"] = "sample_peak_limiter_not_universal_true_peak_guarantee"
        if last_dynamic_metrics is not None:
            report.update(last_dynamic_metrics)
        else:
            report["metrics_error"] = dynamic_metrics_error or "metrics_unavailable"
        report["mode_selection_requested"] = requested_mode
        return report
    if _failures_are_rejected_linear(failure_reason):
        report = _base_processing_report(
            applied=False, mode=result_mode, failure_reason=failure_reason, status=status,
        )
        report["fidelity_claim"] = "linear_attempts_measured_but_not_target_met"
        report["limiter_parameters"] = None
        if last_linear_check is not None:
            report.update(last_linear_check)
        if last_gain_db is not None:
            report["cumulative_gain_db"] = _round(last_gain_db)
        return report
    if result_mode == "linear_gain" or any(a.get("mode") == "linear_gain" for a in attempts):
        report = _base_processing_report(
            applied=False, mode=result_mode, failure_reason=failure_reason, status=status,
        )
        report["fidelity_claim"] = "sample_verified_uniform_linear_gain"
        report["limiter_parameters"] = None
        if last_linear_check is not None:
            report.update(last_linear_check)
        if last_gain_db is not None:
            report["cumulative_gain_db"] = _round(last_gain_db)
        report["max_sample_reduction_db"] = 0.0
        report["samples_reduced_gt_0_05db"] = 0
        report["sample_fraction_reduced_gt_0_05db"] = 0.0
        report["limited_10ms_blocks"] = 0
        if expected_samples is not None:
            report["total_10ms_blocks_two_channels"] = 2 * (
                (expected_samples + MIN_10MS_WINDOW_FRAMES - 1) // MIN_10MS_WINDOW_FRAMES
            )
        return report
    if result_mode == "bypass_silence_or_below_gate" or status == "silence_or_below_gate":
        report = _base_processing_report(
            applied=False, mode=result_mode, failure_reason=failure_reason, status=status,
        )
        report["fidelity_claim"] = "bypass_no_gain_no_limiter"
        report["limiter_parameters"] = None
        return report
    report = _base_processing_report(
        applied=False, mode=result_mode, failure_reason=failure_reason, status=status,
    )
    report["fidelity_claim"] = "not_processed"
    return report


def _failures_are_rejected_linear(failure_reason: str | None) -> bool:
    return failure_reason in {
        "gain_bound_reached_or_no_change", "max_attempts_exhausted",
        "limiter_ceiling_floor_reached", "no_progress_at_ceiling",
        "no_progress_plateau", "linear_verification_failed",
    }


def _empty_diagnostics(timeout_s: float | None = None) -> dict[str, Any]:
    return {
        "tool_versions": {},
        "commands": [],
        "resource": None,
        "timeout_s": timeout_s,
        "elapsed_ms": 0.0,
        "result_json_policy": "strict_finite_no_paths_no_stderr",
    }


def _make_result(
    *,
    ctx: _ExecutionContext | None,
    preset: dict[str, Any],
    config_dict: dict[str, Any],
    status: str,
    mode: str,
    target_met: bool = False,
    failure_reason: str | None = None,
    bypass_reason: str | None = None,
    input_sha256: str | None = None,
    canonical_input_pcm_sha256: str | None = None,
    input_probe: dict[str, Any] | None = None,
    input_stats: dict[str, Any] | None = None,
    input_samples: int | None = None,
    expected_samples: int | None = None,
    input_measurement: dict[str, Any] | None = None,
    mode_selection: dict[str, Any] | None = None,
    attempts: list[dict[str, Any]] | None = None,
    final_output: dict[str, Any] | None = None,
    outputs_published: bool = False,
    output_pcm_sha256: str | None = None,
    output_aac_sha256: str | None = None,
    output_pcm_samples: int | None = None,
    output_aac_decoded_samples: int | None = None,
    dynamic_processing: dict[str, Any],
    pcm_output: Path | None = None,
    aac_output: Path | None = None,
    pair_manifest: Path | None = None,
    pipeline_failure_code: str | None = None,
    diagnostics_extra: dict[str, Any] | None = None,
    timeout_for_off: float | None = None,
) -> NormalizationResult:
    diagnostics = ctx.diagnostics() if ctx is not None else _empty_diagnostics(timeout_for_off)
    if pipeline_failure_code is not None:
        diagnostics["pipeline_error_code"] = pipeline_failure_code
    if diagnostics_extra:
        diagnostics.update(diagnostics_extra)
    if outputs_published:
        diagnostics["result_prepared_before_commit"] = True
    attempt_tuple = tuple(attempts or [])
    return NormalizationResult(
        schema_version=SCHEMA_VERSION,
        algorithm_version=ALGORITHM_VERSION,
        preset=_json_safe(preset),
        config=_json_safe(config_dict),
        status=status,
        mode=mode,
        target_met=bool(target_met),
        failure_reason=failure_reason,
        bypass_reason=bypass_reason,
        input_sha256=input_sha256,
        canonical_input_pcm_sha256=canonical_input_pcm_sha256,
        input_probe=input_probe,
        input_stats=input_stats,
        input_samples=input_samples,
        expected_samples=expected_samples,
        input_measurement=input_measurement,
        mode_selection=mode_selection,
        attempts_used=len(attempt_tuple),
        attempts=attempt_tuple,
        final_output=final_output,
        outputs_published=outputs_published,
        output_pcm_sha256=output_pcm_sha256,
        output_aac_sha256=output_aac_sha256,
        output_pcm_samples=output_pcm_samples,
        output_aac_decoded_samples=output_aac_decoded_samples,
        dynamic_processing=_json_safe(dynamic_processing),
        diagnostics=_json_safe(diagnostics),
        pcm_output=pcm_output,
        aac_output=aac_output,
        pair_manifest=pair_manifest,
    )


def _sync_directory(path: Path) -> None:
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


@contextmanager
def _source_commit_guard(ctx: _ExecutionContext):
    """Fence source writes/deletes during final verification + commit on Windows.

    Processing always uses the private snapshot. This short guard additionally
    closes the final source-verification/commit race on the tested NTFS platform.
    POSIX callers must coordinate source writers; POSIX advisory locks cannot
    fence an uncooperative atomic path replacement.
    """
    with _file_read_fence(ctx.input_path):
        yield


@contextmanager
def _file_read_fence(path: Path):
    if os.name != "nt":
        yield
        return
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_ulong, ctypes.c_ulong,
                                  ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p]
    kernel.CreateFileW.restype = ctypes.c_void_p
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    # GENERIC_READ, FILE_SHARE_READ only, OPEN_EXISTING.
    handle = kernel.CreateFileW(str(path), 0x80000000, 1, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        raise _source_changed()
    try:
        yield
    finally:
        kernel.CloseHandle(handle)  # Cleanup cannot turn a committed pair into failure.


def _strict_object(items: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in items:
        if key in result:
            raise ValueError("duplicate reference field")
        result[key] = value
    return result


def _no_json_constant(value: str) -> Any:
    raise ValueError("non-finite reference field")


def _load_pair_reference(ref: Path) -> tuple[dict[str, Any], tuple[Path, Path], int]:
    """Bounded strict v2 schema; no coercion and no optional integrity fields."""
    if ref.is_symlink() or ref.parent.resolve() != ref.parent.absolute():
        raise ValueError("aliased reference")
    with ref.open("rb") as handle:
        raw = handle.read(MAX_MANIFEST_BYTES + 1)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError("reference too large")
    data = json.loads(raw, object_pairs_hook=_strict_object, parse_constant=_no_json_constant)
    if type(data) is not dict or set(data) != {"schema", "version", "input_sha256", "samples", "pcm", "aac"}:
        raise ValueError("reference fields")
    if data["schema"] != "du07.audio_pair.v2":
        raise ValueError("reference schema")
    if type(data["version"]) is not str or not re.fullmatch(r"[0-9a-f]{32}", data["version"]):
        raise ValueError("reference version")
    if type(data["input_sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", data["input_sha256"]):
        raise ValueError("input digest")
    n = data["samples"]
    if type(n) is not int or not 1 <= n <= MAX_NORMALIZATION_SAMPLES:
        raise ValueError("reference samples")
    for kind, cap in (("pcm", 128 + n * PCM_FRAME_BYTES),
                      ("aac", max(4096, math.ceil(.75 * n)) + 65536)):
        member = data[kind]
        if type(member) is not dict or set(member) != {"bytes", "sha256"}:
            raise ValueError("member fields")
        if type(member["bytes"]) is not int or not 1 <= member["bytes"] <= cap:
            raise ValueError("member bytes")
        if type(member["sha256"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", member["sha256"]):
            raise ValueError("member digest")
    root = ref.parent / VERSION_DIRECTORY / data["version"]
    if root.is_symlink() or not root.is_dir() or root.resolve() != root.absolute():
        raise ValueError("version namespace")
    pair = (root / "pcm.wav", root / "aac.m4a")
    for kind, path in zip(("pcm", "aac"), pair):
        if path.is_symlink() or not path.is_file() or path.stat().st_size != data[kind]["bytes"]:
            raise ValueError("incomplete version")
    return data, pair, len(raw)


def resolve_audio_pair(
    manifest: str | os.PathLike[str], *,
    cancel_event: Any = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    max_bytes: int = MAX_PAIR_READ_BYTES,
    workdir: str | os.PathLike[str] | None = None,
) -> tuple[Path, Path]:
    """Read ONE reference, verify both digests and decode under bounded budgets.

    Integrity is not authentication. A fully rewritten matching reference/media
    set is not an owner/project authorization proof. No files are ever modified.
    """
    timeout = _validate_timeout(timeout_s)
    cancel = _validate_cancel_event(cancel_event)
    budget = _strict_int("max_bytes", max_bytes, code="invalid_argument", minimum=1, maximum=MAX_PAIR_READ_BYTES)
    expected_workdir = _validate_workdir(workdir) if workdir is not None else None
    try:
        ref = Path(os.path.abspath(_ordinary_path(manifest)))
        ctx = _ExecutionContext(cancel_event=cancel, timeout_s=timeout, workdir=ref.parent, input_path=ref)
        ctx.check()
        if expected_workdir is not None:
            ref.relative_to(expected_workdir)
        data, pair, manifest_bytes = _load_pair_reference(ref)
        if manifest_bytes + sum(data[k]["bytes"] for k in ("pcm", "aac")) > budget:
            raise AudioDspResourceError("reader_budget_exceeded", "音频版本读取超过字节预算")
        ctx.expected_samples = data["samples"]
        with ExitStack() as stack:
            for path in pair:
                stack.enter_context(_file_read_fence(path))
            identities = {}
            for kind, path in zip(("pcm", "aac"), pair):
                with path.open("rb") as handle:
                    before = _fingerprint(os.fstat(handle.fileno()))
                    digest = hashlib.sha256()
                    count = 0
                    while True:
                        ctx.check()
                        chunk = handle.read(min(FILE_HASH_CHUNK_BYTES, data[kind]["bytes"] - count + 1))
                        if not chunk:
                            break
                        count += len(chunk)
                        if count > data[kind]["bytes"]:
                            raise ValueError("growing member")
                        digest.update(chunk)
                    if count != data[kind]["bytes"] or digest.hexdigest() != data[kind]["sha256"]:
                        raise ValueError("member digest mismatch")
                    if before != _fingerprint(os.fstat(handle.fileno())) or before != _fingerprint(path.stat()):
                        raise ValueError("changed member")
                    identities[path] = before
            pcm_probe, channels, rate = _probe_input(ctx, pair[0], ["-f", "wav"])
            if pcm_probe["audio"]["codec_name"] != "pcm_f32le" or channels != CHANNELS or rate != SAMPLE_RATE:
                raise ValueError("PCM format")
            _aac_probe, checks = _probe_aac(ctx, pair[1], data["samples"])
            if not checks["aac_probe_ok"]:
                raise ValueError("AAC format/sample duration")
            for kind, args in (("pcm", _scan_rendered_args(pair[0])), ("aac", _scan_aac_args(pair[1]))):
                stats = _scan_pcm_stream(ctx, "resolve_" + kind, args)
                if stats["samples"] != data["samples"]:
                    raise ValueError("decoded sample count")
            for path in pair:
                if _fingerprint(path.stat()) != identities[path]:
                    raise ValueError("member changed during decode")
            ctx.check()
        return pair
    except (OSError, KeyError, TypeError, ValueError, RecursionError, _PipelineFailure, AudioDspValidationError) as exc:
        raise AudioDspValidationError("invalid_pair_reference", "音频版本引用无效或不完整") from exc


def _publish_pair(ctx: _ExecutionContext, staging_pcm: Path, staging_aac: Path, output_pcm: Path, output_aac: Path) -> NormalizationResult:
    ctx.check()
    if not staging_pcm.is_file() or not staging_aac.is_file():
        raise AudioDspError("publish_failed", "归一化输出文件不完整，未发布")
    # The legacy destination names are logical names only. They and any old
    # files remain untouched. Only the small reference is replaceable.
    version = uuid.uuid4().hex
    root = output_pcm.parent / VERSION_DIRECTORY
    destination = root / version
    reference = output_pcm.with_name(output_pcm.name + ".pair.json")
    temporary_reference = output_pcm.parent / (".audio-ref-" + version)
    committed = False
    owned_destination = False
    owned_reference = False
    try:
        plan = _path_plan(ctx.input_path, ctx.workdir, output_pcm, output_aac)
        assert plan.reference == reference and plan.versions == root
        for target in (output_pcm, output_aac, reference):
            if _validate_output_target(target, ctx.workdir, ctx.input_path, target.name) != target:
                raise AudioDspValidationError("invalid_output_path", "音频输出父目录在处理期间发生变化")
        if root.is_symlink() or reference.is_symlink():
            raise AudioDspValidationError("invalid_output_path", "音频版本目录或引用不能是符号链接")
        if reference.exists():
            # Do not adopt/overwrite unknown content under a reference-shaped name.
            try:
                resolve_audio_pair(reference, timeout_s=max(.001, ctx.deadline - time.perf_counter()),
                                   cancel_event=ctx.cancel_event, workdir=ctx.workdir)
            except AudioDspValidationError as exc:
                raise AudioDspError("publish_failed", "已有音频引用不完整，拒绝覆盖") from exc
        root.mkdir(exist_ok=True)
        destination.mkdir()
        owned_destination = True
        pcm, aac = destination / "pcm.wav", destination / "aac.m4a"
        os.replace(staging_pcm, pcm)
        ctx.check()
        os.replace(staging_aac, aac)
        members: dict[str, dict[str, Any]] = {}
        for kind, path in (("pcm", pcm), ("aac", aac)):
            with path.open("r+b") as handle:
                os.fsync(handle.fileno())
            members[kind] = {"bytes": path.stat().st_size, "sha256": _hash_file_streaming(ctx, path)}
        if ctx.validated_pair_hashes != (members["pcm"]["sha256"], members["aac"]["sha256"]):
            raise AudioDspError("publish_failed", "已验证音频内容在发布前发生变化")
        _sync_directory(destination)
        _sync_directory(root)
        payload = json.dumps(
            {"schema": "du07.audio_pair.v2", "version": version,
             "input_sha256": ctx.source_sha256, "samples": ctx.expected_samples, **members},
            allow_nan=False, separators=(",", ":"),
        ).encode("utf-8")
        if len(payload) > MAX_MANIFEST_BYTES:
            raise AudioDspError("publish_failed", "音频版本引用超过固定大小上限")
        with temporary_reference.open("xb", buffering=0) as handle:
            owned_reference = True
            _write_checked(ctx, handle, payload, MAX_MANIFEST_BYTES)
            os.fsync(handle.fileno())
        if ctx.snapshot_path is None or _hash_file_streaming(ctx, ctx.snapshot_path) != ctx.source_sha256:
            raise _source_changed()
        assert ctx.result_factory is not None
        prepared_result = ctx.result_factory(pcm, aac, reference)
        prepared_result.to_json()  # Validate ALL public serialization before commit.
        with _source_commit_guard(ctx):
            _verify_source(ctx)
            ctx.check()  # Last cancellable operation; the following syscall wins a race.
            os.replace(temporary_reference, reference)  # THE linearization point.
            committed = True
            ctx.published_pair = (pcm, aac, reference)
            # There is intentionally no fallible/cancellable media work after commit.
        return prepared_result
    except OSError as exc:
        raise AudioDspError("publish_failed", "无法原子发布音频版本引用，旧版本保持不变") from exc
    finally:
        if not committed:
            try:
                if owned_reference:
                    temporary_reference.unlink(missing_ok=True)
            except OSError:
                pass  # A crash/locked orphan is never a consumable reference.
            if owned_destination:
                shutil.rmtree(destination, ignore_errors=True)


# ---------------------------------------------------------------------------
# Main normalization implementation
# ---------------------------------------------------------------------------


def normalize_audio(
    input_path: str | os.PathLike[str],
    workdir: str | os.PathLike[str],
    config: NormalizationConfig,
    *,
    output_pcm_path: str | os.PathLike[str] | None = None,
    output_aac_path: str | os.PathLike[str] | None = None,
    expected_samples: int | None = None,
    cancel_event: threading.Event | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    quota_bytes: int = DEFAULT_QUOTA_BYTES,
) -> NormalizationResult:
    """Normalize one audio file into validated 48 kHz stereo PCM+AAC outputs.

    The original D1 algorithm remains frozen. The internal v2 publication,
    snapshot, quota and migration addendum is in
    ``docs/evidence/DU-07/dsp-review-fixes-20261216/contract-v2.md``.
    Output path arguments are logical naming hints, NEVER mutable destinations.
    Consume result.pcm_output/result.aac_output or resolve ONE result.pair_manifest
    read. Failures never change the prior reference or any historical media.
    """

    input_p = _validate_input_path(input_path)
    workdir_p = _validate_workdir(workdir)
    output_pcm = _validate_output_target(output_pcm_path, workdir_p, input_p, "normalized.wav")
    output_aac = _validate_output_target(output_aac_path, workdir_p, input_p, "normalized.m4a")
    if output_pcm == output_aac:
        raise AudioDspValidationError("invalid_output_path", "PCM与AAC输出路径不能相同")
    if not isinstance(config, NormalizationConfig):
        raise AudioDspValidationError(
            "invalid_normalization_config", "归一化配置必须为NormalizationConfig",
        )
    expected = _validate_expected_samples(expected_samples)
    timeout = _validate_timeout(timeout_s)
    quota = _validate_quota(quota_bytes)
    cancel = _validate_cancel_event(cancel_event)
    preset = _preset_diagnostics()
    config_dict = _config_dict(config)
    try:
        _path_plan(input_p, workdir_p, output_pcm, output_aac)
    except AudioDspValidationError as exc:
        if exc.code != "output_namespace_collision":
            raise
        report = _base_processing_report(applied=False, mode="none", failure_reason=exc.code,
                                         status="normalization_target_unmet")
        return _make_result(ctx=None, preset=preset, config_dict=config_dict,
                            status="normalization_target_unmet", mode="none",
                            failure_reason=exc.code, expected_samples=expected,
                            dynamic_processing=report, timeout_for_off=timeout)
    if config.mode == "off":
        report = _base_processing_report(
            applied=False, mode="off", failure_reason=None, status="off",
        )
        report["fidelity_claim"] = "disabled"
        return _make_result(
            ctx=None, preset=preset, config_dict=config_dict,
            status="off", mode="off", target_met=False,
            expected_samples=expected, dynamic_processing=report,
            timeout_for_off=timeout,
        )

    ctx = _ExecutionContext(
        cancel_event=cancel, timeout_s=timeout, workdir=workdir_p, input_path=input_p,
    )
    staging_dir: Path | None = None
    guard = _workdir_guard(workdir_p)
    guard_entered = False
    try:
        guard.__enter__()
        guard_entered = True
        ctx.check()
        existing_bytes = _directory_size(workdir_p)
        source_bytes = input_p.stat().st_size
        if source_bytes > MAX_INPUT_BYTES:
            raise AudioDspValidationError("input_too_large", "输入音频超过固定字节上限")
        if existing_bytes + source_bytes + MAX_MANIFEST_BYTES > quota:
            raise AudioDspResourceError("workdir_quota_exceeded", "工作目录剩余配额不足以冻结输入")
        if _disk_free_bytes(workdir_p) < source_bytes + DISK_RESERVE_BYTES:
            raise AudioDspResourceError("insufficient_disk_space", "磁盘剩余空间不足以冻结输入")
        ctx.quota_bytes = quota
        ctx.existing_bytes_before = existing_bytes
        ctx.scan_limit = expected if expected is not None else MAX_NORMALIZATION_SAMPLES
        for tool_name, stage in (("ffmpeg", "version_ffmpeg"), ("ffprobe", "version_ffprobe")):
            version_result = ctx.run_tool(stage, tool_name, ["-version"])
            first_line = (
                version_result.stdout.decode("utf-8", "replace").splitlines()[0].strip()
                if version_result.stdout else ""
            )
            ctx.tool_versions[tool_name] = first_line

        staging_dir = Path(tempfile.mkdtemp(prefix=STAGING_PREFIX, dir=str(workdir_p)))
        ctx.staging = staging_dir
        snapshot = staging_dir / ("source" + input_p.suffix)
        input_sha256 = _freeze_source(ctx, snapshot, source_bytes)
        input_p = snapshot  # All later probes/scans/renders read ONLY this content.
        demux_args = _input_demux_args(input_p)
        try:
            input_probe, channels, _input_rate = _probe_input(ctx, input_p, demux_args)
        except _PipelineFailure as exc:
            raise AudioDspValidationError(
                "media_unreadable", "无法读取输入音频或缺少可用音轨",
            ) from exc

        try:
            input_stats = _scan_pcm_stream(
                ctx, "scan_input_canonical", _scan_input_args(input_p, channels, demux_args),
            )
        except _PipelineFailure as exc:
            raise AudioDspValidationError(
                "media_unreadable", "输入音频无法解码或格式不受支持",
            ) from exc
        input_samples = input_stats["samples"]
        if input_samples <= 0:
            raise AudioDspValidationError("unsupported_audio_format", "输入音频没有可解码样本")
        if input_samples > MAX_NORMALIZATION_SAMPLES:
            raise AudioDspValidationError("input_too_long", "输入音频超过两小时上限")
        if expected is not None and input_samples != expected:
            raise AudioDspValidationError(
                "input_sample_count_mismatch", "输入音频规范化后的样本数与预期不一致",
            )
        expected_n = input_samples if expected is None else expected
        ctx.expected_samples = expected_n
        canonical_sha = input_stats["stream_sha256"]

        estimated = estimate_work_bytes(input_samples, input_bytes=source_bytes)
        disk_free = _disk_free_bytes(workdir_p)
        if existing_bytes + estimated > quota:
            raise AudioDspResourceError(
                "workdir_quota_exceeded", "工作目录剩余配额不足以安全完成归一化",
            )
        if disk_free < estimated - source_bytes + DISK_RESERVE_BYTES:
            raise AudioDspResourceError(
                "insufficient_disk_space", "磁盘可用空间不足以安全完成归一化",
            )
        ctx.estimated_peak_bytes = estimated
        ctx.quota_bytes = quota
        ctx.existing_bytes_before = existing_bytes
        ctx.disk_free_bytes_checked = disk_free

        try:
            input_raw = _measure_r128(
                ctx, input_p, stage="measure_input", kind="source",
                channels=channels, demux_args=demux_args,
            )
        except _PipelineFailure as exc:
            raise AudioDspValidationError(
                "media_unreadable", "输入音频响度测量失败，无法安全归一化",
            ) from exc
        input_measurement = _sanitize_measurement(input_raw)
        input_i = input_measurement["input_i"]
        input_tp = input_measurement["input_tp"]

        classification = "audible"
        bypass_reason: str | None = None
        if input_stats["peak"] <= SILENCE_PEAK_THRESHOLD:
            classification = "silence"
            bypass_reason = "digital_silence_peak_at_or_below_1e-8"
        elif input_i is None:
            if input_samples < MIN_R128_SAMPLES and input_stats["peak"] > BELOW_GATE_PEAK_THRESHOLD:
                classification = "too_short"
            elif input_stats["peak"] <= BELOW_GATE_PEAK_THRESHOLD:
                classification = "silence"
                bypass_reason = "below_gate_peak_at_or_below_1e-4"
            else:
                classification = "silence"
                bypass_reason = "below_r128_gate"

        common = {
            "input_sha256": input_sha256,
            "canonical_input_pcm_sha256": canonical_sha,
            "input_probe": input_probe,
            "input_stats": input_stats,
            "input_samples": input_samples,
            "expected_samples": expected_n,
            "input_measurement": input_measurement,
        }

        if classification == "too_short":
            report = _base_processing_report(
                applied=False, mode="none",
                failure_reason="r128_unmeasurable_too_short",
                status="unmeasurable_too_short",
            )
            report["fidelity_claim"] = "not_processed_short_unmeasurable"
            report["limiter_parameters"] = None
            return _make_result(
                ctx=ctx, preset=preset, config_dict=config_dict,
                status="unmeasurable_too_short", mode="none", target_met=False,
                failure_reason="r128_unmeasurable_too_short", dynamic_processing=report,
                **common,
            )

        if classification == "silence":
            report = _base_processing_report(
                applied=False, mode="bypass_silence_or_below_gate",
                failure_reason=None, status="silence_or_below_gate",
            )
            report["fidelity_claim"] = "bypass_no_gain_no_limiter"
            report["limiter_parameters"] = None
            report["bypass_reason"] = bypass_reason
            slot_pcm = staging_dir / "attempt-a.wav"
            slot_aac = staging_dir / "attempt-a.m4a"
            try:
                _render_attempt(
                    ctx, input_p, channels, demux_args, slot_pcm,
                    "bypass", 0.0, None, "render_bypass_canonical",
                )
                _track_staging(ctx, staging_dir, workdir_p, existing_bytes, quota)
                pcm_stats = _scan_pcm_stream(ctx, "scan_pcm_bypass", _scan_rendered_args(slot_pcm))
                pcm_file_sha = _hash_file_streaming(ctx, slot_pcm)
                pcm_measurement = _sanitize_measurement(
                    _measure_r128(ctx, slot_pcm, stage="measure_pcm_bypass", kind="pcm")
                )
                if pcm_stats["samples"] != expected_n:
                    raise _PipelineFailure("pcm_sample_count_mismatch")
                if pcm_stats["stream_sha256"] != canonical_sha:
                    raise _PipelineFailure("bypass_canonical_mismatch")
                _encode_aac(ctx, slot_pcm, slot_aac)
                _track_staging(ctx, staging_dir, workdir_p, existing_bytes, quota)
                aac_probe, probe_checks = _probe_aac(ctx, slot_aac, expected_n)
                aac_stats = _scan_pcm_stream(ctx, "scan_aac_decode_bypass", _scan_aac_args(slot_aac))
                aac_measurement = _sanitize_measurement(
                    _measure_r128(ctx, slot_aac, stage="measure_aac_bypass", kind="aac")
                )
                aac_file_sha = _hash_file_streaming(ctx, slot_aac)
                if aac_stats["samples"] != expected_n:
                    raise _PipelineFailure("aac_sample_count_mismatch")
                if not probe_checks.get("aac_probe_ok"):
                    raise _PipelineFailure("aac_probe_failed")
                final_output = {
                    "pcm_measurement": pcm_measurement,
                    "pcm_checks": {
                        "pcm_sample_count_ok": True,
                        "pcm_stream_matches_canonical": True,
                    },
                    "pcm_stats": pcm_stats,
                    "pcm_sha256": pcm_file_sha,
                    "pcm_stream_sha256": pcm_stats["stream_sha256"],
                    "pcm_samples": pcm_stats["samples"],
                    "aac_measurement": aac_measurement,
                    "aac_checks": {
                        "aac_sample_count_ok": True,
                        "aac_probe_ok": True,
                        "aac_decode_ok": True,
                    },
                    "aac_probe": aac_probe,
                    "aac_stats": aac_stats,
                    "aac_sha256": aac_file_sha,
                    "aac_decoded_stream_sha256": aac_stats["stream_sha256"],
                    "aac_samples": aac_stats["samples"],
                    "bypass_canonical_stream_match": True,
                }
                ctx.validated_pair_hashes = (pcm_file_sha, aac_file_sha)
                final_output["published"] = True
                ctx.result_factory = lambda pcm, aac, reference: _make_result(
                    ctx=ctx, preset=preset, config_dict=config_dict,
                    status="silence_or_below_gate", mode="bypass_silence_or_below_gate",
                    target_met=False, failure_reason=None, bypass_reason=bypass_reason,
                    final_output=final_output, outputs_published=True,
                    output_pcm_sha256=pcm_file_sha, output_aac_sha256=aac_file_sha,
                    output_pcm_samples=pcm_stats["samples"],
                    output_aac_decoded_samples=aac_stats["samples"],
                    dynamic_processing=report, pcm_output=pcm, aac_output=aac, pair_manifest=reference,
                    **common,
                )
                return _publish_pair(ctx, slot_pcm, slot_aac, output_pcm, output_aac)
            except _PipelineFailure as exc:
                LOGGER.debug("bypass pipeline failure: %s", exc.code)
                fail_report = _base_processing_report(
                    applied=False, mode="none", failure_reason="dsp_pipeline_failed",
                    status="normalization_target_unmet",
                )
                fail_report["fidelity_claim"] = "not_processed"
                return _make_result(
                    ctx=ctx, preset=preset, config_dict=config_dict,
                    status="normalization_target_unmet", mode="none", target_met=False,
                    failure_reason="dsp_pipeline_failed",
                    dynamic_processing=fail_report, pipeline_failure_code=exc.code,
                    **common,
                )

        if input_i is None:
            # Unreachable for classified audible inputs; defensive safety fail.
            raise AudioDspValidationError("media_unreadable", "输入响度不可用")

        gain_required = TARGET_I_LUFS - float(input_i)
        predicted_tp = (float(input_tp) + gain_required) if input_tp is not None else None
        linear_feasible = bool(
            GAIN_MIN_DB - _EPS <= gain_required <= GAIN_MAX_DB + _EPS
            and predicted_tp is not None and predicted_tp <= TARGET_TP_DBTP + _EPS
        )
        requested_mode = "linear_gain" if linear_feasible else "bounded_dynamic_crest"
        mode_selection = {
            "gain_required_db": _round(gain_required),
            "predicted_linear_tp_dbtp": _round(predicted_tp),
            "linear_feasible": linear_feasible,
            "allow_dynamic": config.allow_dynamic,
            "requested_mode": requested_mode,
            "rule": "linear iff gain_required in [-24,+36] dB and predicted_tp <= -1.5 dBTP",
        }
        if requested_mode == "bounded_dynamic_crest" and not config.allow_dynamic:
            report = _processing_report(
                status="authorization_required", result_mode="none",
                requested_mode=requested_mode,
                failure_reason="dynamic_processing_not_authorized",
                attempts=[], expected_samples=expected_n, last_gain_db=None,
                last_ceiling_db=None, last_linear_check=None,
                last_dynamic_metrics=None, dynamic_metrics_error=None,
            )
            return _make_result(
                ctx=ctx, preset=preset, config_dict=config_dict,
                status="authorization_required", mode="none", target_met=False,
                failure_reason="dynamic_processing_not_authorized",
                mode_selection=mode_selection, dynamic_processing=report,
                **common,
            )

        attempts: list[dict[str, Any]] = []
        mode = requested_mode
        if mode == "linear_gain":
            gain_db = _clamp(gain_required, GAIN_MIN_DB, GAIN_MAX_DB)
        else:
            initial_step = _clamp(TARGET_I_LUFS - float(input_i), STEP_MIN_DB, STEP_MAX_DB)
            gain_db = _clamp(initial_step, GAIN_MIN_DB, GAIN_MAX_DB)
        ceiling_db: float | None = CEILING_INITIAL_DBFS if mode == "bounded_dynamic_crest" else None
        prev_attempt_gain: float | None = None
        prev_progress: dict[str, Any] | None = None
        plateau_streak = 0
        failure_reason: str | None = None
        pipeline_failure_code: str | None = None
        authorization_after_linear = False
        success = False
        last_slot_pcm: Path | None = None
        last_slot_aac: Path | None = None
        last_linear_check: dict[str, Any] | None = None
        last_gain_db: float | None = None
        last_ceiling_db: float | None = None

        for attempt_no in range(1, MAX_ATTEMPTS + 1):
            ctx.check()
            if not (GAIN_MIN_DB - _EPS <= gain_db <= GAIN_MAX_DB + _EPS):
                pipeline_failure_code = "gain_invariant"
                failure_reason = "dsp_pipeline_failed"
                break
            if mode == "bounded_dynamic_crest":
                if ceiling_db is None or not (
                    CEILING_MIN_DBFS - _EPS <= ceiling_db <= CEILING_MAX_DBFS + _EPS
                ):
                    pipeline_failure_code = "ceiling_invariant"
                    failure_reason = "dsp_pipeline_failed"
                    break
            delta_prev: float | None = None
            if attempt_no > 1:
                if prev_attempt_gain is None:
                    pipeline_failure_code = "gain_previous_missing"
                    failure_reason = "dsp_pipeline_failed"
                    break
                delta_prev = gain_db - prev_attempt_gain
                if not (STEP_MIN_DB - _EPS <= delta_prev <= STEP_MAX_DB + _EPS):
                    pipeline_failure_code = "gain_step_invariant"
                    failure_reason = "dsp_pipeline_failed"
                    break
            for stale in staging_dir.glob("attempt-*"):
                stale.unlink(missing_ok=True)
            slot = "a" if attempt_no % 2 == 1 else "b"
            slot_pcm = staging_dir / f"attempt-{slot}.wav"
            slot_aac = staging_dir / f"attempt-{slot}.m4a"
            for target in (slot_pcm, slot_aac):
                target.unlink(missing_ok=True)
            try:
                filter_expression = _render_attempt(
                    ctx, input_p, channels, demux_args, slot_pcm,
                    mode, gain_db, ceiling_db, f"render_attempt_{attempt_no}",
                )
                _track_staging(ctx, staging_dir, workdir_p, existing_bytes, quota)
                pcm_stats = _scan_pcm_stream(
                    ctx, f"scan_pcm_attempt_{attempt_no}", _scan_rendered_args(slot_pcm),
                )
                pcm_file_sha = _hash_file_streaming(ctx, slot_pcm)
                pcm_raw = _measure_r128(
                    ctx, slot_pcm, stage=f"measure_pcm_attempt_{attempt_no}", kind="pcm",
                )
            except _PipelineFailure as exc:
                pipeline_failure_code = exc.code
                failure_reason = "dsp_pipeline_failed"
                break
            pcm_measurement = _sanitize_measurement(pcm_raw)
            pcm_checks = _pcm_checks(pcm_measurement, pcm_stats["samples"], expected_n)
            aac_encoded = False
            aac_probe: dict[str, Any] | None = None
            aac_stats: dict[str, Any] | None = None
            aac_measurement: dict[str, Any] | None = None
            aac_checks: dict[str, bool] | None = None
            aac_file_sha: str | None = None
            structural_code: str | None = None
            if not pcm_checks["pcm_sample_count_ok"]:
                structural_code = "pcm_sample_count_mismatch"
            elif pcm_checks["all_pcm_checks_ok"]:
                try:
                    _encode_aac(ctx, slot_pcm, slot_aac)
                    _track_staging(ctx, staging_dir, workdir_p, existing_bytes, quota)
                    aac_probe, probe_checks = _probe_aac(ctx, slot_aac, expected_n)
                    aac_stats = _scan_pcm_stream(
                        ctx, f"scan_aac_decode_attempt_{attempt_no}", _scan_aac_args(slot_aac),
                    )
                    aac_measurement = _sanitize_measurement(
                        _measure_r128(
                            ctx, slot_aac, stage=f"measure_aac_attempt_{attempt_no}", kind="aac",
                        )
                    )
                    aac_file_sha = _hash_file_streaming(ctx, slot_aac)
                    aac_encoded = True
                    aac_checks = _aac_checks(
                        aac_measurement, probe_checks, aac_stats["samples"], expected_n,
                    )
                    if not aac_checks["aac_sample_count_ok"]:
                        structural_code = "aac_sample_count_mismatch"
                    elif not aac_checks["aac_probe_ok"]:
                        structural_code = "aac_probe_failed"
                except _PipelineFailure as exc:
                    pipeline_failure_code = exc.code
                    failure_reason = "dsp_pipeline_failed"
            linear_check: dict[str, Any] | None = None
            if mode == "linear_gain" and failure_reason != "dsp_pipeline_failed":
                try:
                    linear_check = _compare_linear(
                        ctx, input_p, channels, demux_args, slot_pcm, gain_db, expected_n,
                    )
                except _PipelineFailure as exc:
                    pipeline_failure_code = exc.code
                    failure_reason = "dsp_pipeline_failed"
            attempt_record: dict[str, Any] = {
                "attempt": attempt_no,
                "mode": mode,
                "cumulative_gain_db": gain_db,
                "gain_delta_from_previous_db": delta_prev,
                "ceiling_dbfs": ceiling_db,
                "limiter": _limiter_dict(ceiling_db) if mode == "bounded_dynamic_crest" and ceiling_db is not None else None,
                "filter": filter_expression,
                "pcm_measurement": pcm_measurement,
                "pcm_checks": pcm_checks,
                "pcm_stats": pcm_stats,
                "pcm_file_sha256": pcm_file_sha,
                "pcm_stream_sha256": pcm_stats["stream_sha256"],
                "pcm_samples": pcm_stats["samples"],
                "aac_encoded": aac_encoded,
                "aac_measurement": aac_measurement,
                "aac_checks": aac_checks,
                "aac_probe": aac_probe,
                "aac_stats": aac_stats,
                "aac_samples": aac_stats["samples"] if aac_stats is not None else None,
                "aac_file_sha256": aac_file_sha,
                "aac_decoded_stream_sha256": (
                    aac_stats["stream_sha256"] if aac_stats is not None else None
                ),
                "linear_verification": linear_check,
            }
            attempts.append(attempt_record)
            prev_attempt_gain = gain_db
            last_slot_pcm = slot_pcm
            last_slot_aac = slot_aac
            last_linear_check = linear_check
            last_gain_db = gain_db
            last_ceiling_db = ceiling_db
            if failure_reason == "dsp_pipeline_failed":
                break
            if structural_code is not None:
                pipeline_failure_code = structural_code
                failure_reason = "dsp_pipeline_failed"
                break
            success = bool(
                aac_encoded and pcm_checks["all_pcm_checks_ok"]
                and aac_checks is not None and aac_checks["all_target_checks_ok"]
                and (linear_check is None or linear_check["linear_within_tolerance"])
            )
            if success:
                break
            if (
                mode == "linear_gain"
                and linear_check is not None
                and not linear_check["linear_within_tolerance"]
                and pcm_checks["all_pcm_checks_ok"]
                and aac_encoded and aac_checks is not None and aac_checks["all_target_checks_ok"]
            ):
                failure_reason = "linear_verification_failed"
                break

            pcm_i_measured = pcm_measurement.get("input_i")
            pcm_tp_measured = pcm_measurement.get("input_tp")
            aac_i_measured = aac_measurement.get("input_i") if aac_encoded and aac_measurement else None
            aac_tp_measured = aac_measurement.get("input_tp") if aac_encoded and aac_measurement else None
            tp_violation = bool(
                (not pcm_checks["pcm_tp_ok"])
                or (aac_encoded and aac_checks is not None and not aac_checks["aac_tp_ok"])
            )
            measured_i = aac_i_measured if (aac_encoded and aac_i_measured is not None) else pcm_i_measured
            if measured_i is None:
                failure_reason = "measurement_unusable"
                break
            correction = _clamp(TARGET_I_LUFS - measured_i, STEP_MIN_DB, STEP_MAX_DB)

            if (
                mode == "bounded_dynamic_crest"
                and prev_progress is not None
                and pcm_i_measured is not None
                and prev_progress.get("pcm_i") is not None
                and pcm_tp_measured is not None
                and prev_progress.get("pcm_tp") is not None
            ):
                gain_increase = gain_db - prev_progress["gain_db"]
                i_diff = abs(pcm_i_measured - prev_progress["pcm_i"])
                tp_diff = abs(pcm_tp_measured - prev_progress["pcm_tp"])
                if (
                    gain_increase >= NO_PROGRESS_MIN_GAIN_INCREASE_DB - _EPS
                    and i_diff <= NO_PROGRESS_EPSILON_LU
                    and tp_diff <= NO_PROGRESS_EPSILON_DBTP
                ):
                    at_floor = (
                        ceiling_db is not None
                        and prev_progress.get("ceiling_db") is not None
                        and ceiling_db <= CEILING_MIN_DBFS + _EPS
                        and prev_progress["ceiling_db"] <= CEILING_MIN_DBFS + _EPS
                    )
                    if at_floor:
                        failure_reason = "no_progress_at_ceiling"
                        break
                    plateau_streak += 1
                    if plateau_streak >= 2:
                        failure_reason = "no_progress_plateau"
                        break
                else:
                    plateau_streak = 0
            else:
                plateau_streak = 0
            prev_progress = {
                "gain_db": gain_db,
                "ceiling_db": ceiling_db,
                "pcm_i": pcm_i_measured,
                "pcm_tp": pcm_tp_measured,
            }
            if attempt_no >= MAX_ATTEMPTS:
                failure_reason = "max_attempts_exhausted"
                break
            if tp_violation:
                if mode == "linear_gain":
                    if not config.allow_dynamic:
                        failure_reason = "dynamic_processing_not_authorized"
                        authorization_after_linear = True
                        break
                    mode = "bounded_dynamic_crest"
                    ceiling_db = CEILING_INITIAL_DBFS
                    gain_db = _clamp(gain_db + correction, GAIN_MIN_DB, GAIN_MAX_DB)
                else:
                    assert ceiling_db is not None
                    new_ceiling = max(CEILING_MIN_DBFS, ceiling_db - CEILING_STEP_DB)
                    if abs(new_ceiling - ceiling_db) <= _EPS:
                        failure_reason = "limiter_ceiling_floor_reached"
                        break
                    ceiling_db = new_ceiling
                    gain_db = _clamp(gain_db + correction, GAIN_MIN_DB, GAIN_MAX_DB)
            else:
                new_gain = _clamp(gain_db + correction, GAIN_MIN_DB, GAIN_MAX_DB)
                if abs(new_gain - gain_db) <= _EPS:
                    failure_reason = "gain_bound_reached_or_no_change"
                    break
                gain_db = new_gain

        if not success and failure_reason is None:
            failure_reason = "max_attempts_exhausted"
            if authorization_after_linear:
                failure_reason = "dynamic_processing_not_authorized"

        dynamic_applied = any(a.get("mode") == "bounded_dynamic_crest" for a in attempts)
        last_attempt = attempts[-1] if attempts else None
        last_dynamic_metrics: dict[str, Any] | None = None
        dynamic_metrics_error: str | None = None
        if (
            not authorization_after_linear
            and last_attempt is not None
            and last_attempt.get("mode") == "bounded_dynamic_crest"
            and last_slot_pcm is not None and last_slot_pcm.exists()
            and last_attempt.get("pcm_measurement") is not None
        ):
            try:
                assert last_attempt is not None and last_slot_pcm is not None and last_gain_db is not None
                last_dynamic_metrics = _compare_dynamic(
                    ctx, input_p, channels, demux_args, last_slot_pcm, last_gain_db, expected_n,
                    input_stats=input_stats,
                    output_stats=last_attempt["pcm_stats"],
                    input_measurement=input_measurement,
                    output_measurement=last_attempt["pcm_measurement"],
                )
                last_attempt["dynamic_metrics"] = last_dynamic_metrics
            except _PipelineFailure as exc:
                pipeline_failure_code = exc.code
                failure_reason = "dsp_pipeline_failed"
                success = False
                dynamic_metrics_error = exc.code

        if authorization_after_linear:
            status = "authorization_required"
            result_mode = "none"
            failure_reason = "dynamic_processing_not_authorized"
            target_met = False
        elif success:
            status = "target_met"
            result_mode = str(last_attempt["mode"]) if last_attempt else mode
            failure_reason = None
            target_met = True
        else:
            status = "normalization_target_unmet"
            result_mode = str(last_attempt["mode"]) if last_attempt else "none"
            target_met = False
            if failure_reason is None:
                failure_reason = "max_attempts_exhausted"

        report = _processing_report(
            status=status, result_mode=result_mode, requested_mode=requested_mode,
            failure_reason=failure_reason, attempts=attempts,
            expected_samples=expected_n, last_gain_db=last_gain_db,
            last_ceiling_db=last_ceiling_db, last_linear_check=last_linear_check,
            last_dynamic_metrics=last_dynamic_metrics,
            dynamic_metrics_error=dynamic_metrics_error,
        )

        if not target_met:
            return _make_result(
                ctx=ctx, preset=preset, config_dict=config_dict,
                status=status, mode=result_mode, target_met=False,
                failure_reason=failure_reason, mode_selection=mode_selection,
                attempts=attempts, final_output=None, outputs_published=False,
                dynamic_processing=report, pipeline_failure_code=pipeline_failure_code,
                **common,
            )

        assert last_attempt is not None and last_slot_pcm is not None and last_slot_aac is not None
        final_output = {
            "pcm_measurement": last_attempt["pcm_measurement"],
            "pcm_checks": last_attempt["pcm_checks"],
            "pcm_stats": last_attempt["pcm_stats"],
            "pcm_sha256": last_attempt["pcm_file_sha256"],
            "pcm_stream_sha256": last_attempt["pcm_stream_sha256"],
            "pcm_samples": last_attempt["pcm_samples"],
            "aac_measurement": last_attempt["aac_measurement"],
            "aac_checks": last_attempt["aac_checks"],
            "aac_probe": last_attempt["aac_probe"],
            "aac_stats": last_attempt["aac_stats"],
            "aac_sha256": last_attempt["aac_file_sha256"],
            "aac_decoded_stream_sha256": last_attempt["aac_decoded_stream_sha256"],
            "aac_samples": last_attempt["aac_samples"],
        }
        ctx.validated_pair_hashes = (last_attempt["pcm_file_sha256"], last_attempt["aac_file_sha256"])
        final_output["published"] = True
        ctx.result_factory = lambda pcm, aac, reference: _make_result(
            ctx=ctx, preset=preset, config_dict=config_dict,
            status="target_met", mode=result_mode, target_met=True,
            failure_reason=None, mode_selection=mode_selection,
            attempts=attempts, final_output=final_output, outputs_published=True,
            output_pcm_sha256=last_attempt["pcm_file_sha256"],
            output_aac_sha256=last_attempt["aac_file_sha256"],
            output_pcm_samples=last_attempt["pcm_samples"],
            output_aac_decoded_samples=last_attempt["aac_samples"],
            dynamic_processing=report, pcm_output=pcm, aac_output=aac, pair_manifest=reference,
            pipeline_failure_code=pipeline_failure_code, **common,
        )
        return _publish_pair(ctx, last_slot_pcm, last_slot_aac, output_pcm, output_aac)
    finally:
        if staging_dir is not None:
            shutil.rmtree(staging_dir, ignore_errors=True)
        if guard_entered:
            guard.__exit__(None, None, None)
