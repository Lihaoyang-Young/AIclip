"""成员 2 负责裁切、归一化和拼接。"""

from pathlib import Path

from .schemas import EditPlan, Source


def render(plan: EditPlan, sources: list[Source], job_dir: Path) -> Path:
    """消费已校验的方案，成功时返回成片的路径。"""
    raise NotImplementedError("待接入 FFmpeg 裁切拼接")
