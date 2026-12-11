"""P0-05 的 FFmpeg 成片及失败清理验收。"""

import array
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.editor import _render_segment, _run, render, render_with_options
from core.schemas import Clip, EditPlan, PlanError, RenderOptions, Source, validate_plan
from core.workflow import PRESET_ID

_FIXTURE = Path(__file__).with_name("fixtures") / "edit_plan.json"


def _media(program: str, *args: str) -> bytes:
    return subprocess.run(
        [program, "-v", "error", *args], check=True, capture_output=True,
    ).stdout


def _probe(path: Path) -> dict:
    return json.loads(_media("ffprobe", "-show_streams", "-show_format", "-of", "json", str(path)))


def _make_fixture(directory: Path) -> tuple[EditPlan, list[Source]]:
    directory.mkdir(parents=True, exist_ok=True)
    with_sound = directory / "z 竖屏.mp4"
    silent = directory / "a 横屏.mp4"
    _media(
        "ffmpeg", "-f", "lavfi", "-i", "color=green:s=180x320:r=24:d=11.1",
        "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=11.1",
        "-vf", "drawbox=c=red:t=fill:enable='between(t,3.45,7.85)'",
        "-c:v", "libx264", "-c:a", "aac", str(with_sound),
    )
    _media(
        "ffmpeg", "-f", "lavfi", "-i", "color=blue:s=320x180:r=25:d=5.6",
        "-c:v", "libx264", str(silent),
    )
    sources = [
        Source(source_id, path, float(_probe(path)["format"]["duration"]))
        for source_id, path in [("video_01", with_sound), ("video_02", silent)]
    ]
    return validate_plan(_FIXTURE.read_text(encoding="utf-8"), sources, PRESET_ID), sources


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 FFmpeg 和 FFprobe")
class EditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        fixtures = tempfile.TemporaryDirectory()
        cls.addClassCleanup(fixtures.cleanup)
        cls.plan, cls.sources = _make_fixture(Path(fixtures.name))

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.job_root = Path(temporary.name)

    def test_tc_05a_renders_in_plan_order_with_continuous_audio(self) -> None:
        job_dir = self.job_root / "成片"
        output = render(self.plan, self.sources, job_dir)
        self.assertEqual(list(job_dir.iterdir()), [output])
        result = _probe(output)
        video, audio = result["streams"]
        self.assertEqual(video["codec_name"], "h264")
        self.assertEqual((video["width"], video["height"]), (1280, 720))
        self.assertEqual(video["sample_aspect_ratio"], "1:1")
        self.assertEqual((video["avg_frame_rate"], video["pix_fmt"]), ("30/1", "yuv420p"))
        self.assertEqual((audio["codec_name"], int(audio["sample_rate"]), audio["channels"]), ("aac", 48000, 2))
        expected = sum(clip.end - clip.start for clip in self.plan.clips)
        actual = float(result["format"]["duration"])
        self.assertAlmostEqual(actual, expected, delta=0.2)
        self.assertAlmostEqual(float(audio["duration"]), float(video["duration"]), delta=0.034)

        for time, color_index in [("0.1", 0), ("4.15", 0), ("4.5", 2)]:
            with self.subTest(time=time):
                rgb = _media(
                    "ffmpeg", "-ss", time, "-i", str(output), "-frames:v", "1",
                    "-vf", "crop=2:2:(iw-2)/2:(ih-2)/2", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                )[:3]
                self.assertEqual(len(rgb), 3)
                self.assertGreater(rgb[color_index], 200)
                self.assertLess(max(value for i, value in enumerate(rgb) if i != color_index), 40)

        samples = array.array("h", _media(
            "ffmpeg", "-i", str(output), "-vn", "-ac", "1", "-f", "s16le", "-",
        ))
        self.assertGreater(len(samples) / 48000, expected - 0.034)
        self.assertGreater(max(samples[int(4.1 * 48000):int(4.2 * 48000)]), 1000)
        self.assertLess(max(map(abs, samples[int(4.4 * 48000):])), 30)

    def test_short_clip_at_source_end_keeps_a_video_frame(self) -> None:
        source = self.sources[1]
        raw = json.dumps({
            "workflow_id": PRESET_ID,
            "clips": [{
                "source_id": source.source_id,
                "start": source.duration_s - 0.01,
                "end": source.duration_s,
                "reason": "原片末尾",
            }],
        })
        plan = validate_plan(raw, self.sources, PRESET_ID)
        output = render(plan, self.sources, self.job_root)
        video, audio = _probe(output)["streams"]
        self.assertEqual(video["nb_frames"], "1")
        self.assertEqual(audio["codec_name"], "aac")

    def test_segment_render_has_finite_filters_and_output_limits(self) -> None:
        clip = Clip("video_01", 3.5, 4.5, "留出句后画面", audio_end=4.1)
        with patch("core.editor._run") as run:
            _render_segment(
                clip, self.sources[0], (0, 1), 30, self.job_root / "bounded.mov",
                keep_original=True, fade_in=0, fade_out=0,
            )
        args = run.call_args.args[2]
        video_filter = args[args.index("-vf") + 1]
        self.assertNotIn("stop=-1", video_filter)
        self.assertIn("stop_duration=2.000000000", video_filter)
        self.assertEqual(args[args.index("-frames:v") + 1], "30")
        self.assertEqual(args[args.index("-t") + 1], "1.000000000")

    def test_ffmpeg_timeout_is_a_readable_stage_error(self) -> None:
        failure = subprocess.TimeoutExpired(["ffmpeg"], 900)
        with patch("core.editor.subprocess.run", side_effect=failure):
            with self.assertRaisesRegex(RuntimeError, "裁切片段.*超过 900 秒.*重试"):
                _run("ffmpeg", "裁切片段 0001", [])

    def test_audio_end_keeps_picture_and_excludes_later_audio_and_captions(self) -> None:
        payload = {
            "workflow_id": PRESET_ID,
            "clips": [{"source_id": "video_01", "start": 3.5, "end": 4.5,
                       "audio_end": 4.1, "reason": "留出句后画面"}],
            "captions": [
                {"source_id": "video_01", "start": 3.5, "end": 4.05, "text": "First sentence."},
                {"source_id": "video_01", "start": 4.15, "end": 4.45, "text": "Next sentence."},
            ],
        }
        plan = validate_plan(json.dumps(payload), self.sources, PRESET_ID, include_captions=True)
        media = render_with_options(plan, self.sources, self.job_root, RenderOptions(subtitles=True))
        self.assertAlmostEqual(float(_probe(media.path)["format"]["duration"]), 1, delta=0.034)
        self.assertIn("First sentence.", media.subtitles_vtt)
        self.assertNotIn("Next sentence.", media.subtitles_vtt)
        samples = array.array("h", _media("ffmpeg", "-i", str(media.path), "-vn", "-ac", "1", "-f", "s16le", "-"))
        self.assertGreater(max(samples[23000:25000]), 1000)
        self.assertLess(max(map(abs, samples[33500:43000])), 30)
        payload["clips"][0]["audio_end"] = 3.9
        with self.assertRaisesRegex(PlanError, "0.5 秒"):
            validate_plan(json.dumps(payload), self.sources, PRESET_ID)

    def test_tc_05b_failed_concat_cleans_up_without_affecting_successful_job(self) -> None:
        successful = render(self.plan, self.sources, self.job_root / "success")
        failed_job = self.job_root / "retry"
        failed_job.mkdir()
        # 模拟同一任务目录重试时已经存在的旧成片。
        previous = failed_job / successful.name
        previous.write_bytes(successful.read_bytes())
        original_run = subprocess.run

        def fail_concat(command, **kwargs):
            if command[0] == "ffmpeg" and "concat" in command:
                Path(command[-1]).write_bytes(b"partial MP4")
                return original_run([*command[:-1], "-wp02_invalid_option", command[-1]], **kwargs)
            return original_run(command, **kwargs)

        with patch("core.editor.subprocess.run", side_effect=fail_concat):
            with self.assertRaisesRegex(RuntimeError, r"(?s)拼接成片失败.*退出码.*wp02_invalid_option"):
                render(self.plan, self.sources, failed_job)
        self.assertEqual(list(failed_job.iterdir()), [previous])
        self.assertEqual(previous.read_bytes(), successful.read_bytes())
        self.assertEqual(_probe(successful)["streams"][0]["codec_name"], "h264")


if __name__ == "__main__":
    unittest.main()
