"""P0-06 / TC-06：真实 FFmpeg 全链路端到端测试（固定方案，不调用模型）。

覆盖「上传 -> 探测 -> 校验 -> 裁切拼接 -> 成片可读」这条完整链路，
与 tests/test_pipeline.py（替身编辑器）互补：这里真的跑 ffmpeg。
"""

import shutil
from pathlib import Path

import pytest

from core.pipeline import run_pipeline
from core.schemas import Upload
from core.workflow import PRESET_ID
from test_editor import _make_fixture, _probe

PLAN_FIXTURE = Path(__file__).with_name("fixtures") / "edit_plan.json"

requires_ffmpeg = pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
    reason="需要 FFmpeg 和 FFprobe",
)


@requires_ffmpeg
def test_e2e_fixed_plan_renders_playable_mp4(tmp_path):
    """一条固定方案从 run_pipeline 走到成片，成片参数与时长都要对。"""
    plan, sources = _make_fixture(tmp_path / "media")
    raw = PLAN_FIXTURE.read_text(encoding="utf-8")
    job_dir = tmp_path / "job"

    result = run_pipeline(
        [Upload(source.source_id, source.path) for source in sources],
        PRESET_ID,
        job_dir,
        analyze_plan=lambda *_: raw,
    )

    assert result.status == "success", result.error
    assert result.error is None
    assert result.plan == plan
    output = result.output_path
    assert output is not None and output.is_file()

    info = _probe(output)
    video = [stream for stream in info["streams"] if stream["codec_type"] == "video"]
    audio = [stream for stream in info["streams"] if stream["codec_type"] == "audio"]
    assert len(video) == 1 and len(audio) == 1
    assert video[0]["codec_name"] == "h264"
    assert (video[0]["width"], video[0]["height"]) == (1280, 720)
    assert audio[0]["codec_name"] == "aac"

    expected = sum(clip.end - clip.start for clip in plan.clips)
    assert abs(float(info["format"]["duration"]) - expected) <= 0.2

    # 任务目录里只应有成片，且没有渲染残片（输入文件由页面层负责落盘）。
    assert not list(job_dir.glob(".render-*"))
    assert not list(job_dir.glob("pending.mp4"))
    assert sorted(path.name for path in job_dir.iterdir()) == ["output.mp4"]


@requires_ffmpeg
def test_e2e_rejects_plan_beyond_source_duration(tmp_path):
    """越界方案在真实探测时长下被拒，且不会调用 ffmpeg 渲染。"""
    _, sources = _make_fixture(tmp_path / "media")
    too_long = sources[0].duration_s + 1.0
    raw = (
        '{"workflow_id": "campus_vlog_v1", "clips": ['
        f'{{"source_id": "{sources[0].source_id}", "start": 0.0, "end": {too_long:.3f}, '
        '"reason": "越界测试"}]}'
    )
    job_dir = tmp_path / "job"

    result = run_pipeline(
        [Upload(source.source_id, source.path) for source in sources],
        PRESET_ID,
        job_dir,
        analyze_plan=lambda *_: raw,
    )

    assert result.status == "error"
    assert "校验剪辑方案失败" in result.error
    assert "超出原片范围" in result.error
    assert not job_dir.exists() or not any(job_dir.rglob("output.mp4"))
