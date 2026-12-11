"""AIclip 第三阶段后端入口包（DU-01 最小真实骨架）。

范围（P3-R002 / DU-01）：仅提供 /api/health 与 /api/meta 两个真实端点，
以及可选的 web/dist 同源静态托管与 SPA 深链回退。账号、项目、素材、
Timeline 等属于后续 DU，本包不实现、不以空壳或 Mock 冒充。
"""

from server.app import create_app
from server.models import (
    API_VERSION,
    APP_NAME,
    BASELINE_COMMIT,
    BUILD_COMMIT_ENV,
    BUILD_COMMIT_PLACEHOLDER,
    CURRENT_DU,
    PHASE,
    MetaResponse,
    HealthResponse,
    StageInfo,
    build_static_not_built_payload,
    resolve_build_commit,
    stages,
)

__all__ = [
    "API_VERSION",
    "APP_NAME",
    "BASELINE_COMMIT",
    "BUILD_COMMIT_ENV",
    "BUILD_COMMIT_PLACEHOLDER",
    "CURRENT_DU",
    "HealthResponse",
    "MetaResponse",
    "PHASE",
    "StageInfo",
    "build_static_not_built_payload",
    "create_app",
    "resolve_build_commit",
    "stages",
]
