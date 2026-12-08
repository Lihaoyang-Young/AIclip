"""WP-03 页面与交互的离线测试：不调用 FFmpeg，也不访问真实模型。"""

import array
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import app as ui
import core.pipeline as pipeline_mod
import core.workspace as workspace_mod
from core.creation import ASSESSMENT_CONTRACT
from test_editor import _make_fixture, _media, _probe
from test_workspace import _assessment, _edit

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
# AppTest 单次运行的默认超时只有 3 秒，冷启动会误判为超时，这里放宽。
TIMEOUT = 10


class FakeFile:
    """模拟 st.file_uploader 返回的上传文件对象。"""

    def __init__(self, name: str, payload: bytes = b"fake-mp4") -> None:
        self.name = name
        self._payload = payload

    def getbuffer(self) -> memoryview:
        return memoryview(self._payload)


def test_uploads_follow_upload_order(tmp_path):
    uploads = ui.build_uploads([FakeFile("b.mp4"), FakeFile("a.mp4")], tmp_path)

    assert [upload.source_id for upload in uploads] == ["video_01", "video_02"]
    assert [upload.path.name for upload in uploads] == ["video_01.mp4", "video_02.mp4"]
    assert uploads[0].path.read_bytes() == b"fake-mp4"


def test_same_name_uploads_do_not_overwrite_each_other(tmp_path):
    uploads = ui.build_uploads(
        [FakeFile("clip.mp4", b"first"), FakeFile("clip.mp4", b"second")], tmp_path
    )

    assert uploads[0].path != uploads[1].path
    assert uploads[0].path.read_bytes() == b"first"
    assert uploads[1].path.read_bytes() == b"second"


def test_empty_upload_list_is_rejected():
    assert ui.check_files([]) is not None


def test_empty_file_is_rejected():
    message = ui.check_files([FakeFile("broken.mp4", b"")])

    assert message is not None
    assert "broken.mp4" in message


def test_success_result_renders_preview_download_and_reasons(tmp_path):
    """TC-05A 渲染 + TC-08：理由与片段逐项对应，并标注为 AI 建议。"""
    video = tmp_path / "result.mp4"
    video.write_bytes(b"fake-mp4")
    script = f"""
import app
from pathlib import Path
from core.schemas import Clip, EditPlan, JobResult

plan = EditPlan(
    "campus_vlog_v1",
    (
        Clip("video_01", 3.5, 7.8, "保留完整投篮动作"),
        Clip("video_02", 1.2, 5.6, "保留连续的校园道路镜头"),
    ),
)
app.render_result(
    JobResult(status="success", output_path=Path({str(video)!r}), plan=plan)
)
"""
    at = AppTest.from_string(script, default_timeout=TIMEOUT).run()

    assert len(at.exception) == 0
    assert len(at.get("video")) == 1
    # 用 at.get() 取组件：AppTest 的 download_button 属性访问器是较新版本才有的，
    # 而 requirements.txt 允许 1.43，那里只有通用访问器。
    buttons = at.get("download_button")
    assert len(buttons) == 1
    # 下载按钮必须关闭点击重跑，否则重跑会重新注册媒体文件、打断浏览器下载。
    assert buttons[0].proto.ignore_rerun is True

    table = at.table[0].value
    assert list(table["序号"]) == [1, 2]
    assert list(table["素材"]) == ["video_01", "video_02"]
    assert list(table["理由"]) == ["保留完整投篮动作", "保留连续的校园道路镜头"]

    caption = " ".join(item.value for item in at.caption)
    assert "AI 生成" in caption
    assert "仅供参考" in caption


def test_mock_plan_is_labelled_as_sample():
    """模拟结果必须标成固定样例，不能被读成 AI 建议。"""
    script = """
import app
from core.schemas import Clip, EditPlan, JobResult

plan = EditPlan("campus_vlog_v1", (Clip("video_01", 3.5, 7.8, "固定样例理由"),))
app.render_result(JobResult(status="success", plan=plan), app.MODE_MOCK)
"""
    at = AppTest.from_string(script, default_timeout=TIMEOUT).run()

    assert len(at.exception) == 0
    assert at.subheader[0].value == "固定样例剪辑方案"
    captions = " ".join(item.value for item in at.caption)
    assert "不代表 AI 分析结果" in captions
    assert "AI 生成" not in captions


def test_error_result_has_no_download_entry():
    """TC-05B：失败任务不提供下载入口。"""
    script = """
import app
from core.schemas import JobResult

app.render_result(JobResult(status="error", error="FFmpeg 执行失败，未生成成片"))
"""
    at = AppTest.from_string(script, default_timeout=TIMEOUT).run()

    assert len(at.exception) == 0
    assert at.error[0].value == "FFmpeg 执行失败，未生成成片"
    assert len(at.get("download_button")) == 0


def test_page_loads_preset_and_uploader():
    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()

    assert len(at.exception) == 0
    assert at.title[0].value == "校园 Vlog 智能剪辑"
    assert at.selectbox[0].value == "campus"
    assert len(at.file_uploader) == 1
    assert len(at.text_area) == 1
    assert at.text_area[0].value == ""


def test_generate_without_upload_shows_error():
    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    at.button[0].click().run()

    assert len(at.exception) == 0
    assert "请先上传" in at.error[0].value
    assert len(at.get("download_button")) == 0


def test_generate_with_two_same_name_files_keeps_upload_order(tmp_path, monkeypatch):
    """TC-01：两个同名 MP4 分别映射，且顺序与上传顺序一致。"""
    monkeypatch.setenv("AICLIP_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv(ui.MOCK_ENV, "1")
    monkeypatch.delenv("AICLIP_PLAN_FILE", raising=False)
    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    at.file_uploader[0].set_value(
        [("clip.mp4", b"first", "video/mp4"), ("clip.mp4", b"second", "video/mp4")]
    ).run()
    at.button[0].click().run()

    assert len(at.exception) == 0
    assert len(at.success) == 1
    assert "video_01、video_02" in " ".join(item.value for item in at.markdown)

    job_dirs = [path for path in tmp_path.iterdir() if path.is_dir()]
    assert len(job_dirs) == 1
    saved = sorted(path.name for path in (job_dirs[0] / "input").iterdir())
    assert saved == ["video_01.mp4", "video_02.mp4"]
    assert (job_dirs[0] / "input" / "video_01.mp4").read_bytes() == b"first"
    assert (job_dirs[0] / "input" / "video_02.mp4").read_bytes() == b"second"


def test_generate_success_shows_completed_status(tmp_path, monkeypatch):
    """TC-07：任务结束时状态显示成功。"""
    monkeypatch.setenv("AICLIP_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv(ui.MOCK_ENV, "1")
    monkeypatch.delenv("AICLIP_PLAN_FILE", raising=False)
    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    at.file_uploader[0].set_value([("a.mp4", b"payload", "video/mp4")]).run()
    at.button[0].click().run()

    assert len(at.exception) == 0
    status = at.get("status")[0]
    assert status.label == "生成完成"
    assert status.state == "complete"


def test_generate_failure_shows_failed_status_and_no_download(tmp_path, monkeypatch):
    """TC-07 + TC-05B：失败任务显示失败状态、可读错误，且没有下载入口。"""
    failure = tmp_path / "error_result.json"
    failure.write_text(
        json.dumps({"status": "error", "error": "FFmpeg 执行失败，未生成成片"}, ensure_ascii=False),
        encoding="utf-8",
    )
    monkeypatch.setenv("AICLIP_OUTPUT_DIR", str(tmp_path))
    monkeypatch.setenv(ui.MOCK_ENV, "1")
    monkeypatch.delenv("AICLIP_PLAN_FILE", raising=False)
    monkeypatch.setenv("AICLIP_MOCK_RESULT", str(failure))
    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    at.file_uploader[0].set_value([("a.mp4", b"payload", "video/mp4")]).run()
    at.button[0].click().run()

    assert len(at.exception) == 0
    status = at.get("status")[0]
    assert status.label == "生成失败"
    assert status.state == "error"
    assert at.error[0].value == "FFmpeg 执行失败，未生成成片"
    assert len(at.get("download_button")) == 0


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="需要 FFmpeg 和 FFprobe",
)
def test_fixed_plan_renders_and_failed_retry_keeps_previous_output(tmp_path, monkeypatch):
    """同任务重试保留原片和成片，新任务独立。"""
    _, sources = _make_fixture(tmp_path / "media")
    job_root = tmp_path / "jobs"
    monkeypatch.setenv("AICLIP_OUTPUT_DIR", str(job_root))
    monkeypatch.setenv("AICLIP_PLAN_FILE", str(APP_PATH.parent / "tests/fixtures/edit_plan.json"))
    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    at.file_uploader[0].set_value([
        (source.path.name, source.path.read_bytes(), "video/mp4") for source in sources
    ]).run()
    at.button[0].click().run()

    assert not at.exception
    assert [heading.value for heading in at.subheader] == ["素材", "固定剪辑方案"]
    assert list(at.table[0].value["素材"]) == ["video_01", "video_02"]
    assert list(at.table[0].value["原声音轨"]) == ["有", "无"]
    buttons = at.get("download_button")
    assert len(at.get("video")) == len(buttons) == 1
    assert buttons[0].proto.ignore_rerun is True
    output = at.session_state["result"].output_path
    original_task = at.session_state["upload_task"]
    original_bytes = output.read_bytes()
    assert float(_probe(output)["format"]["duration"]) == pytest.approx(8.7, abs=0.2)

    run = subprocess.run

    def fail_concat(command, **kwargs):
        if command[0] == "ffmpeg" and "concat" in command:
            Path(command[-1]).write_bytes(b"partial output")
            return run([*command[:-1], "-wp02_invalid_option", command[-1]], **kwargs)
        return run(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", fail_concat)
    at.button[0].click().run()

    assert not at.exception
    assert "渲染成片失败" in at.error[0].value
    assert len(at.get("video")) == len(at.get("download_button")) == 1
    assert "上次成功的成片" in [heading.value for heading in at.subheader]
    assert at.session_state["upload_task"] == original_task
    assert at.session_state["result"].output_path is None
    assert output.read_bytes() == original_bytes
    assert list(job_root.rglob("output.mp4")) == [output]
    assert not list(job_root.rglob(".render-*"))

    at.button[1].click().run()
    assert not at.exception and not at.get("video")
    assert not at.file_uploader[0].value
    at.file_uploader[0].set_value([
        (source.path.name, source.path.read_bytes(), "video/mp4") for source in sources
    ]).run()
    at.button[0].click().run()
    assert not at.exception and not at.get("video")
    assert at.session_state["upload_task"].directory != original_task.directory
    assert len(list(job_root.iterdir())) == 2
    assert output.read_bytes() == original_bytes


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="需要 FFmpeg 和 FFprobe",
)
def test_real_mode_routes_to_analyzer(tmp_path, monkeypatch):
    """不设 AICLIP_USE_MOCK 时必须走真实管线，而不是固定模拟结果。"""
    monkeypatch.setenv("AICLIP_OUTPUT_DIR", str(tmp_path))
    monkeypatch.delenv(ui.MOCK_ENV, raising=False)
    monkeypatch.delenv("AICLIP_PLAN_FILE", raising=False)
    _, sources = _make_fixture(tmp_path / "media")

    called = []

    def fake_analyze(sources, workflow, job_dir, *, allow_reorder):
        assert allow_reorder
        called.append(workflow.workflow_id)
        raise RuntimeError("模拟：模型服务不可用")

    # 管线在调用时读模块全局 analyze，替换后即可离线验证「是否走了真实路径」。
    monkeypatch.setattr(pipeline_mod, "analyze", fake_analyze)

    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    at.radio[0].set_value("快速粗剪").run()
    at.file_uploader[0].set_value([
        (source.path.name, source.path.read_bytes(), "video/mp4") for source in sources
    ]).run()
    at.button[0].click().run()

    assert not at.exception
    assert called == ["campus_vlog_v1"]
    status = at.get("status")[0]
    assert status.label == "生成失败"
    assert "分析素材失败" in at.error[0].value
    assert not at.get("download_button")


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="需要 FFmpeg 和 FFprobe",
)
def test_custom_prompt_is_forwarded_and_blank_means_preset(tmp_path, monkeypatch):
    """自定义提示词透传到真实分析器；留空时为 None（预置提示词）。"""
    monkeypatch.setenv("AICLIP_OUTPUT_DIR", str(tmp_path))
    monkeypatch.delenv(ui.MOCK_ENV, raising=False)
    monkeypatch.delenv("AICLIP_PLAN_FILE", raising=False)
    _, sources = _make_fixture(tmp_path / "media")
    seen = []

    def fake_analyze(sources, workflow, job_dir, prompt_override=None, *, allow_reorder, target_total_s=None):
        assert allow_reorder
        seen.append((prompt_override, target_total_s))
        raise RuntimeError("模拟：记录后中止")

    monkeypatch.setattr(pipeline_mod, "analyze", fake_analyze)
    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    at.radio[0].set_value("快速粗剪").run()
    at.file_uploader[0].set_value([
        (source.path.name, source.path.read_bytes(), "video/mp4") for source in sources
    ]).run()
    at.button[0].click().run()
    assert seen == [(None, None)]

    at.text_area[0].set_value("  只保留投篮镜头  ").run()
    at.number_input(key="target-total").set_value(12).run()
    at.button[0].click().run()
    assert seen == [(None, None), ("只保留投篮镜头", 12)]


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="需要 FFmpeg 和 FFprobe",
)
def test_export_reordered_clips_with_subtitles_music_and_fade(tmp_path, monkeypatch):
    _, sources = _make_fixture(tmp_path / "media")
    plan = json.loads((APP_PATH.parent / "tests/fixtures/edit_plan.json").read_text(encoding="utf-8"))
    plan["clips"].reverse()
    plan["captions"] = [
        {"source_id": "video_01", "start": 3, "end": 4.5, "text": "第一句中文对白"},
        {"source_id": "video_02", "start": 1, "end": 2, "text": "这里没有原声音轨"},
    ]
    plan_file = tmp_path / "plan.json"
    plan_file.write_text(json.dumps(plan), encoding="utf-8")
    music = tmp_path / "music.wav"
    _media("ffmpeg", "-f", "lavfi", "-i", "sine=frequency=330:duration=1", str(music))
    monkeypatch.setenv("AICLIP_OUTPUT_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("AICLIP_PLAN_FILE", str(plan_file))

    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    at.file_uploader[0].set_value([
        (source.path.name, source.path.read_bytes(), "video/mp4") for source in sources
    ])
    for key in ("subtitles", "fade", "enable-music"):
        at.checkbox(key=key).check()
    at.run()
    at.file_uploader[1].set_value(("music.wav", music.read_bytes(), "audio/wav")).run()
    at.button[0].click().run()

    assert not at.exception and not at.error
    result = at.session_state["result"]
    assert [clip.source_id for clip in result.plan.clips] == ["video_02", "video_01"]
    assert "00:00:04.400 --> 00:00:05.400\n第一句中文对白" in result.subtitles_vtt
    assert "这里没有原声音轨" not in result.subtitles_vtt
    assert len(at.get("video")) == 1
    info = _probe(result.output_path)
    assert [stream["codec_name"] for stream in info["streams"]] == ["h264", "aac"]
    assert float(info["format"]["duration"]) == pytest.approx(8.7, abs=0.04)
    for time, expected in (("5.0", True), ("6.0", False)):
        frame = _media(
            "ffmpeg", "-ss", time, "-i", str(result.output_path), "-frames:v", "1",
            "-vf", "crop=1280:90:0:630,format=gray", "-f", "rawvideo", "-",
        )
        assert (sum(pixel > 220 for pixel in frame) > 20) is expected
    pixels = []
    for time in ("0.2", "4.4", "4.8"):
        pixels.append(_media(
            "ffmpeg", "-ss", time, "-i", str(result.output_path), "-frames:v", "1",
            "-vf", "crop=2:2:(iw-2)/2:(ih-2)/2", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        )[:3])
    assert pixels[0][2] > 200 and max(pixels[1]) < 30 and pixels[2][0] > 200
    samples = array.array("h", _media("ffmpeg", "-i", str(result.output_path), "-ac", "1", "-f", "s16le", "-"))
    assert max(samples[96_000:120_000]) > 300  # 配乐在静音素材上循环。
    assert max(samples[240_000:264_000]) > 2_000  # 有声素材仍有原声。

    at.file_uploader[1].set_value(("corrupt.wav", b"broken audio", "audio/wav")).run()
    at.checkbox(key="keep-original").uncheck()
    plan["captions"] = []
    plan_file.write_text(json.dumps(plan), encoding="utf-8")
    at.button[0].click().run()
    assert not at.exception and not at.error
    fallback = at.session_state["result"]
    assert fallback.subtitles_vtt is None
    assert any("配乐不存在或无法读取" in warning.value for warning in at.warning)
    assert any("未得到可用对白字幕" in warning.value for warning in at.warning)
    assert len(at.get("download_button")) == 1
    muted = array.array("h", _media("ffmpeg", "-i", str(fallback.output_path), "-ac", "1", "-f", "s16le", "-"))
    assert max(map(abs, muted)) < 30


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="需要 FFmpeg 和 FFprobe",
)
def test_workspace_reassesses_after_chat_and_keeps_previous_mp4(tmp_path, monkeypatch):
    _, sources = _make_fixture(tmp_path / "media")
    from core.scene import load_skills

    campus = load_skills()["campus"]
    prompts = []

    def model(sources, workflow, folder, *, prompt_override, response_contract=None, **kwargs):
        prompts.append(prompt_override)
        if response_contract == ASSESSMENT_CONTRACT:
            assessment = json.loads(_assessment(campus, source_id=sources[-1].source_id, missing=len(sources) < 3))
            assessment["steps"][0]["fallback"] = "可补拍一段更清楚的开场全景"
            if len(sources) == 3 and "上一次评估未通过" not in prompt_override:
                assessment["steps"][-1]["node"] = "结果收尾"
            return json.dumps(assessment)
        return _edit(sources[0].source_id, end=2)

    monkeypatch.setattr(workspace_mod, "analyze", model)
    monkeypatch.setenv("AICLIP_OUTPUT_DIR", str(tmp_path / "jobs"))
    monkeypatch.delenv("AICLIP_PLAN_FILE", raising=False)
    monkeypatch.delenv(ui.MOCK_ENV, raising=False)
    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    at.file_uploader[0].set_value([
        (source.path.name, source.path.read_bytes(), "video/mp4") for source in sources
    ]).run()

    def click(label):
        next(button for button in at.button if button.label == label).click().run()
        assert not at.exception and not at.error

    click("评估素材")
    assert any("结果或收尾缺少素材" in warning.value for warning in at.warning)
    assert any("可补拍一段更清楚的开场全景" in caption.value for caption in at.caption)
    assert not at.get("video")
    click("确认创作计划")
    click("确认开剪")
    assert at.get("video") and at.get("download_button")
    job = at.session_state["workspace"]
    first = job.last_success.output_path
    assert float(_probe(first)["format"]["duration"]) == pytest.approx(2, abs=0.04)

    at.chat_input[0].set_value("补拍已上传，请补全活动收尾。").run()
    assert not at.exception
    assert job.creation is None and job.last_success.output_path == first
    uploader = at.file_uploader[0]
    existing_records = [(file.file_id, file.name, file.getvalue(), file.type) for file in uploader.value]
    uploader.set_value([("ending.mp4", sources[-1].path.read_bytes(), "video/mp4")])
    # 保留前两份的上传 ID，模拟浏览器在多选控件中追加一份素材。
    uploader._files[:0] = existing_records
    at.run()
    click("评估素材")
    assert "补拍已上传" in prompts[-1]
    assert "上一次评估未通过" in prompts[-1]
    assert not any("缺少素材" in warning.value for warning in at.warning)
    assert [source.source_id for source in job.sources] == ["video_01", "video_02", "video_03"]
    assert job.creation.steps[-1].source_ids == ("video_03",)
    assert job.creation.revision > job.artifact_revision
    assert job.last_success.output_path == first


def test_switching_to_auto_continues_pending_workspace(tmp_path, monkeypatch):
    from core.scene import load_skills
    from core.schemas import JobResult, Source

    def model(sources, workflow, folder, *, response_contract=None, **kwargs):
        return _assessment(load_skills()["campus"]) if response_contract == ASSESSMENT_CONTRACT else _edit()

    def publish(plan, sources, folder, options, **kwargs):
        output = folder / "output.mp4"
        output.write_bytes(b"test video")
        return JobResult("success", output, plan)

    monkeypatch.setattr(workspace_mod, "analyze", model)
    monkeypatch.setattr(workspace_mod, "publish_plan", publish)
    monkeypatch.setattr(workspace_mod, "probe_uploads", lambda uploads: [
        Source(item.source_id, item.path, 2) for item in uploads
    ])
    monkeypatch.setenv("AICLIP_OUTPUT_DIR", str(tmp_path))
    monkeypatch.delenv("AICLIP_PLAN_FILE", raising=False)
    monkeypatch.delenv(ui.MOCK_ENV, raising=False)
    at = AppTest.from_file(str(APP_PATH), default_timeout=TIMEOUT).run()
    at.file_uploader[0].set_value([("a.mp4", b"test", "video/mp4")]).run()
    next(button for button in at.button if button.label == "评估素材").click().run()
    assert at.session_state["workspace"].stage == "creation_review"
    at.selectbox(key="authorization").set_value("auto").run()
    job = at.session_state["workspace"]
    assert not at.exception and not at.error
    assert job.stage == "complete" and at.get("download_button")
    assert [event["action"] for event in job.events if event.get("automatic")] == ["creation", "cut"]


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="需要 FFmpeg 和 FFprobe",
)
def test_longer_audio_does_not_extend_the_video_cut_range(tmp_path):
    video = tmp_path / "uneven.mp4"
    _media(
        "ffmpeg", "-f", "lavfi", "-i", "color=s=160x90:d=1", "-f", "lavfi",
        "-i", "sine=duration=4", "-c:v", "libx264", "-c:a", "aac", str(video),
    )
    from core.schemas import Upload
    from core.workflow import PRESET_ID

    def proposal(start, end):
        data = json.loads(_edit(end=end))
        data["clips"][0]["start"] = start
        return lambda *_: json.dumps(data)

    assert float(_probe(video)["format"]["duration"]) == 4
    uploads = [Upload("video_01", video)]
    for start in (0.5, 2.5):
        result = pipeline_mod.run_pipeline(
            uploads, PRESET_ID, tmp_path / f"bad-{start}", analyze_plan=proposal(start, 3.5),
        )
        assert result.sources[0].duration_s == pytest.approx(1)
        assert result.status == "error" and "校验剪辑方案" in result.error
    result = pipeline_mod.run_pipeline(
        uploads, PRESET_ID, tmp_path / "valid", analyze_plan=proposal(0.5, 1),
    )
    assert result.status == "success"
    assert float(_probe(result.output_path)["format"]["duration"]) == pytest.approx(0.5, abs=0.04)


@pytest.mark.skipif(
    not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="需要 FFmpeg 和 FFprobe",
)
def test_proxy_and_render_use_same_video_track(tmp_path):
    from core.analyzer import build_proxy
    from core.schemas import Upload
    from core.workflow import PRESET_ID

    video = tmp_path / "dual.mp4"
    _media(
        "ffmpeg", "-f", "lavfi", "-i", "color=red:s=160x90:d=1",
        "-f", "lavfi", "-i", "color=blue:s=320x180:d=4",
        "-map", "0:v", "-map", "1:v", "-disposition:v:0", "0", "-disposition:v:1", "default",
        "-c:v", "libx264", str(video),
    )
    info = _probe(video)
    assert info["streams"][1]["disposition"]["default"] == 1
    proxies = []

    def proposal(sources, workflow, folder):
        assert sources[0].video_stream_index == 0
        assert sources[0].video_duration_s == pytest.approx(1)
        proxies.append(build_proxy(sources[0], folder))
        data = json.loads(_edit(end=0.75))
        data["clips"][0]["start"] = 0.25
        return json.dumps(data)

    result = pipeline_mod.run_pipeline(
        [Upload("video_01", video)], PRESET_ID, tmp_path / "job", analyze_plan=proposal,
    )
    assert result.status == "success", result.error
    for path in (proxies[0], result.output_path):
        rgb = _media(
            "ffmpeg", "-i", str(path), "-frames:v", "1", "-vf", "scale=1:1",
            "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
        )
        assert rgb[0] > 200 and rgb[2] < 30
