"""成员 3 负责 Streamlit 界面与任务交互。"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import mkdtemp
from typing import Sequence

import streamlit as st

from core.pipeline import run_pipeline
from core.scene import load_skills
from core.schemas import Clip, EditPlan, JobResult, RenderOptions, Upload
from core.workflow import PRESET_ID, load_workflow
from core.workspace import Workspace

REPO_ROOT = Path(__file__).resolve().parent
JOB_ROOT = Path(os.environ.get("AICLIP_OUTPUT_DIR") or REPO_ROOT / "outputs")
MOCK_RESULT = Path(
    os.environ.get("AICLIP_MOCK_RESULT")
    or REPO_ROOT / "tests" / "fixtures" / "job_result.json"
)

# 默认走真实管线（分析器已接通，P0-03 必须能从这里触发）。
# 无密钥的离线演示或纯界面调试时设 AICLIP_USE_MOCK=1 切回固定模拟结果。
# 优先级：AICLIP_PLAN_FILE（固定方案联调） > AICLIP_USE_MOCK（模拟） > 真实管线。
MOCK_ENV = "AICLIP_USE_MOCK"

MODE_REAL = "real"
MODE_FIXED = "fixed"
MODE_MOCK = "mock"

# 方案来源不同，表格标题与说明必须跟着变：固定样例不能被读成 AI 结论。
PLAN_LABELS = {
    MODE_REAL: (
        "AI 建议的剪辑方案",
        "以上裁切理由由 AI 生成，仅供参考，最终以实际成片为准。",
    ),
    MODE_FIXED: ("固定剪辑方案", None),
    MODE_MOCK: (
        "固定样例剪辑方案",
        "以上为固定样例方案，不代表 AI 分析结果，不能作为验收证据。",
    ),
}


@dataclass(frozen=True)
class UploadTask:
    directory: Path
    file_ids: tuple[str, ...]
    uploads: tuple[Upload, ...]


def use_mock() -> bool:
    return os.environ.get(MOCK_ENV, "").strip().lower() in {"1", "true", "yes", "on"}


def current_mode() -> str:
    """本次运行使用的方案来源，决定结果区如何标注。"""
    if os.environ.get("AICLIP_PLAN_FILE"):
        return MODE_FIXED
    return MODE_MOCK if use_mock() else MODE_REAL


def check_files(files: Sequence) -> str | None:
    """返回可读的输入错误；None 表示可以继续。"""
    if not files:
        return "请先上传至少一个 MP4 文件"
    for file in files:
        if not len(file.getbuffer()):
            return f"文件 {file.name} 为空或已损坏，请重新上传"
    return None


def build_uploads(files: Sequence, upload_dir: Path) -> list[Upload]:
    """按上传顺序分配 source_id；落盘带序号前缀，同名文件不会互相覆盖。"""
    upload_dir.mkdir(parents=True, exist_ok=True)
    uploads: list[Upload] = []
    for index, file in enumerate(files, start=1):
        source_id = f"video_{index:02d}"
        suffix = Path(file.name).suffix.lower() or ".mp4"
        target = upload_dir / f"{source_id}{suffix}"
        target.write_bytes(file.getbuffer())
        uploads.append(Upload(source_id=source_id, path=target))
    return uploads


def create_job_dir() -> Path:
    """每次任务使用独立目录，避免上一次的产物被复用。"""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    job_dir = JOB_ROOT / f"{stamp}-{uuid.uuid4().hex[:6]}"
    job_dir.mkdir(parents=True, exist_ok=False)
    return job_dir


def reset_task() -> None:
    for key in (
        "upload_task", "result", "last_success", "result_mode",
        "custom-prompt", "target-total", "subtitles", "keep-original", "fade", "enable-music",
        "workspace", "workspace-files", "workspace-settings", "workspace-goal", "workspace-next-goal",
    ):
        st.session_state.pop(key, None)
    st.session_state["uploader_generation"] = st.session_state.get("uploader_generation", 0) + 1


def prepare_attempt(files: Sequence) -> tuple[UploadTask, Path]:
    file_ids = tuple(file.file_id for file in files)
    task = st.session_state.get("upload_task")
    if task is not None and task.file_ids == file_ids:
        return task, Path(mkdtemp(prefix="attempt-", dir=task.directory))

    directory = create_job_dir()
    uploads = build_uploads(files, directory / "input")
    attempt = Path(mkdtemp(prefix="attempt-", dir=directory))
    task = UploadTask(directory, file_ids, tuple(uploads))
    st.session_state["upload_task"] = task
    st.session_state.pop("last_success", None)
    return task, attempt


def load_mock_result() -> JobResult:
    """把固定模拟结果转成页面使用的 JobResult。"""
    payload = json.loads(MOCK_RESULT.read_text(encoding="utf-8"))
    plan_payload = payload.get("plan") or {}
    clips = tuple(
        Clip(
            source_id=clip["source_id"],
            start=clip["start"],
            end=clip["end"],
            reason=clip["reason"],
        )
        for clip in plan_payload.get("clips", [])
    )
    raw_path = payload.get("output_path")
    return JobResult(
        status=payload["status"],
        output_path=(REPO_ROOT / raw_path) if raw_path else None,
        plan=EditPlan(plan_payload["workflow_id"], clips) if clips else None,
        error=payload.get("error"),
    )


def generate(
    uploads: Sequence[Upload],
    workflow_id: str,
    job_dir: Path,
    prompt_override: str | None = None,
    options: RenderOptions | None = None,
    target_total_s: float | None = None,
) -> JobResult:
    """联调时以固定方案驱动真实管线，其余情况沿用模拟开关。"""
    plan_file = os.environ.get("AICLIP_PLAN_FILE")
    if plan_file:
        return run_pipeline(
            uploads, workflow_id, job_dir,
            analyze_plan=lambda *_: Path(plan_file).read_text(encoding="utf-8"),
            allow_reorder=True, options=options,
        )
    if use_mock():
        return load_mock_result()
    return run_pipeline(
        uploads, workflow_id, job_dir, prompt_override=prompt_override, allow_reorder=True,
        options=options, target_total_s=target_total_s,
    )


def render_result(result: JobResult, mode: str = MODE_REAL) -> None:
    """渲染任务结果；失败时只给可读错误，不提供下载入口。"""
    if result.status == "error":
        st.error(result.error or "生成失败")
        return

    st.success("生成成功")
    for warning in result.warnings:
        st.warning(warning)
    if result.effects:
        st.caption(" · ".join(result.effects))
    output = Path(result.output_path) if result.output_path else None
    if output is not None and output.is_file():
        st.video(str(output))
        st.download_button(
            "下载成片",
            output.read_bytes(),
            file_name=output.name,
            mime="video/mp4",
            key="download-output",
            # 默认 on_click="rerun" 会重跑脚本，重新注册媒体文件，
            # 可能打断浏览器正在进行的下载。
            on_click="ignore",
        )
    elif output is not None:
        st.warning(
            f"成片文件不存在：{output}。模拟阶段可先放一个演示 MP4 到该路径。"
        )

    if result.plan is not None:
        title, caption = PLAN_LABELS.get(mode, PLAN_LABELS[MODE_REAL])
        st.subheader(title)
        # st.table 会自动换行完整显示理由；st.dataframe 会截断长文本。
        st.table(
            [
                {
                    "序号": index,
                    "素材": clip.source_id,
                    "起（秒）": f"{clip.start:.2f}",
                    "止（秒）": f"{clip.end:.2f}",
                    "理由": clip.reason,
                }
                for index, clip in enumerate(result.plan.clips, start=1)
            ],
        )
        if caption:
            st.caption(caption)


def workspace_uploads(workspace: Workspace, files: Sequence) -> tuple[Upload, ...]:
    registry = st.session_state.setdefault("workspace-files", {})
    folder = workspace.directory / "input"
    folder.mkdir(exist_ok=True)
    uploads = []
    for file in files:
        if file.file_id not in registry:
            source_id = f"video_{len(registry) + 1:02d}"
            path = folder / f"{source_id}.mp4"
            path.write_bytes(file.getbuffer())
            registry[file.file_id] = Upload(source_id, path)
        uploads.append(registry[file.file_id])
    return tuple(uploads)


def workspace_page() -> None:
    skills = load_skills()
    scene = st.selectbox("场景", list(skills), format_func=lambda key: skills[key].name, key="scene")
    skill = skills[scene]
    modes = {"collaborative": "协作", "auto": "全自动", "fine": "精细控制"}
    authorization = st.selectbox("授权模式", list(modes), format_func=modes.get, key="authorization")
    generation = st.session_state.get("uploader_generation", 0)
    files = st.file_uploader(
        "上传或补充素材（MP4）", type=["mp4"], accept_multiple_files=True, key=f"workspace-media-{generation}",
    )
    if "workspace-next-goal" in st.session_state:
        st.session_state["workspace-goal"] = st.session_state.pop("workspace-next-goal")
    goal = st.text_area("剪辑目标", key="workspace-goal")
    with st.expander("成片偏好"):
        target = st.number_input(
            "目标时长（秒）", min_value=1, max_value=600, value=skill.target_s,
            key=f"workspace-target-{scene}-{generation}",
        )
        pace = st.selectbox(
            "节奏", [skill.pace, "fast" if skill.pace == "natural" else "natural"],
            format_func={"natural": "自然", "fast": "紧凑"}.get, key=f"workspace-pace-{scene}-{generation}",
        )
        subtitles = st.checkbox("添加对白字幕", value=skill.subtitles, key=f"workspace-subtitles-{scene}-{generation}")
        keep_original = st.checkbox("保留原声", value=True, key=f"workspace-audio-{generation}")
        fade = st.checkbox("启用淡黑转场", key=f"workspace-fade-{generation}")
        enable_music = st.checkbox("添加背景音乐", key=f"workspace-music-enabled-{generation}")
        music = st.file_uploader(
            "上传可用于成片的配乐", type=["mp3", "wav", "m4a"], key=f"workspace-music-{generation}",
        ) if enable_music else None

    workspace = st.session_state.get("workspace")
    settings = (
        tuple(file.file_id for file in files), goal, scene, target, pace, subtitles, keep_original,
        fade, enable_music, music.file_id if music is not None else None,
    )
    if workspace is not None:
        if st.session_state.get("workspace-settings") != settings and workspace.creation is not None:
            workspace.invalidate()
        changed_to_auto = authorization == "auto" and workspace.authorization != "auto"
        workspace.set_authorization(authorization)
        if changed_to_auto and workspace.stage == "creation_review":
            with st.spinner("正在按全自动授权继续…"):
                workspace.advance()

    if st.button("评估素材", type="primary"):
        problem = check_files(files)
        if problem:
            st.error(problem)
        else:
            try:
                if workspace is None:
                    workspace = Workspace(create_job_dir())
                    st.session_state["workspace"] = workspace
                workspace.set_authorization(authorization)
                uploads = workspace_uploads(workspace, files)
                music_path = None
                if enable_music:
                    music_path = workspace.directory / f"music-{uuid.uuid4().hex}"
                    if music is not None:
                        music_path.write_bytes(music.getbuffer())
                options = RenderOptions(subtitles, keep_original, music_path, fade)
                st.session_state["workspace-settings"] = settings
                workspace.error = None
                with st.spinner("正在评估素材…"):
                    workspace.assess(uploads, goal.strip() or "剪出一段完整的短视频", skill.customize(
                        target_s=target, pace=pace, subtitles=subtitles,
                    ), options)
                    workspace.advance()
            except (OSError, ValueError, RuntimeError) as exc:
                if workspace is None:
                    st.error(str(exc))
                else:
                    workspace.error = str(exc)

    st.button("新建任务", on_click=reset_task)
    if workspace is None:
        return
    for role, message in workspace.messages:
        with st.chat_message(role):
            st.write(message)
    instruction = st.chat_input("补充剪辑指令，或先上传补拍素材再重新评估")
    if instruction:
        workspace.messages.append(("user", instruction))
        st.session_state["workspace-next-goal"] = f"{goal}\n{instruction}".strip()
        if workspace.creation is not None:
            workspace.invalidate()
        workspace.messages.append(("assistant", "已更新剪辑目标。重新评估后可确认新方案。"))
        st.rerun()

    if workspace.sources:
        st.table([
            {"素材": source.source_id, "时长（秒）": round(source.video_duration_s, 2),
             "原声音轨": "有" if source.has_audio else "无"}
            for source in workspace.sources
        ])
    if workspace.creation is not None:
        creation = workspace.creation
        st.subheader(f"创作计划 · 第 {creation.revision} 版")
        st.write(creation.summary)
        for step in creation.steps:
            if step.source_ids:
                st.write(f"{step.node}（{'、'.join(step.source_ids)}） · {step.evidence}")
                if step.fallback.strip():
                    st.caption(f"补充建议 · {step.fallback}")
            else:
                st.warning(f"{step.node}缺少素材。建议拍摄{step.action}，用于{step.purpose}。")
                st.caption(f"现有素材可采用的方案 · {step.fallback}")

    confirmation = {
        "creation_review": ("creation", "确认创作计划", workspace.creation),
        "preference_review": ("preference", "同意采用调整后的策略", workspace.validation),
        "cut_review": ("cut", "确认开剪", workspace.validation),
    }.get(workspace.stage)
    validation = workspace.validation
    if validation is not None and validation.plan is not None:
        st.subheader(f"剪辑方案 · 第 {validation.revision} 版")
        st.table([
            {"素材": clip.source_id, "起（秒）": clip.start, "止（秒）": clip.end,
             "原声止（秒）": clip.audio_end if clip.audio_end is not None else clip.end, "理由": clip.reason}
            for clip in validation.plan.clips
        ])
        for issue in validation.repairs + validation.preferences:
            st.caption(issue.message)
    if confirmation and st.button(confirmation[1], type="primary"):
        try:
            workspace.approve(confirmation[0], confirmation[2].revision)
        except OSError as exc:
            st.error(str(exc))
        else:
            with st.spinner("正在执行…"):
                workspace.advance()
            st.rerun()
    if workspace.error:
        st.error(workspace.error)
    status_labels = {
        "assess": "等待素材评估",
        "creation_review": "等待确认创作计划",
        "prepare_edit": "等待生成剪辑方案",
        "preference_review": "等待确认策略调整",
        "cut_review": "等待确认开剪",
        "render": "等待渲染",
        "complete": "成片已生成",
    }
    st.caption(status_labels[workspace.stage])
    if workspace.stage in ("prepare_edit", "render") and st.button("重试当前步骤"):
        with st.spinner("正在重试…"):
            workspace.advance()
        st.rerun()
    if workspace.last_success is not None:
        label = "成片" if workspace.stage == "complete" else "上次成功的成片"
        st.subheader(f"{label} · 第 {workspace.artifact_revision} 版")
        render_result(workspace.last_success)
    if workspace.events:
        with st.expander("执行记录"):
            st.table(workspace.events)


def main() -> None:
    st.title("校园 Vlog 智能剪辑")
    mode = current_mode()
    if mode == MODE_FIXED:
        st.info("固定方案联调模式")
    elif mode == MODE_MOCK:
        # 模拟结果与页面播放的占位视频无关，不能当作验收证据。
        st.caption("模拟模式：展示的是固定样例结果，不代表真实分析。")

    if mode == MODE_REAL and st.radio("工作方式", ["创作工作区", "快速粗剪"], horizontal=True) == "创作工作区":
        workspace_page()
        return

    try:
        workflow = load_workflow(PRESET_ID)
    except ValueError as exc:
        st.error(str(exc))
        return

    st.selectbox("预置工作流", [workflow.name])
    generation = st.session_state.get("uploader_generation", 0)
    files = st.file_uploader(
        "上传素材（MP4，可多选）", type=["mp4"], accept_multiple_files=True,
        key=f"uploads-{generation}",
    )
    prompt_input = st.text_area(
        "自定义剪辑提示词（可选，留空使用预置提示词）",
        value="",
        height=100,
        key="custom-prompt",
        help="非空时替代预置提示词送给模型；本次使用的提示词来源会记入任务证据。"
        "固定方案/模拟模式下不生效。",
    )
    target_total_s = None
    if mode == MODE_REAL:
        target_total_s = st.number_input(
            "成片目标时长（秒，可选）", min_value=1, value=None, step=1, key="target-total",
            help="留空使用默认目标时长。实际时长会随可用素材和选段调整。",
        )

    keep_original = True
    subtitles = fade = enable_music = False
    music_file = None
    if mode != MODE_MOCK:
        with st.expander("字幕、声音和转场"):
            subtitles = st.checkbox("添加对白字幕", key="subtitles")
            keep_original = st.checkbox("保留原声", value=True, key="keep-original")
            fade = st.checkbox("片段之间淡出到黑再淡入", key="fade")
            enable_music = st.checkbox("添加背景音乐", key="enable-music")
            if enable_music:
                music_file = st.file_uploader(
                    "上传可用于成片的配乐", type=["mp3", "wav", "m4a"],
                    key=f"music-{generation}",
                )

    if st.button("生成粗剪", type="primary"):
        problem = check_files(files or [])
        if problem is not None:
            st.error(problem)
        else:
            try:
                task, attempt = prepare_attempt(files)
                music = None
                if enable_music:
                    music = attempt / "music-upload"
                    if music_file is not None:
                        music.write_bytes(music_file.getbuffer())
            except OSError as exc:
                st.error(f"保存任务失败：{exc}")
            else:
                with st.status("正在生成…", expanded=True) as status:
                    st.write(
                        f"已接收 {len(task.uploads)} 个素材："
                        + "、".join(upload.source_id for upload in task.uploads)
                    )
                    result = generate(
                        task.uploads, PRESET_ID, attempt, prompt_override=prompt_input.strip() or None,
                        options=RenderOptions(
                            subtitles=subtitles, keep_original=keep_original, music=music, fade=fade,
                        ),
                        target_total_s=target_total_s,
                    )
                    succeeded = result.status == "success"
                    status.update(
                        label="生成完成" if succeeded else "生成失败",
                        state="complete" if succeeded else "error",
                    )
                st.session_state["result"] = result
                st.session_state["result_mode"] = mode
                if succeeded:
                    st.session_state["last_success"] = (result, mode)

    st.button("新建任务", on_click=reset_task)

    result = st.session_state.get("result")
    if result is not None:
        if result.sources:
            st.subheader("素材")
            st.table([
                {
                    "素材": source.source_id,
                    "时长（秒）": f"{source.video_duration_s:.2f}",
                    "原声音轨": "有" if source.has_audio else "无",
                }
                for source in result.sources
            ])
        render_result(result, st.session_state.get("result_mode", MODE_REAL))
        if result.status == "error" and "last_success" in st.session_state:
            st.subheader("上次成功的成片")
            render_result(*st.session_state["last_success"])


if __name__ == "__main__":
    main()
