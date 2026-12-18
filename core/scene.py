"""版本化场景知识和任务偏好。"""

import json
from dataclasses import dataclass, replace
from pathlib import Path

_CONFIG = Path(__file__).resolve().parents[1] / "workflows" / "scene_skills.json"
_OVERRIDES = frozenset({"target_s", "pace", "subtitles"})


@dataclass(frozen=True)
class SceneSkill:
    skill_id: str
    version: str
    name: str
    knowledge: str
    nodes: tuple[str, ...]
    strategy: str
    target_s: int
    pace: str
    subtitles: bool
    markdown: str = ""
    quality_guidance: str = "请核对叙事结构、衔接与素材真实性"

    def customize(self, **overrides: object) -> "SceneSkill":
        if invalid := overrides.keys() - _OVERRIDES:
            raise ValueError(f"不能覆盖场景规则：{'、'.join(sorted(invalid))}")
        updated = replace(self, **overrides)
        if type(updated.target_s) is not int or not 1 <= updated.target_s <= 600:
            raise ValueError("目标时长应在 1 到 600 秒之间")
        if updated.pace not in ("natural", "fast") or type(updated.subtitles) is not bool:
            raise ValueError("场景偏好无效")
        return updated

    @property
    def prompt(self) -> str:
        pace = "紧凑，减少无变化的等待" if self.pace == "fast" else "自然，保留必要的上下文"
        return f"{self.knowledge}\n{self.strategy}\n{self.markdown}\n节奏：{pace}。"


def load_skills() -> dict[str, SceneSkill]:
    definitions = json.loads(_CONFIG.read_text(encoding="utf-8"))
    for skill_id, definition in definitions.items():
        knowledge_file = _CONFIG.parent / "knowledge" / f"{skill_id}.md"
        if knowledge_file.is_file():
            definition["markdown"] = knowledge_file.read_text(encoding="utf-8")
    return {
        skill_id: SceneSkill(skill_id=skill_id, **(definition | {"nodes": tuple(definition["nodes"])}))
        for skill_id, definition in definitions.items()
    }
