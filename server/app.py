"""FastAPI 应用工厂（DU-01 / P3-R002 最小真实骨架）。

设计契约
--------
- 端点：仅 ``GET /api/health`` 与 ``GET /api/meta``。业务 API（账号、项目、
  素材、规划、Timeline、生成、交付）属于后续 DU，此处不建空壳。
- 同源部署：不配置 CORS 中间件。前端与 API 由同一进程（uvicorn）提供服务。
- 静态托管（可选）：``web_dist`` 指向 ``web/dist``；存在 ``index.html`` 时
  挂载 ``/assets`` 并为任意 SPA 深链（如 ``/projects/p1/timeline``）回退到
  index.html，保证刷新不空白（P3-AT002）。
- 未构建行为：找不到 ``web/dist/index.html`` 时，页面路径返回明确 JSON
  （``web_not_built``），不抛异常、不返回 HTML 错误页；API 仍可用。
- API 未知路径：``/api/`` 下未注册路径（任意方法）一律返回 JSON 404，
  绝不回退为 HTML。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles

from server.models import (
    API_VERSION,
    APP_NAME,
    BASELINE_COMMIT,
    CURRENT_DU,
    HealthResponse,
    MetaResponse,
    PHASE,
    RELEASE_STAGE,
    build_static_not_built_payload,
    resolve_build_commit,
    stages,
)

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
DEFAULT_WEB_DIST: Path = REPO_ROOT / "web" / "dist"


def create_app(web_dist: Path | None = None) -> FastAPI:
    """构建一个真实可运行的最小 FastAPI 应用。

    参数
    ----
    web_dist:
        前端构建目录。``None`` 表示使用仓库默认位置 ``<repo>/web/dist``
        （存在 index.html 才启用托管）；传入显式路径则按该路径探测。

    说明
    ----
    - ``build_commit`` 在应用创建时从环境变量 ``AICLIP_BUILD_COMMIT`` 解析，
      缺省为 ``"local"``；不会读取运行机器的 git HEAD 进行伪装。
    - 本函数无全局状态，测试可为不同静态目录分别创建独立实例。
    """
    dist_dir: Path = (DEFAULT_WEB_DIST if web_dist is None else Path(web_dist)).resolve()
    build_commit: str = resolve_build_commit()

    app = FastAPI(
        title="AIclip Phase-3 API (DU-01 skeleton)",
        version=API_VERSION,
        description=(
            "AIclip 第三阶段 DU-01 最小真实后端骨架：健康检查、固定版本元信息、"
            "可选同源静态托管。业务端点将在后续 DU 按 ARCHITECTURE 契约接入。"
        ),
        docs_url="/docs",
        redoc_url=None,
        openapi_url="/openapi.json",
    )
    # 同源部署：有意不添加 CORSMiddleware（见模块 docstring 与 DU-01 约束）。

    # ------------------------------------------------------------------
    # API 路由（先注册，确保精确匹配优先于一切回退路由）
    # ------------------------------------------------------------------

    @app.get("/api/health", response_model=HealthResponse, tags=["system"])
    async def api_health() -> HealthResponse:
        """存活探针：FastAPI 进程与路由真实可达即 ok。"""
        return HealthResponse()

    @app.get("/api/meta", response_model=MetaResponse, tags=["system"])
    async def api_meta() -> MetaResponse:
        """固定版本元信息与四阶段导航（P3-R002 验收点）。"""
        return MetaResponse(
            app_name=APP_NAME,
            version=API_VERSION,
            phase=PHASE,
            du=CURRENT_DU,
            release_stage=RELEASE_STAGE,
            baseline_commit=BASELINE_COMMIT,
            build_commit=build_commit,
            stages=stages(),
        )

    @app.api_route(
        "/api/{unhandled_path:path}",
        methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        include_in_schema=False,
    )
    async def api_unknown(unhandled_path: str) -> JSONResponse:
        """未知 /api/ 路径：JSON 404，不允许被静态回退吞成 HTML。"""
        return JSONResponse(
            status_code=404,
            content={
                "error": "api_not_found",
                "detail": f"未知的 API 路径：/api/{unhandled_path}",
            },
        )

    # ------------------------------------------------------------------
    # 静态托管与 SPA 深链回退
    # ------------------------------------------------------------------
    index_file: Path = dist_dir / "index.html"
    is_built: bool = index_file.is_file()

    if is_built:
        assets_dir: Path = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa_fallback(full_path: str) -> FileResponse:
            """任意已构建的非 API GET 路径：真实静态文件优先，否则回退 index.html。"""
            candidate: Path | None = _resolve_static_file(dist_dir, full_path)
            if candidate is not None:
                return FileResponse(candidate)
            return FileResponse(index_file)
    else:

        @app.get("/{full_path:path}", include_in_schema=False)
        async def not_built(full_path: str) -> JSONResponse:
            """未构建：返回明确 JSON 指引，而不是异常或 HTML 错误页。"""
            return JSONResponse(
                status_code=503,
                content=build_static_not_built_payload(),
            )

    # ------------------------------------------------------------------
    # 统一 JSON 错误形状（含 404/405/校验失败，保证 API 面向机器可读）
    # ------------------------------------------------------------------

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": "http_error", "detail": str(exc.detail)},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": "validation_failed", "detail": _jsonable(exc.errors())},
        )

    return app


def _resolve_static_file(root: Path, relative: str) -> Path | None:
    """把 URL 路径安全解析为 root 内的普通文件；越界/目录/不存在返回 None。"""
    if not relative:
        return None
    candidate: Path
    try:
        candidate = (root / relative).resolve()
    except OSError:
        return None
    try:
        candidate.relative_to(root)
    except ValueError:
        return None  # ../ 等越界尝试：不泄露 root 之外任何文件
    if candidate.is_file():
        return candidate
    return None


def _jsonable(errors: Any) -> Any:
    """把 pydantic/FastAPI 校验错误转换为可 JSON 序列化的结构（异常对象转字符串）。"""
    return json.loads(json.dumps(errors, default=str, ensure_ascii=False))


def default_web_dist() -> Path:
    """仓库默认前端构建目录（存在与否由 create_app 探测）。"""
    return DEFAULT_WEB_DIST


#: 全局应用实例（uvicorn server.app:app）。默认探测仓库 web/dist。
app: FastAPI = create_app()
