"""从 Streamlit 页面运行创作工作区，保存方案和媒体检查结果。"""

import argparse
import json
import os
import subprocess
from pathlib import Path
from tempfile import mkdtemp

from streamlit.testing.v1 import AppTest


def _check_page(page: AppTest) -> None:
    if page.exception or page.error:
        problems = [item.message for item in page.exception] + [item.value for item in page.error]
        raise RuntimeError("；".join(problems))


def _click(page: AppTest, label: str) -> None:
    next(button for button in page.button if button.label == label).click().run()
    _check_page(page)


def _export(page: AppTest) -> Path:
    for label in ("确认创作计划", "确认开剪"):
        _click(page, label)
    workspace = page.session_state["workspace"]
    if workspace.stage != "complete" or not page.get("video") or not page.get("download_button"):
        raise RuntimeError("工作区未显示预览和下载入口")

    output = workspace.last_success.output_path
    media = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(output),
    ])
    output.with_name("ffprobe.json").write_bytes(media)
    subtitles = workspace.last_success.subtitles_vtt
    if subtitles:
        output.with_name("subtitles.vtt").write_text(subtitles, encoding="utf-8")
    output.with_name("effects.json").write_text(json.dumps({
        "effects": workspace.last_success.effects,
        "warnings": workspace.last_success.warnings,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    subprocess.run([
        "ffmpeg", "-v", "error", "-xerror", "-i", str(output),
        "-map", "0:v:0", "-map", "0:a:0", "-f", "null", "-",
    ], check=True)
    print(output, flush=True)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("videos", nargs="+", type=Path)
    parser.add_argument("--scene", choices=("campus", "talk", "basketball"), default="campus")
    parser.add_argument("--goal", default="根据实际素材组织完整叙事，保留关键动作和对白")
    parser.add_argument("--target", type=int, default=30)
    parser.add_argument("--subtitles", action="store_true")
    parser.add_argument("--pickup", type=Path, help="在第一次导出后追加一条素材并重新评估")
    parser.add_argument("--chat", action="store_true", help="在第一次导出后复验 S1 开场的对话改剪")
    parser.add_argument("--fade", action="store_true")
    music = parser.add_mutually_exclusive_group()
    music.add_argument("--music", type=Path)
    music.add_argument("--missing-music", action="store_true", help="开启配乐，但不上传文件")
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
        page.checkbox(key=f"workspace-subtitles-{args.scene}-0").check()
    if args.fade:
        page.checkbox(key="workspace-fade-0").check()
    if args.music or args.missing_music:
        page.checkbox(key="workspace-music-enabled-0").check()
    page.run()
    if args.music:
        page.file_uploader(key="workspace-music-0").set_value((
            args.music.name, args.music.read_bytes(), "audio/wav",
        )).run()
    _click(page, "评估素材")
    first = _export(page)
    if args.pickup:
        workspace = page.session_state["workspace"]
        previous_revision = workspace.creation.revision
        original_sources = [(source.source_id, source.path) for source in workspace.sources]
        uploader = page.file_uploader[0]
        original_files = [(file.file_id, file.name, file.getvalue(), file.type) for file in uploader.value]
        uploader.set_value([(args.pickup.name, args.pickup.read_bytes(), "video/mp4")])
        # AppTest 的 set_value 会重发 ID，追加时保留已上传文件的 ID。
        uploader._files[:0] = original_files
        page.run()
        _click(page, "评估素材")
        workspace = page.session_state["workspace"]
        current_sources = [(source.source_id, source.path) for source in workspace.sources]
        if current_sources[:-1] != original_sources or len(current_sources) != len(original_sources) + 1:
            raise RuntimeError("追加素材后原素材编号或路径发生变化")
        if workspace.creation.revision <= previous_revision or workspace.last_success.output_path != first:
            raise RuntimeError("追加素材后计划未更新，或上一份成片丢失")
        second = _export(page)
        if first == second or not first.is_file():
            raise RuntimeError("重新导出未保留旧成片")
        (workspace.directory / "pickup_check.json").write_text(json.dumps({
            "before": str(first.relative_to(workspace.directory)),
            "after": str(second.relative_to(workspace.directory)),
            "source_ids": [source_id for source_id, _ in current_sources],
            "revisions": [previous_revision, workspace.creation.revision],
        }, indent=2), encoding="utf-8")
    if args.chat:
        workspace = page.session_state["workspace"]
        first = workspace.last_success.output_path
        previous_revision = workspace.artifact_revision
        instruction = (
            "Change only the opening: use video_01 from 20 seconds or later, for at most 3 seconds. "
            "Keep video_02 for the match and video_03 for the result, and keep original audio."
        )
        page.chat_input[0].set_value(instruction).run()
        _check_page(page)
        if workspace.creation is not None or workspace.last_success.output_path != first:
            raise RuntimeError("对话改剪未作废旧确认，或旧成片在重新评估前丢失")
        _click(page, "评估素材")
        second = _export(page)
        opening = [
            clip for clip in workspace.validation.plan.clips if clip.source_id == "video_01"
        ]
        opening_duration = sum(clip.end - clip.start for clip in opening)
        if not opening or any(clip.start < 20 for clip in opening) or opening_duration > 3.001:
            raise RuntimeError("对话改剪后的 video_01 开场不符合 20 秒以后、累计最多 3 秒")
        if second == first or not first.is_file():
            raise RuntimeError("对话改剪未保留初版成片")
        (workspace.directory / "chat_check.json").write_text(json.dumps({
            "instruction": instruction,
            "before": str(first.relative_to(workspace.directory)),
            "after": str(second.relative_to(workspace.directory)),
            "opening": [clip.__dict__ for clip in opening],
            "opening_duration": opening_duration,
            "artifact_revisions": [previous_revision, workspace.artifact_revision],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        print(second, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
