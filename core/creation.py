"""素材评估与创作计划的模型输出契约。"""

import json
from dataclasses import dataclass

from .scene import SceneSkill
from .schemas import Source

ASSESSMENT_CONTRACT = (
    '返回 JSON：{"summary":"对素材总体判断","steps":[{"node":"指定节点",'
    '"source_ids":["video_01"],"evidence":"原片中的具体内容",'
    '"action":"","purpose":"","fallback":""}]}。'
    "按推荐叙事顺序列出所有指定节点，每个恰好一次。"
    "有依据时填已登记素材编号和具体画面或对白。缺素材时 source_ids 为空，"
    "填要拍的动作 action、用途 purpose 以及现有素材的降级用法 fallback。"
)


@dataclass(frozen=True)
class StoryStep:
    node: str
    source_ids: tuple[str, ...]
    evidence: str
    action: str
    purpose: str
    fallback: str


@dataclass(frozen=True)
class CreationPlan:
    revision: int
    goal: str
    summary: str
    steps: tuple[StoryStep, ...]


def parse_creation(
    raw: str, sources: list[Source], skill: SceneSkill, revision: int, goal: str,
) -> CreationPlan:
    text = raw.strip()
    if text.startswith("```json\n") and text.endswith("\n```"):
        text = text[8:-4]
    try:
        data = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ValueError("素材评估没有返回有效的 JSON") from exc
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        raise ValueError("素材评估缺少叙事节点")
    summary = data.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("素材评估缺少总体说明")
    nodes = set(skill.nodes)
    source_ids = {source.source_id for source in sources}
    steps = []
    for row in data["steps"]:
        if not isinstance(row, dict) or not isinstance(row.get("node"), str) or row["node"] not in nodes:
            raise ValueError("素材评估包含重复或未知的叙事节点")
        nodes.remove(row["node"])
        references = row.get("source_ids")
        if not isinstance(references, list) or any(
            not isinstance(ref, str) or ref not in source_ids for ref in references
        ):
            raise ValueError("素材评估引用了未知素材")
        fields = {key: row.get(key, "") for key in ("evidence", "action", "purpose", "fallback")}
        if any(not isinstance(value, str) for value in fields.values()):
            raise ValueError("素材评估说明格式有误")
        if not references and fields["evidence"].strip():
            raise ValueError("缺失素材不得虚构已拍画面或对白证据")
        required = ("evidence",) if references else ("action", "purpose", "fallback")
        if any(not fields[key].strip() for key in required):
            raise ValueError("叙事节点缺少素材依据、补拍动作、用途或可行降级方案")
        steps.append(StoryStep(row["node"], tuple(dict.fromkeys(references)), **fields))
    if nodes:
        raise ValueError(f"素材评估遗漏节点：{'、'.join(sorted(nodes))}")
    return CreationPlan(revision, goal, summary.strip(), tuple(steps))
