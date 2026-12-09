"""工作流、选段方案及任务结果的数据契约。"""

import json
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class Upload:
    source_id: str
    path: Path


@dataclass(frozen=True)
class Source(Upload):
    # 旧字段名：保存可剪区间的终点（相对原片时间轴）。
    duration_s: float
    has_audio: bool | None = None
    video_start_s: float = 0
    video_stream_index: int | None = None
    audio_stream_index: int | None = None

    @property
    def video_duration_s(self) -> float:
        return self.duration_s - self.video_start_s


@dataclass(frozen=True)
class Workflow:
    workflow_id: str
    name: str


@dataclass(frozen=True)
class Clip:
    source_id: str
    start: float
    end: float
    reason: str
    audio_end: float | None = None


@dataclass(frozen=True)
class Caption:
    source_id: str
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class EditPlan:
    workflow_id: str
    clips: tuple[Clip, ...]
    captions: tuple[Caption, ...] = ()
    discarded_captions: int = 0


class PlanError(ValueError):
    def __init__(self, code: str, message: str, index: int | None = None):
        super().__init__(message)
        self.code = code
        self.index = index


@dataclass(frozen=True)
class RenderOptions:
    subtitles: bool = False
    keep_original: bool = True
    music: Path | None = None
    fade: bool = False


@dataclass(frozen=True)
class JobResult:
    status: Literal["success", "error"]
    output_path: Path | None = None
    plan: EditPlan | None = None
    error: str | None = None
    sources: tuple[Source, ...] = ()
    subtitles_vtt: str | None = None
    warnings: tuple[str, ...] = ()
    effects: tuple[str, ...] = ()


def _seconds(value: object) -> float:
    if type(value) not in (int, float):
        raise PlanError("TIME_TYPE", "片段起止时间必须为数字，单位为秒")
    try:
        seconds = float(value)
    except OverflowError as exc:
        raise PlanError("TIME_FINITE", "片段起止时间必须为有限数值") from exc
    if not isfinite(seconds):
        raise PlanError("TIME_FINITE", "片段起止时间必须为有限数值")
    return seconds


def validate_captions(
    rows: object, sources: list[Source],
) -> tuple[tuple[Caption, ...], int]:
    if not isinstance(rows, list):
        return (), 1
    captions = []
    by_id = {source.source_id: source for source in sources}
    discarded = max(0, len(rows) - 2000)
    for row in rows[:2000]:
        try:
            source_id = row["source_id"]
            source = by_id[source_id]
            start, end = _seconds(row["start"]), _seconds(row["end"])
            text = " ".join(row["text"].split())
            if not 0 <= start < end <= source.duration_s or not 0 < len(text) <= 250:
                raise ValueError
            if source.has_audio is False or "\x00" in text:
                raise ValueError
        except (AttributeError, KeyError, TypeError, ValueError):
            discarded += 1
        else:
            captions.append(Caption(source_id, start, end, text))
    return tuple(captions), discarded


def validate_plan(
    raw: str, sources: list[Source], workflow_id: str, *,
    allow_reorder: bool = False, include_captions: bool = False,
) -> EditPlan:
    """校验模型 JSON，保持合法方案的播放顺序。"""
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise PlanError("INVALID_JSON", "模型输出不是合法的剪辑方案 JSON") from exc
    if not isinstance(payload, dict) or payload.get("workflow_id") != workflow_id:
        raise PlanError("WORKFLOW_MISMATCH", "剪辑方案的 workflow_id 不匹配")
    rows = payload.get("clips")
    if not isinstance(rows, list) or not rows:
        raise PlanError("NO_CLIPS", "剪辑方案至少需要一个片段")

    sources_by_id = {source.source_id: (i, source) for i, source in enumerate(sources)}
    clips: list[Clip] = []
    previous = (-1, 0.0)
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict):
            raise PlanError("CLIP_TYPE", f"第 {index} 个片段必须是 JSON 对象", index)
        source_id = row.get("source_id")
        if not isinstance(source_id, str) or source_id not in sources_by_id:
            raise PlanError("SOURCE_UNKNOWN", f"第 {index} 个片段引用了未知素材", index)
        source_index, source = sources_by_id[source_id]
        try:
            start, end = _seconds(row.get("start")), _seconds(row.get("end"))
        except PlanError as exc:
            raise PlanError(exc.code, str(exc), index) from exc
        if not source.video_start_s <= start < end <= source.duration_s:
            raise PlanError("TIME_RANGE", f"第 {index} 个片段超出原片范围或没有有效时长", index)
        reason = row.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise PlanError("REASON_MISSING", f"第 {index} 个片段缺少裁切理由", index)
        current = (source_index, start)
        if not allow_reorder and current < previous:
            raise PlanError("ORDER", f"第 {index} 个片段违反素材顺序或时间顺序", index)
        audio_end = row.get("audio_end")
        if audio_end is not None:
            try:
                audio_end = _seconds(audio_end)
            except PlanError as exc:
                raise PlanError(exc.code, str(exc), index) from exc
            if not start < audio_end <= end or end - audio_end > 0.5 + 1e-9:
                raise PlanError("AUDIO_RANGE", f"第 {index} 个片段的静音尾部必须在片段内且至多 0.5 秒", index)
        clips.append(Clip(source_id=source_id, start=start, end=end, reason=reason, audio_end=audio_end))
        previous = current
    captions, discarded = (), 0
    if include_captions:
        captions, discarded = validate_captions(payload.get("captions", []), sources)
    return EditPlan(workflow_id, tuple(clips), captions, discarded)
