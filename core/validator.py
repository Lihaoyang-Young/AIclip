"""校验剪辑方案并做一次有界的格式和边界修复。"""

import json
from dataclasses import dataclass

from .scene import SceneSkill
from .schemas import EditPlan, PlanError, Source, _seconds, validate_plan


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    clip: int | None = None
    repairable: bool = False


@dataclass(frozen=True)
class ValidationResult:
    plan: EditPlan | None
    revision: int
    issue: ValidationIssue | None = None
    repairs: tuple[ValidationIssue, ...] = ()
    preferences: tuple[ValidationIssue, ...] = ()


def _repair(raw: str, sources: list[Source]) -> tuple[str, tuple[ValidationIssue, ...]]:
    text = raw.strip()
    issues = []
    lines = text.splitlines()
    if len(lines) >= 3 and lines[0].lower() in ("```", "```json") and lines[-1] == "```":
        text = "\n".join(lines[1:-1])
        issues.append(ValidationIssue("JSON_FENCE", "已移除 JSON 外的代码块标记", repairable=True))
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return raw, ()
    rows = data.get("clips") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return text, tuple(issues)
    by_id = {source.source_id: source for source in sources}
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not isinstance(row.get("source_id"), str):
            continue
        source = by_id.get(row["source_id"])
        if source is None:
            continue
        try:
            start, end = _seconds(row.get("start")), _seconds(row.get("end"))
        except PlanError:
            continue
        first, last = source.video_start_s, source.duration_s
        final_start, final_end = max(first, start), min(end, last)
        if (start < first or end > last) and first - 0.05 <= start < end <= last + 0.05:
            if final_start < final_end:
                row["start"], row["end"] = final_start, final_end
                issues.append(ValidationIssue("BOUNDARY_ROUNDING", "已修正原片边界取整误差", index, True))
    return json.dumps(data, ensure_ascii=False), tuple(issues)


def review_plan(
    raw: str, sources: list[Source], workflow_id: str, revision: int, skill: SceneSkill, *,
    include_captions: bool = False,
) -> ValidationResult:
    repairs: tuple[ValidationIssue, ...] = ()
    try:
        plan = validate_plan(raw, sources, workflow_id, allow_reorder=True, include_captions=include_captions)
    except PlanError:
        corrected, repairs = _repair(raw, sources)
        revision += bool(repairs)
        try:
            plan = validate_plan(
                corrected, sources, workflow_id, allow_reorder=True, include_captions=include_captions,
            )
        except PlanError as exc:
            return ValidationResult(None, revision, ValidationIssue(exc.code, str(exc), exc.index), repairs)

    # 偏好由当前授权决定如何确认，硬规则已在上面校验。
    total = sum(clip.end - clip.start for clip in plan.clips)
    preferences = []
    if abs(total - skill.target_s) > max(2, 0.2 * skill.target_s):
        preferences.append(ValidationIssue("TARGET_DURATION", f"方案约 {total:.1f} 秒，目标为 {skill.target_s} 秒"))
    if skill.pace == "fast" and any(clip.end - clip.start > 8 for clip in plan.clips):
        preferences.append(ValidationIssue("FAST_PACE", "紧凑节奏中包含超过 8 秒的镜头"))
    return ValidationResult(plan, revision, repairs=repairs, preferences=tuple(preferences))
