"""WP-03 页面与交互的离线测试：不调用 FFmpeg，也不访问真实模型。"""

from pathlib import Path

from streamlit.testing.v1 import AppTest

import app as ui

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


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
    at = AppTest.from_string(script).run()

    assert len(at.exception) == 0
    assert len(at.get("video")) == 1
    assert len(at.download_button) == 1
    assert len(at.dataframe) == 1


def test_error_result_has_no_download_entry():
    script = """
import app
from core.schemas import JobResult

app.render_result(JobResult(status="error", error="FFmpeg 执行失败，未生成成片"))
"""
    at = AppTest.from_string(script).run()

    assert len(at.exception) == 0
    assert at.error[0].value == "FFmpeg 执行失败，未生成成片"
    assert len(at.download_button) == 0


def test_page_loads_preset_and_uploader():
    at = AppTest.from_file(str(APP_PATH)).run()

    assert len(at.exception) == 0
    assert at.title[0].value == "校园 Vlog 智能剪辑"
    assert at.selectbox[0].value == "校园 Vlog 粗剪"
    assert len(at.file_uploader) == 1


def test_generate_without_upload_shows_error():
    at = AppTest.from_file(str(APP_PATH)).run()
    at.button[0].click().run()

    assert len(at.exception) == 0
    assert "请先上传" in at.error[0].value
    assert len(at.download_button) == 0


def test_generate_with_two_same_name_files_keeps_upload_order(tmp_path, monkeypatch):
    """TC-01：两个同名 MP4 分别映射，且顺序与上传顺序一致。"""
    monkeypatch.setenv("AICLIP_OUTPUT_DIR", str(tmp_path))
    at = AppTest.from_file(str(APP_PATH)).run()
    at.file_uploader[0].set_value(
        [("clip.mp4", b"first", "video/mp4"), ("clip.mp4", b"second", "video/mp4")]
    ).run()
    at.button[0].click().run()

    assert len(at.exception) == 0
    assert len(at.success) == 1
    text = " ".join(markdown.value for markdown in at.markdown)
    assert "video_01、video_02" in text

    job_dirs = [path for path in tmp_path.iterdir() if path.is_dir()]
    assert len(job_dirs) == 1
    saved = sorted(path.name for path in (job_dirs[0] / "input").iterdir())
    assert saved == ["video_01.mp4", "video_02.mp4"]
    assert (job_dirs[0] / "input" / "video_01.mp4").read_bytes() == b"first"
    assert (job_dirs[0] / "input" / "video_02.mp4").read_bytes() == b"second"
