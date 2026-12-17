"""Independent negative probes for TimelineRenderer._audit_normalized_output.

This is reviewer evidence code only. It does not alter the product or formal tests.
"""
from __future__ import annotations

from copy import deepcopy
import json
import math
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import server.timeline_render as timeline_render
from server.services import ServiceError

ROOT = Path(__file__).resolve().parent
EXPECTED = 96_000
DATA_PACKETS = math.ceil(EXPECTED / 1024)
DISCARD = DATA_PACKETS * 1024 - EXPECTED


def packets() -> list[dict]:
    result = [{
        "pts": -1024, "duration": 1024,
        "side_data_list": [{"skip_samples": 1024, "discard_padding": 0}],
    }]
    for index in range(1, DATA_PACKETS + 1):
        packet = {"pts": (index - 1) * 1024, "duration": 1024}
        if index == DATA_PACKETS:
            packet["side_data_list"] = [{"skip_samples": 0, "discard_padding": DISCARD}]
        result.append(packet)
    return result


def stream() -> dict:
    return {
        "codec_type": "audio", "codec_name": "aac", "sample_rate": "48000",
        "channels": 2, "initial_padding": 1024, "duration_ts": EXPECTED,
    }


def invoke(packet_data: list[dict], audio: dict, decode_returns=None) -> dict:
    renderer = object.__new__(timeline_render.TimelineRenderer)
    if decode_returns is None:
        decode_returns = [(EXPECTED, "same-pcm"), (EXPECTED, "same-pcm")]

    def fake_run(program, stage, args, **kwargs):
        assert program == "ffprobe"
        if stage == "核验归一化音频包":
            return json.dumps({"streams": [audio]})
        assert stage == "核验归一化AAC包时序"
        return json.dumps({"packets": packet_data})

    with patch.object(renderer, "_decode_stream_facts", side_effect=decode_returns), \
            patch.object(timeline_render, "_run", side_effect=fake_run):
        return renderer._audit_normalized_output(
            ROOT / "final.mp4", ROOT / "source.m4a", EXPECTED,
            SimpleNamespace(cancel_event=None),
        )


def changed(name: str, mutate, *, valid=False, decode_returns=None) -> dict:
    packet_data = packets()
    audio = stream()
    mutate(packet_data, audio)
    try:
        facts = invoke(packet_data, audio, decode_returns)
    except ServiceError as error:
        assert not valid, f"{name}: unexpected rejection: {error.code}: {error.message}"
        assert error.status_code == 422 and error.code == "invalid_artifact"
        return {"case": name, "expected": "reject", "actual": "reject",
                "status_code": error.status_code, "code": error.code, "message": error.message,
                "passed": True}
    assert valid, f"{name}: invalid input was accepted"
    assert facts["decoded_samples"] == facts["presented_end_samples"] == EXPECTED
    return {"case": name, "expected": "accept", "actual": "accept",
            "last_packet_duration": facts["last_packet_duration"],
            "last_packet_duration_mode": facts["last_packet_duration_mode"],
            "last_discard_padding": facts["last_discard_padding"],
            "presented_end_samples": facts["presented_end_samples"], "passed": True}


def no_change(_packets, _audio):
    return None


results = [
    changed("valid_full_with_discard", lambda p, a: no_change(p, a), valid=True),
    changed("valid_trimmed", lambda p, a: p[-1].__setitem__("duration", 768), valid=True),
]
for duration in [0, 1, 767, 769, 1023, 1025]:
    results.append(changed(
        f"reject_tail_duration_{duration}",
        lambda p, a, value=duration: p[-1].__setitem__("duration", value),
    ))
results.extend([
    changed("reject_first_pts", lambda p, a: p[0].__setitem__("pts", 0)),
    changed("reject_pts_jump", lambda p, a: p[2].__setitem__("pts", p[2]["pts"] + 1)),
    changed("reject_first_priming", lambda p, a: p[0]["side_data_list"][0].__setitem__("skip_samples", 1023)),
    changed("reject_stream_initial_padding", lambda p, a: a.__setitem__("initial_padding", 0)),
    changed("reject_stream_duration_ts", lambda p, a: a.__setitem__("duration_ts", EXPECTED + 1)),
    changed("reject_last_discard", lambda p, a: p[-1]["side_data_list"][0].__setitem__("discard_padding", DISCARD - 1)),
    changed("reject_middle_discard", lambda p, a: p[2].__setitem__("side_data_list", [{"skip_samples": 0, "discard_padding": 1}])),
    changed("reject_middle_skip", lambda p, a: p[2].__setitem__("side_data_list", [{"skip_samples": 1, "discard_padding": 0}])),
    changed("reject_packet_count", lambda p, a: p.pop()),
    changed("reject_pcm_hash_mismatch", no_change,
            decode_returns=[(EXPECTED, "final-hash"), (EXPECTED, "source-hash")]),
    changed("reject_final_decoded_count", no_change,
            decode_returns=[(EXPECTED - 1, "same-pcm"), (EXPECTED, "same-pcm")]),
    changed("reject_source_decoded_count", no_change,
            decode_returns=[(EXPECTED, "same-pcm"), (EXPECTED - 1, "same-pcm")]),
])
assert len(results) == 20
assert all(item["passed"] for item in results)
payload = {"expected_samples": EXPECTED, "expected_discard": DISCARD,
           "cases": results, "passed": len(results), "failed": 0}
(ROOT / "validation-audit.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
print(json.dumps(payload, indent=2, ensure_ascii=False))
