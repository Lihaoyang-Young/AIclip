"""从 Streamlit 页面运行创作工作区，保存方案和媒体检查结果。"""

import argparse
import os
import subprocess
from pathlib import Path
from tempfile import mkdtemp

from streamlit.testing.v1 import AppTest


def _check_page(page: AppTest) -> None:
    if page.exception or page.error:
        problems = [item.message for item in page.exception] + [item.value for item in page.error]
        raise RuntimeError("；".join(problems))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("videos", nargs="+", type=Path)
    parser.add_argument("--scene", choices=("campus", "talk", "basketball"), default="campus")
    parser.add_argument("--goal", default="根据实际素材组织完整叙事，保留关键动作和对白")
    parser.add_argument("--target", type=int, default=30)
    parser.add_argument("--subtitles", action="store_true")
    args = parser.parse_args()
    os.environ.pop("AICLIP_PLAN_FILE", None)
    os.environ.pop("AICLIP_USE_MOCK", None)
    root = Path("outputs")
    root.mkdir(exist_ok=True)
    os.environ["AICLIP_OUTPUT_DIR"] = mkdtemp(prefix="phase2-workspace-", dir=root.resolve())
    print(os.environ["AICLIP_OUTPUT_DIR"], flush=True)

    app_path = Path(__file__).resolve().parents[1] / "app.py"
    page = AppTest.from_file(str(app_path), default_timeout=640).run()
    page.selectbox(key="scene").set_value(args.scene).run()
    page.file_uploader[0].set_value([(path.name, path.read_bytes(), "video/mp4") for path in args.videos])
    page.text_area(key="workspace-goal").set_value(args.goal)
    page.number_input[0].set_value(args.target)
    if args.subtitles:
        page.checkbox[0].check()
    page.run()
    for label in ("评估素材", "确认创作计划", "确认开剪"):
        next(button for button in page.button if button.label == label).click().run()
        _check_page(page)
    workspace = page.session_state["workspace"]
    if workspace.stage != "complete" or not page.get("video") or not page.get("download_button"):
        raise RuntimeError("工作区未显示预览和下载入口")

    output = workspace.last_success.output_path
    media = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(output),
    ])
    output.with_name("ffprobe.json").write_bytes(media)
    subprocess.run([
        "ffmpeg", "-v", "error", "-xerror", "-i", str(output),
        "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-",
    ], check=True)
    print(output, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
