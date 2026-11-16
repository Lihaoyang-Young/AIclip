"""读取本地预置工作流配置。"""

import json
from pathlib import Path

from .schemas import Workflow


PRESET_ID = "campus_vlog_v1"
PRESET_PATH = Path(__file__).resolve().parents[1] / "workflows" / "campus_vlog_v1.json"


def load_workflow(workflow_id: str) -> Workflow:
    if workflow_id != PRESET_ID:
        raise ValueError(f"未知工作流 {workflow_id}")
    try:
        config = json.loads(PRESET_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError("无法读取预置工作流配置") from exc
    if not isinstance(config, dict) or config.get("workflow_id") != PRESET_ID:
        raise ValueError("预置工作流配置的 workflow_id 无效")
    name = config.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("预置工作流缺少名称")
    return Workflow(workflow_id=workflow_id, name=name)
