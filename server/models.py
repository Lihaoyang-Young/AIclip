"""DU-01 固定元信息与 Pydantic 响应模型（P3-R002）。

本模块是 /api/meta 返回内容的唯一真源：应用名、DU-01 版本/阶段、固定基线
SHA、build_commit 解析规则与四阶段导航定义。字段语义与 docs/ARCHITECTURE.md
“OpenAPI 应成为实际请求响应的机器可读契约”一致，由 FastAPI 自动进入
app.openapi()，不由前端另行手写。
"""

from __future__ import annotations

import os
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

# ---------------------------------------------------------------------------
# 固定常量（DU-01 契约，修改必须同步 tests/p3/test_du01.py 与证据）
# ---------------------------------------------------------------------------

APP_NAME: str = "AIclip"
"""应用名称，与 PRD/PROJECT_PLAN 的产品名一致。"""

PHASE: str = "phase3"
"""当前开发阶段：第三阶段。"""

CURRENT_DU: str = "DU-01"
"""当前交付单元。本骨架明确标识 DU-01，不冒充后续 DU 的能力。"""

RELEASE_STAGE: Literal["skeleton"] = "skeleton"
"""发布形态：真实但最小的应用骨架（非完整业务、非 Mock 产品）。"""

API_VERSION: str = "3.0.0-du01"
"""第三阶段骨架版本标识。业务 API（账号/项目/Timeline 等）在后续 DU 引入。"""

BASELINE_COMMIT: str = "7bdbd350568eac7f90bbe74253e5bc8818bc9aea"
"""AGENTS.md 与 tasks/DU-01.md 固定的计划基线 SHA，不随当前 HEAD 变化。"""

BUILD_COMMIT_ENV: str = "AICLIP_BUILD_COMMIT"
"""构建提交的环境变量名。"""

BUILD_COMMIT_PLACEHOLDER: str = "local"
"""未提供 AICLIP_BUILD_COMMIT 时的取值。

诚实性约束：本地导入时读不到真实构建提交就返回 "local"，绝不把运行机器的
当前 git HEAD 或别的提交伪装成 build_commit。正式构建/CI 必须显式注入。
"""

_StageKey = Literal["planning", "assets", "editing", "delivery"]

# 四阶段导航：key 为稳定契约值，label 为 UI_DESIGN.md 的中文标签。
_STAGE_DEFS: tuple[tuple[_StageKey, str], ...] = (
    ("planning", "拍摄规划"),
    ("assets", "素材准备"),
    ("editing", "智能剪辑"),
    ("delivery", "成片交付"),
)


def resolve_build_commit(environ: dict[str, str] | None = None) -> str:
    """按 AICLIP_BUILD_COMMIT 解析 build_commit，缺省/空白时为 "local"。"""
    env = os.environ if environ is None else environ
    raw = env.get(BUILD_COMMIT_ENV, "")
    value = raw.strip()
    return value if value else BUILD_COMMIT_PLACEHOLDER


def build_static_not_built_payload() -> dict[str, str]:
    """前端未构建时的统一 JSON 负载，不泄露服务器磁盘路径。"""
    return {
        "error": "web_not_built",
        "app_name": APP_NAME,
        "message": (
            "前端尚未构建：未找到 web/dist/index.html。"
            "请先构建 React 前端（例如 npm --prefix web run build），"
            "API 端点 /api/health 与 /api/meta 不受影响。"
        ),
    }


# ---------------------------------------------------------------------------
# 响应模型
# ---------------------------------------------------------------------------


class HealthResponse(BaseModel):
    """GET /api/health 的响应：进程与路由真实可应答即为 ok。"""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ok"] = "ok"
    app_name: str = APP_NAME


class StageInfo(BaseModel):
    """四阶段导航项。status="planned" 表示本 DU 仅提供导航契约。"""

    model_config = ConfigDict(extra="forbid")

    key: _StageKey
    label: str
    status: Literal["planned"]


class MetaResponse(BaseModel):
    """GET /api/meta 的响应：固定版本与阶段元信息。"""

    model_config = ConfigDict(extra="forbid")

    app_name: str
    version: str
    phase: str
    du: str
    release_stage: Literal["skeleton"]
    baseline_commit: str = Field(
        pattern=r"^[0-9a-f]{40}$",
        description="固定计划基线 SHA（docs 与 AGENTS.md），不随构建变化。",
    )
    build_commit: str = Field(
        description=(
            "构建注入的真实提交（环境变量 AICLIP_BUILD_COMMIT）；"
            "未注入时为 'local'，不代表任何 git 提交。"
        ),
    )
    stages: list[StageInfo] = Field(min_length=4, max_length=4)

    @field_validator("baseline_commit")
    @classmethod
    def _must_be_frozen_baseline(cls, value: str) -> str:
        if value != BASELINE_COMMIT:
            raise ValueError(
                f"baseline_commit 必须等于固定基线 {BASELINE_COMMIT}，收到 {value!r}"
            )
        return value


def stages() -> list[StageInfo]:
    """构造四阶段导航列表（稳定顺序：planning/assets/editing/delivery）。"""
    return [StageInfo(key=key, label=label, status="planned") for key, label in _STAGE_DEFS]
