"""TC-04A/B：用固定方案检查公共管线的校验和错误映射。"""

import json
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from core import pipeline
from core.schemas import JobResult, Source, Upload
from core.workflow import PRESET_ID, load_workflow

PLAN = Path(__file__).with_name("fixtures") / "edit_plan.json"


@pytest.fixture
def probed_uploads(tmp_path, monkeypatch):
    uploads = [
        Upload("video_01", tmp_path / "z.mp4"),
        Upload("video_02", tmp_path / "a.mp4"),
    ]
    for upload in uploads:
        upload.path.touch()

    probe = Mock(side_effect=[
        subprocess.CompletedProcess(
            ["ffprobe"], 0,
            stdout=json.dumps({"streams": [{"index": 0, "codec_type": "video", "duration": duration}]}),
        )
        for duration in ("11.09", "5.6")
    ])
    monkeypatch.setattr(pipeline.subprocess, "run", probe)
    return uploads, probe


def test_tc_04a_uses_probe_durations_and_preserves_clip_order(probed_uploads, tmp_path, monkeypatch):
    uploads, probe = probed_uploads
    job_dir = tmp_path / "job"
    analyzer = Mock(return_value=PLAN.read_text(encoding="utf-8"))

    def render(plan, sources, directory):
        output = directory / "output.mp4"
        output.write_bytes(b"simulated MP4")
        return output

    editor = Mock(side_effect=render)
    monkeypatch.setattr(pipeline, "analyze", analyzer)
    monkeypatch.setattr(pipeline, "render", editor)
    result = pipeline.run_pipeline(uploads, PRESET_ID, job_dir)

    assert result.status == "success"
    assert result.output_path == job_dir / "output.mp4"
    assert result.error is None
    assert [clip.source_id for clip in result.plan.clips] == ["video_01", "video_02"]
    assert result.plan.clips[-1].end == 5.6
    sources, workflow, directory = analyzer.call_args.args
    assert sources == [
        Source(uploads[0].source_id, uploads[0].path.resolve(), 11.09, False, video_stream_index=0),
        Source(uploads[1].source_id, uploads[1].path.resolve(), 5.6, False, video_stream_index=0),
    ]
    assert workflow.workflow_id == PRESET_ID
    assert directory == job_dir
    assert [call.args[0][-1] for call in probe.call_args_list] == [
        str(upload.path.resolve()) for upload in uploads
    ]
    editor.assert_called_once_with(result.plan, sources, job_dir)


@pytest.mark.parametrize("change", [
    None,
    {"source_id": "unknown"},
    {"start": 3.5, "end": 3.5},
    {"start": -0.1},
    {"end": 12.0},
    {"end": float("nan")},
    {"end": float("inf")},
    "empty-clips",
])
def test_tc_04b_invalid_plan_never_calls_editor(change, probed_uploads, tmp_path, monkeypatch):
    uploads, _ = probed_uploads
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    if isinstance(change, dict):
        plan["clips"][0].update(change)
    elif change == "empty-clips":
        plan["clips"] = []
    analyzer = Mock(return_value="invalid" if change is None else json.dumps(plan))
    editor = Mock()
    monkeypatch.setattr(pipeline, "render", editor)
    job_dir = tmp_path / "job"

    result = pipeline.run_pipeline(uploads, PRESET_ID, job_dir, analyze_plan=analyzer)

    assert result.status == "error"
    assert "校验剪辑方案失败" in result.error
    assert result.output_path is None and result.plan is None
    editor.assert_not_called()
    assert not list(job_dir.iterdir())


def test_tc_04b_analyzer_timeout_never_calls_editor(probed_uploads, tmp_path, monkeypatch):
    uploads, _ = probed_uploads
    editor = Mock()
    monkeypatch.setattr(pipeline, "render", editor)
    analyzer = Mock(side_effect=TimeoutError("private service details"))

    result = pipeline.run_pipeline(uploads, PRESET_ID, tmp_path / "job", analyze_plan=analyzer)

    assert result.status == "error"
    assert result.error == "分析素材失败：等待结果超时，请重试"
    assert [source.source_id for source in result.sources] == ["video_01", "video_02"]
    editor.assert_not_called()


def test_prompt_override_reaches_real_analyzer_only(tmp_path, monkeypatch):
    """自定义提示词只透传给真实分析器；固定方案模式忽略它。"""
    uploads = [Upload("video_01", tmp_path / "z.mp4"), Upload("video_02", tmp_path / "a.mp4")]
    for upload in uploads:
        upload.path.touch()
    probe = Mock(return_value=subprocess.CompletedProcess(
        ["ffprobe"], 0,
        stdout=json.dumps({"streams": [{"index": 0, "codec_type": "video", "duration": "11.09"}]}),
    ))
    monkeypatch.setattr(pipeline.subprocess, "run", probe)
    calls = []

    def fake_analyze(sources, workflow, job_dir, prompt_override=None):
        calls.append(prompt_override)
        return PLAN.read_text(encoding="utf-8")

    def render(plan, sources, directory):
        output = directory / "output.mp4"
        output.write_bytes(b"simulated MP4")
        return output

    monkeypatch.setattr(pipeline, "analyze", fake_analyze)
    monkeypatch.setattr(pipeline, "render", render)

    pipeline.run_pipeline(uploads, PRESET_ID, tmp_path / "j1")
    pipeline.run_pipeline(uploads, PRESET_ID, tmp_path / "j2", prompt_override="只保留进球画面")
    assert calls == [None, "只保留进球画面"]

    stub = Mock(return_value=PLAN.read_text(encoding="utf-8"))
    pipeline.run_pipeline(
        uploads, PRESET_ID, tmp_path / "j3", analyze_plan=stub, prompt_override="不应到达",
    )
    assert calls == [None, "只保留进球画面"]
    # 精确参数断言：固定方案替身只收三个位置参数，prompt_override 不得透传。
    stub.assert_called_once_with(
        [
            Source("video_01", (tmp_path / "z.mp4").resolve(), 11.09, False, video_stream_index=0),
            Source("video_02", (tmp_path / "a.mp4").resolve(), 11.09, False, video_stream_index=0),
        ],
        load_workflow(PRESET_ID),
        tmp_path / "j3",
    )


def test_damaged_mp4_does_not_reach_analyzer(tmp_path, monkeypatch):
    upload = Upload("video_01", tmp_path / "broken.mp4")
    upload.path.write_bytes(b"broken content")
    probe = Mock(side_effect=subprocess.CalledProcessError(1, ["ffprobe"]))
    monkeypatch.setattr(pipeline.subprocess, "run", probe)
    analyzer = Mock()
    editor = Mock()
    monkeypatch.setattr(pipeline, "render", editor)

    result = pipeline.run_pipeline([upload], PRESET_ID, tmp_path / "job", analyze_plan=analyzer)

    assert result == JobResult(
        status="error", error="探测素材失败：素材 video_01 已损坏或无法作为 MP4 读取",
    )
    analyzer.assert_not_called()
    editor.assert_not_called()
