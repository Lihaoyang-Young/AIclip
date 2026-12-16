"""Source-space recovery cache and per-snapshot projection (no Provider/DB I/O)."""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from typing import Any

from server.timeline_models import Timeline, TimelineClip, source_duration_to_timeline_us

CACHE_KEY = "legacy_subtitle_recovery"


def _union(intervals: list[list[int]]) -> list[list[int]]:
    result: list[list[int]] = []
    for start, end in sorted(intervals):
        if start >= end:
            continue
        if result and start <= result[-1][1]:
            result[-1][1] = max(end, result[-1][1])
        else:
            result.append([start, end])
    return result


def _missing(start: int, end: int, covered: list[list[int]]) -> list[list[int]]:
    result = []
    for left, right in _union(covered):
        if left > start:
            result.append([start, min(left, end)])
        start = max(start, right)
        if start >= end:
            break
    if start < end:
        result.append([start, end])
    return result


def merge_cache(previous: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Keep earlier transcript; only import incoming text over new coverage.

    Successful empty transcript still contributes coverage, unlike failed ASR.
    This also avoids duplicate cues when an explicit later recovery covers a
    superset of a previously processed selection.
    """
    coverage = deepcopy(previous.get("coverage", {}))
    captions = deepcopy(previous.get("captions", []))
    for row in incoming.get("captions", []):
        for start, end in _missing(row["start"], row["end"], coverage.get(row["asset_id"], [])):
            captions.append({**row, "start": start, "end": end})
    for asset_id, intervals in incoming.get("coverage", {}).items():
        coverage[asset_id] = _union([*coverage.get(asset_id, []), *intervals])
    return {"version": 1, "coverage": coverage, "captions": captions}


def project_recovery(
    snapshot: Timeline, incoming: dict[str, Any], recovery_metadata: dict[str, Any],
) -> Timeline:
    """Overlay system captions onto this snapshot's actual video instances.

    Existing cues are never replaced: explicit text/time edits and their undo
    state remain authoritative. Previously emitted-but-now-absent IDs represent
    an explicit deletion and must not be resurrected by another recovery.
    """
    result = snapshot.model_copy(deep=True)
    previous = result.metadata.get(CACHE_KEY, {})
    cache = merge_cache(previous, incoming)
    prior_ids = set(previous.get("cue_ids", []))
    ids = {clip.id for track in result.tracks for clip in track.clips}
    groups = {clip.linked_group_id for track in result.tracks for clip in track.clips}
    emitted = set(prior_ids)
    subtitles = next(track for track in result.tracks if track.role == "subtitle")
    gaps = []
    for video in (clip for track in result.tracks if track.kind == "video" for clip in track.clips):
        for start, end in _missing(
            video.source_in, video.source_out, cache["coverage"].get(video.asset_id, []),
        ):
            gaps.append({"clip_id": video.id, "asset_id": video.asset_id,
                         "source_in": start, "source_out": end})
        for caption in cache["captions"]:
            if caption["asset_id"] != video.asset_id:
                continue
            start = max(video.source_in, caption["start"])
            end = min(video.source_out, caption["end"])
            if start >= end:
                continue
            rate = video.playback_rate
            local_start = ((start - video.source_in) * rate.den + rate.num // 2) // rate.num
            identity = json.dumps(
                [video.id, video.asset_id, caption["start"], caption["end"], caption["text"]],
                ensure_ascii=False, separators=(",", ":"),
            )
            cue_id = "clip-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
            emitted.add(cue_id)
            if cue_id in ids or cue_id in prior_ids:
                continue
            if video.linked_group_id is None:
                # A current-only replacement may intentionally detach old audio.
                # Link only this parent and its new recovery cue; never collect
                # null groups or revive the old source's independent group.
                index = 0
                while True:
                    seed = f"recovery:{video.id}:{video.asset_id}:{index}"
                    group = "link-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:24]
                    if group not in groups:
                        break
                    index += 1
                video.linked_group_id = group
                groups.add(group)
            subtitles.clips.append(TimelineClip(
                id=cue_id, asset_id=video.asset_id, source=video.source,
                track_id=subtitles.id, source_in=start, source_out=end,
                timeline_start=video.timeline_start + local_start,
                duration_us=source_duration_to_timeline_us(start, end, rate), playback_rate=rate,
                linked_group_id=video.linked_group_id, text=caption["text"], provenance="asr",
            ))
            ids.add(cue_id)
    result.metadata.update({
        key: deepcopy(recovery_metadata[key]) for key in (
            "legacy_subtitle_input_hash", "legacy_subtitle_revision",
        ) if key in recovery_metadata
    })
    result.metadata["warnings"] = list(dict.fromkeys([
        *result.metadata.get("warnings", []), *recovery_metadata.get("warnings", []),
    ]))
    result.metadata[CACHE_KEY] = {**cache, "cue_ids": sorted(emitted)}
    result.metadata["legacy_subtitle_recovery_gaps"] = gaps
    result.metadata["legacy_subtitles_pending"] = bool(gaps)
    result.metadata["asr_subtitles_imported"] = any(
        clip.provenance == "asr" for clip in subtitles.clips
    )
    return Timeline.model_validate(result.model_dump(mode="json"))
