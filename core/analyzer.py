"""成员 1 负责真实模型调用及代理视频处理。"""

from pathlib import Path

from .schemas import Source, Workflow


def analyze(sources: list[Source], workflow: Workflow, job_dir: Path) -> str:
    """返回模型原始 JSON 正文，时间基准为各自原片的 0 秒。"""
    raise NotImplementedError("待接入千问视频理解")
