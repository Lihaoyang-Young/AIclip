"""成员 4 负责探测原片、校验方案和串联模块。"""

from pathlib import Path

from .schemas import JobResult, Upload


def run_pipeline(uploads: list[Upload], workflow_id: str, job_dir: Path) -> JobResult:
    """在独立目录执行一个任务，返回成片路径和方案，或返回可读错误。"""
    return JobResult(status="error", error="剪辑管线接入中")
