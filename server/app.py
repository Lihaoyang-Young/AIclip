"""AIclip Phase-3 FastAPI application (DU-01/02 + DU-03 real assets).

Importing this module and generating OpenAPI never opens or creates a database.
The configured ``AICLIP_DATA_DIR`` is initialized by FastAPI lifespan (or on the
first real persistence service call for explicit ASGI embedding).  No historical
Streamlit outputs are imported automatically.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from core.filesystem import io_path
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.staticfiles import StaticFiles

from server.agent import AgentService
from server.analysis import AnalysisService
from server.artifacts import ArtifactService
from server.assets import AssetService
from server.config import Settings
from server.database import Database
from server.jobs import JobService
from server.generation import GenerationService
from server.generation_models import (
    GenerationActionRequest,
    GenerationActionResponse,
    GenerationAdoptRequest,
    GenerationAdoptResponse,
    GenerationAuthorizeRequest,
    GenerationAuthorizeResponse,
    GenerationListResponse,
    GenerationPolicyResponse,
    GenerationPolicyUpdate,
    GenerationRequestCreate,
    GenerationRequestCreateResponse,
    GenerationSuggestionJobCreate,
    ProviderCapabilityResponse,
)
from server.plans import PlanService
from server.matching import MatchingService
from server.matching_models import MatchCommand, MatchResponse, MatchRenderCommand

from server.timeline import TimelineService
from server.effects import RegistryResponse
from server.workspace import WorkspaceReader
from server.timeline_models import (
    MAX_AUTHORIZATION_GRANTS,
    TimelineCommandRequest,
    TimelineCommandResponse,
    TimelineEnvelope,
    TimelineExportRequest,
    TimelineHistoryResponse,
    TimelineCommandPreview,
)

from server.shooting import ShootingService
from server.shooting_models import PlanCommand, PlanningResponse, PlanningCommandResponse, PlanningConflictResponse
from server.models import (
    API_VERSION,
    APP_NAME,
    BASELINE_COMMIT,
    CURRENT_DU,
    PHASE,
    RELEASE_STAGE,
    AgentTaskCreateRequest,
    ApprovalRequest,
    ApprovalResponse,
    ArtifactListResponse,
    AssessmentJobCreateRequest,
    AssetListResponse,
    AssetResponse,
    AuthResponse,
    AuthorizationCreateRequest,
    AuthorizationListResponse,
    AuthorizationResponse,
    ConflictResponse,
    ErrorResponse,
    HealthResponse,
    JobCreateResponse,
    JobListResponse,
    JobResponse,
    JobRetryRequest,
    LoginRequest,
    MetaResponse,
    NormalizationAuthorizationCreateRequest,
    NormalizationAuthorizationResponse,
    NormalizationScopePreviewRequest,
    NormalizationScopePreviewResponse,
    ProjectCreateRequest,
    ProjectListResponse,
    ProjectPatchRequest,
    ProjectResponse,
    RegisterRequest,
    WorkspaceResponse,
    TimelineErrorResponse,
    build_static_not_built_payload,
    resolve_build_commit,
    stages,
)
from server.security import FailureThrottler, RateLimited, normalize_username, token_hash
from server.services import AuthService, ProjectService, ServiceError, SessionPrincipal

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
DEFAULT_WEB_DIST: Path = REPO_ROOT / "web" / "dist"
SESSION_COOKIE = "aiclip_session"
CSRF_COOKIE = "aiclip_csrf"
CSRF_HEADER = "X-CSRF-Token"

_ERROR_RESPONSES = {
    401: {"model": ErrorResponse},
    403: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse, "description": "Unprocessable Content"},
    429: {"model": ErrorResponse},
}

_TIMELINE_ERROR_RESPONSES = {
    **_ERROR_RESPONSES,
    409: {"model": TimelineErrorResponse},
    # Pin the 413 phrase across Python 3.12 and 3.13.
    413: {"model": ErrorResponse, "description": "Content Too Large"},
}


def _trace_id(request: Request) -> str:
    existing = getattr(request.state, "trace_id", None)
    if existing:
        return str(existing)
    value = uuid.uuid4().hex
    request.state.trace_id = value
    return value


def _error_content(
    request: Request, error: ServiceError
) -> dict[str, str | bool | int]:
    content: dict[str, str | bool | int] = {
        "code": error.code,
        "message": error.message,
        "retryable": error.retryable,
        "trace_id": _trace_id(request),
    }
    if error.current_revision is not None:
        content["current_revision"] = error.current_revision
    if error.details is not None:
        content["details"] = error.details
    return content


def _origin_tuple(value: str) -> tuple[str, str | None, int | None] | None:
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
            return None
        port = parsed.port
        if port is None:
            port = 443 if parsed.scheme == "https" else 80
        return parsed.scheme.lower(), parsed.hostname.lower(), port
    except (ValueError, UnicodeError):
        return None


def _same_origin(request: Request, *, signal_required: bool) -> None:
    """Strict browser-origin guard; never treats ``same-site`` as same-origin."""
    origin = request.headers.get("origin")
    fetch_site = request.headers.get("sec-fetch-site")
    if fetch_site is not None and fetch_site.strip().casefold() != "same-origin":
        raise ServiceError(403, "cross_origin_denied", "只允许同源请求")
    if origin is not None:
        actual = _origin_tuple(origin)
        expected = _origin_tuple(f"{request.url.scheme}://{request.headers.get('host', '')}")
        if actual is None or expected is None or actual != expected:
            raise ServiceError(403, "cross_origin_denied", "只允许同源请求")
    elif signal_required and fetch_site is None:
        # Public credential-changing endpoints require at least one browser
        # provenance signal.  Non-browser clients can explicitly supply Origin.
        raise ServiceError(403, "origin_required", "登录与注册请求必须包含同源 Origin")


def _throttle_key(request: Request, scope: str, username: str | None = None) -> str:
    host = request.client.host if request.client is not None else "unknown"
    suffix = ""
    if username is not None:
        try:
            _, normalized = normalize_username(username)
        except ValueError:
            normalized = username.strip().casefold()
        suffix = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return f"{scope}:{host}:{suffix}"


def _csrf_values_match(cookie_value: str | None, header_value: str | None) -> bool:
    if not cookie_value or not header_value:
        return False
    try:
        return hmac.compare_digest(cookie_value, header_value)
    except (TypeError, UnicodeEncodeError):
        # compare_digest rejects non-ASCII str input; malformed CSRF is a
        # client authentication failure, never an unhandled server error.
        return False


def _set_auth_cookies(
    response: Response, tokens: Any, settings: Settings
) -> None:
    common = {
        "path": "/",
        "secure": settings.secure_cookies,
        "samesite": "strict",
        "max_age": settings.session_ttl_seconds,
    }
    response.set_cookie(
        SESSION_COOKIE, tokens.session_token, httponly=True, **common
    )
    # The SPA reads this value for X-CSRF-Token; only the session cookie is
    # HttpOnly.  Raw values are never returned in JSON or persisted to SQLite.
    response.set_cookie(
        CSRF_COOKIE, tokens.csrf_token, httponly=False, **common
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        SESSION_COOKIE,
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="strict",
    )
    response.delete_cookie(
        CSRF_COOKIE,
        path="/",
        secure=settings.secure_cookies,
        httponly=False,
        samesite="strict",
    )


def create_app(
    web_dist: Path | None = None,
    *,
    data_dir: Path | str | None = None,
    secure_cookies: bool | None = None,
) -> FastAPI:
    """Build an isolated app; tests should pass a temporary ``data_dir``."""
    dist_dir = (DEFAULT_WEB_DIST if web_dist is None else Path(web_dist)).resolve()
    build_commit = resolve_build_commit()
    settings = Settings.from_env(
        data_dir=data_dir, secure_cookies=secure_cookies
    )
    database = Database(settings)
    auth = AuthService(database)
    projects = ProjectService(database)
    assets = AssetService(database, settings, projects)
    jobs = JobService(database, projects)
    shooting = ShootingService(database, projects, settings)
    matching = MatchingService(database, projects, assets, shooting, settings)
    artifacts = ArtifactService(database, settings, projects, jobs)
    timelines = TimelineService(database, projects, assets, jobs)
    plans = PlanService(database, projects, jobs, timelines)
    analysis = AnalysisService(
        settings, database, projects, assets, jobs, plans, artifacts, timelines,
    )
    agents = AgentService(settings, database, projects, assets, jobs, timelines)
    generation = GenerationService(
        settings, database, projects, assets, jobs, timelines, agents, matching,
    )
    workspace_reader = WorkspaceReader(
        database, projects, assets, jobs, artifacts, plans, timelines,
    )
    throttler = FailureThrottler(limit=5, window_seconds=60)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        database.initialize()
        yield

    app = FastAPI(
        title="AIclip Phase-3 API (DU-11 controlled generation)",
        version=API_VERSION,
        description=(
            "AIclip 第三阶段 DU-11：受控辅助生成建议、逐次授权、持久任务、"
            "候选审核与统一Timeline导出；保留DU-01至10累计能力。"
        ),
        docs_url="/docs",
        redoc_url=None,
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.database = database
    app.state.auth_service = auth
    app.state.project_service = projects
    app.state.resource_service = projects.resources
    app.state.asset_service = assets
    app.state.job_service = jobs
    app.state.plan_service = plans
    app.state.shooting_service = shooting
    app.state.matching_service = matching
    app.state.artifact_service = artifacts
    app.state.analysis_service = analysis
    app.state.timeline_service = timelines
    app.state.agent_service = agents
    app.state.generation_service = generation
    app.state.workspace_reader = workspace_reader
    app.state.auth_throttler = throttler

    def require_session(request: Request) -> SessionPrincipal:
        principal = auth.get_session(request.cookies.get(SESSION_COOKIE))
        if principal is None:
            raise ServiceError(401, "authentication_required", "请登录后继续")
        return principal

    def require_csrf(
        request: Request, principal: SessionPrincipal = Depends(require_session)
    ) -> SessionPrincipal:
        _same_origin(request, signal_required=False)
        cookie_value = request.cookies.get(CSRF_COOKIE)
        header_value = request.headers.get(CSRF_HEADER)
        if not _csrf_values_match(cookie_value, header_value):
            raise ServiceError(403, "csrf_failed", "安全令牌缺失或不匹配")
        try:
            supplied_hash = token_hash(header_value)
        except (UnicodeEncodeError, ValueError):
            raise ServiceError(403, "csrf_failed", "安全令牌缺失或不匹配")
        if not hmac.compare_digest(supplied_hash, principal.csrf_hash):
            raise ServiceError(403, "csrf_failed", "安全令牌与会话不匹配")
        return principal

    def require_logout_csrf(request: Request) -> str:
        """Allow safe logout retries without granting access to any other API."""
        _same_origin(request, signal_required=False)
        cookie_value = request.cookies.get(CSRF_COOKIE)
        header_value = request.headers.get(CSRF_HEADER)
        if not _csrf_values_match(cookie_value, header_value):
            raise ServiceError(403, "csrf_failed", "安全令牌缺失或不匹配")
        try:
            return token_hash(header_value)
        except (UnicodeEncodeError, ValueError):
            raise ServiceError(403, "csrf_failed", "安全令牌缺失或不匹配")

    def run_throttled(request: Request, key: str, operation: Any) -> Any:
        try:
            throttler.check(key)
        except RateLimited as exc:
            raise ServiceError(
                429,
                "auth_throttled",
                f"失败次数过多，请在{exc.retry_after}秒后重试",
                retryable=True,
            ) from exc
        try:
            result = operation()
        except ServiceError as exc:
            if exc.code not in {"auth_throttled", "cross_origin_denied", "origin_required"}:
                throttler.failure(key)
            raise
        throttler.success(key)
        return result

    # Existing DU-01 routes remain before every fallback.
    @app.get("/api/health", response_model=HealthResponse, tags=["system"])
    def api_health() -> HealthResponse:
        return HealthResponse()

    @app.get("/api/meta", response_model=MetaResponse, tags=["system"])
    def api_meta() -> MetaResponse:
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

    @app.post(
        "/api/auth/register",
        response_model=AuthResponse,
        status_code=201,
        responses=_ERROR_RESPONSES,
        tags=["auth"],
    )
    def api_register(request: Request, payload: RegisterRequest) -> JSONResponse:
        _same_origin(request, signal_required=True)
        key = _throttle_key(request, "register")
        result = run_throttled(
            request, key, lambda: auth.register(payload.username, payload.password)
        )
        response = JSONResponse(
            status_code=201,
            content=result.response.model_dump(mode="json"),
            headers={"Cache-Control": "no-store"},
        )
        _set_auth_cookies(response, result.tokens, settings)
        return response

    @app.post(
        "/api/auth/login",
        response_model=AuthResponse,
        responses=_ERROR_RESPONSES,
        tags=["auth"],
    )
    def api_login(request: Request, payload: LoginRequest) -> JSONResponse:
        _same_origin(request, signal_required=True)
        key = _throttle_key(request, "login", payload.username)
        result = run_throttled(
            request,
            key,
            lambda: auth.login(
                payload.username,
                payload.password,
                request.cookies.get(SESSION_COOKIE),
            ),
        )
        response = JSONResponse(
            status_code=200,
            content=result.response.model_dump(mode="json"),
            headers={"Cache-Control": "no-store"},
        )
        _set_auth_cookies(response, result.tokens, settings)
        return response

    @app.get(
        "/api/auth/me",
        response_model=AuthResponse,
        responses=_ERROR_RESPONSES,
        tags=["auth"],
    )
    def api_me(principal: SessionPrincipal = Depends(require_session)) -> AuthResponse:
        return auth.me(principal)

    @app.post(
        "/api/auth/logout",
        status_code=204,
        responses=_ERROR_RESPONSES,
        tags=["auth"],
    )
    def api_logout(
        request: Request,
        csrf_hash: str = Depends(require_logout_csrf),
    ) -> Response:
        auth.logout_token(request.cookies.get(SESSION_COOKIE), csrf_hash)
        response = Response(status_code=204, headers={"Cache-Control": "no-store"})
        _clear_auth_cookies(response, settings)
        return response

    @app.get(
        "/api/projects",
        response_model=ProjectListResponse,
        responses=_ERROR_RESPONSES,
        tags=["projects"],
    )
    def api_list_projects(
        principal: SessionPrincipal = Depends(require_session),
    ) -> ProjectListResponse:
        return projects.list(principal.user_id)

    @app.post(
        "/api/projects",
        response_model=ProjectResponse,
        status_code=201,
        responses={200: {"model": ProjectResponse}, **_ERROR_RESPONSES},
        tags=["projects"],
    )
    def api_create_project(
        payload: ProjectCreateRequest,
        response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> ProjectResponse:
        project, created = projects.create(
            principal.user_id,
            payload.name,
            payload.start_mode,
            payload.idempotency_key,
        )
        response.status_code = 201 if created else 200
        response.headers["Cache-Control"] = "no-store"
        return project

    @app.get(
        "/api/projects/{project_id}",
        response_model=ProjectResponse,
        responses=_ERROR_RESPONSES,
        tags=["projects"],
    )
    def api_get_project(
        project_id: str, principal: SessionPrincipal = Depends(require_session)
    ) -> ProjectResponse:
        return projects.get(principal.user_id, project_id)

    @app.patch(
        "/api/projects/{project_id}",
        response_model=ProjectResponse,
        responses={**_ERROR_RESPONSES, 409: {"model": ConflictResponse}},
        tags=["projects"],
    )
    def api_patch_project(
        project_id: str,
        payload: ProjectPatchRequest,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> ProjectResponse:
        return projects.patch(
            principal.user_id,
            project_id,
            name=payload.name,
            active_stage=payload.active_stage,
            expected_revision=payload.expected_revision,
        )

    @app.delete(
        "/api/projects/{project_id}",
        status_code=204,
        responses={
            202: {"model": ProjectResponse},
            204: {"description": "Project marked deleted; no response body"},
            **_ERROR_RESPONSES,
            409: {"model": ConflictResponse},
        },
        tags=["projects"],
    )
    def api_delete_project(
        project_id: str,
        expected_revision: int = Query(ge=1),
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> Response:
        status, project = projects.delete(
            principal.user_id, project_id, expected_revision=expected_revision
        )
        if status == 204:
            return Response(status_code=204)
        assert project is not None
        return JSONResponse(
            status_code=202, content=project.model_dump(mode="json")
        )

    @app.post(
        "/api/projects/{project_id}/assets",
        response_model=AssetResponse,
        status_code=201,
        responses={200: {"model": AssetResponse}, **_ERROR_RESPONSES},
        tags=["assets"],
        # Bound the raw multipart body before parsing, including up to 1 MiB of
        # form overhead; AssetService separately enforces the exact file bytes.
        max_body_size=settings.max_upload_bytes + 1024 * 1024,
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "multipart/form-data": {
                        "schema": {
                            "type": "object",
                            "required": ["file", "expected_revision"],
                            "properties": {
                                "file": {"type": "string", "format": "binary"},
                                "expected_revision": {"type": "integer", "minimum": 1},
                                "idempotency_key": {"type": "string", "minLength": 1, "maxLength": 128},
                                "media_type": {"type": "string", "enum": ["video", "audio"], "default": "video"},
                            },
                        }
                    }
                },
            }
        },
    )
    async def api_upload_asset(
        project_id: str,
        request: Request,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> JSONResponse:
        upload: UploadFile | None = None
        try:
            try:
                form = await request.form()
            except Exception as exc:
                raise ServiceError(
                    422, "invalid_multipart", "上传表单格式不正确，请重新选择文件",
                ) from exc
            candidates = form.getlist("file")
            if len(candidates) != 1 or not isinstance(candidates[0], UploadFile):
                raise ServiceError(
                    422, "validation_failed", "每次上传必须且只能选择一个文件",
                )
            upload = candidates[0]
            raw_revision = form.get("expected_revision")
            try:
                expected_revision = int(raw_revision) if isinstance(raw_revision, str) else 0
            except ValueError:
                expected_revision = 0
            if expected_revision < 1:
                raise ServiceError(
                    422, "validation_failed", "expected_revision必须为正整数",
                )
            raw_key = form.get("idempotency_key")
            if raw_key is not None and not isinstance(raw_key, str):
                raise ServiceError(422, "validation_failed", "幂等键必须是字符串")
            raw_media_type = form.get("media_type", "video")
            if not isinstance(raw_media_type, str):
                raise ServiceError(422, "validation_failed", "素材类型必须是字符串")
            asset, created = await assets.upload(
                owner_id=principal.user_id,
                project_id=project_id,
                upload=upload,
                expected_revision=expected_revision,
                idempotency_key=raw_key,
                media_type=raw_media_type,
            )
        finally:
            if upload is not None:
                await upload.close()
        return JSONResponse(
            status_code=201 if created else 200,
            content=asset.model_dump(mode="json"),
            headers={"Cache-Control": "no-store"},
        )

    @app.get(
        "/api/projects/{project_id}/assets",
        response_model=AssetListResponse,
        responses=_ERROR_RESPONSES,
        tags=["assets"],
    )
    def api_list_assets(
        project_id: str, principal: SessionPrincipal = Depends(require_session),
    ) -> AssetListResponse:
        return assets.list(principal.user_id, project_id)

    @app.head(
        "/api/projects/{project_id}/assets/{asset_id}/media",
        include_in_schema=False,
    )
    @app.get(
        "/api/projects/{project_id}/assets/{asset_id}/media",
        responses=_ERROR_RESPONSES,
        tags=["assets"],
    )
    def api_asset_media(
        project_id: str,
        asset_id: str,
        download: bool = False,
        proxy: bool = False,
        principal: SessionPrincipal = Depends(require_session),
    ) -> FileResponse:
        if proxy:
            path, asset = assets.proxy_path(principal.user_id, project_id, asset_id)
        else:
            path, asset = assets.media_path(principal.user_id, project_id, asset_id)
        return FileResponse(
            io_path(path),
            media_type="video/mp4" if proxy else asset["mime_type"],
            filename=asset["display_name"],
            content_disposition_type="attachment" if download else "inline",
            headers={"Cache-Control": "private, no-store"},
        )

    @app.get(
        "/api/projects/{project_id}/workspace",
        response_model=WorkspaceResponse,
        responses=_ERROR_RESPONSES,
        tags=["workspace"],
    )
    def api_workspace(
        project_id: str, principal: SessionPrincipal = Depends(require_session),
    ) -> WorkspaceResponse:
        return workspace_reader.read(principal.user_id, project_id)

    @app.get("/api/generation/providers", response_model=ProviderCapabilityResponse,
             responses=_ERROR_RESPONSES, tags=["generation"])
    def api_generation_providers(
        principal: SessionPrincipal = Depends(require_session),
    ) -> ProviderCapabilityResponse:
        return generation.capabilities()

    @app.get("/api/projects/{project_id}/generation", response_model=GenerationListResponse,
             responses=_ERROR_RESPONSES, tags=["generation"])
    def api_generation_list(
        project_id: str, principal: SessionPrincipal = Depends(require_session),
    ) -> GenerationListResponse:
        return generation.list(principal.user_id, project_id)

    @app.post("/api/projects/{project_id}/generation/policy", response_model=GenerationPolicyResponse,
              responses=_ERROR_RESPONSES, tags=["generation"])
    def api_generation_policy(
        project_id: str, payload: GenerationPolicyUpdate,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> GenerationPolicyResponse:
        return generation.update_policy(principal.user_id, project_id, payload)

    @app.post("/api/projects/{project_id}/generation/suggestion-jobs", response_model=JobCreateResponse,
              status_code=202, responses={200: {"model": JobCreateResponse}, **_ERROR_RESPONSES},
              tags=["generation", "jobs"])
    def api_generation_suggestions(
        project_id: str, payload: GenerationSuggestionJobCreate, response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> JobCreateResponse:
        result = generation.create_suggestions(principal.user_id, project_id, payload)
        response.status_code = 202 if result.created else 200
        return result

    @app.post("/api/projects/{project_id}/generation/requests", response_model=GenerationRequestCreateResponse,
              status_code=201, responses={200: {"model": GenerationRequestCreateResponse}, **_ERROR_RESPONSES},
              tags=["generation"])
    def api_generation_request(
        project_id: str, payload: GenerationRequestCreate, response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> GenerationRequestCreateResponse:
        result = generation.create_request(principal.user_id, project_id, payload)
        response.status_code = 201 if result.created else 200
        return result

    @app.post(
        "/api/projects/{project_id}/generation/requests/{request_id}/authorize",
        response_model=GenerationAuthorizeResponse, status_code=202,
        responses={200: {"model": GenerationAuthorizeResponse}, **_ERROR_RESPONSES}, tags=["generation"],
    )
    def api_generation_authorize(
        project_id: str, request_id: str, payload: GenerationAuthorizeRequest, response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> GenerationAuthorizeResponse:
        result = generation.authorize(principal.user_id, project_id, request_id, payload)
        response.status_code = 202 if result.created else 200
        return result

    @app.post(
        "/api/projects/{project_id}/generation/requests/{request_id}/reconcile",
        response_model=JobCreateResponse, status_code=202,
        responses={200: {"model": JobCreateResponse}, **_ERROR_RESPONSES}, tags=["generation"],
    )
    def api_generation_reconcile(
        project_id: str, request_id: str, payload: GenerationActionRequest, response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> JobCreateResponse:
        result = generation.reconcile(principal.user_id, project_id, request_id, payload)
        response.status_code = 202 if result.created else 200
        return result

    @app.post(
        "/api/projects/{project_id}/generation/requests/{request_id}/cancel",
        response_model=GenerationActionResponse, responses=_ERROR_RESPONSES, tags=["generation"],
    )
    def api_generation_cancel(
        project_id: str, request_id: str, payload: GenerationActionRequest,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> GenerationActionResponse:
        return generation.cancel(principal.user_id, project_id, request_id, payload)

    @app.post(
        "/api/projects/{project_id}/generation/requests/{request_id}/discard",
        response_model=GenerationActionResponse, responses=_ERROR_RESPONSES, tags=["generation"],
    )
    def api_generation_discard(
        project_id: str, request_id: str, payload: GenerationActionRequest,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> GenerationActionResponse:
        return generation.discard(principal.user_id, project_id, request_id, payload)

    @app.post(
        "/api/projects/{project_id}/generation/requests/{request_id}/adopt",
        response_model=GenerationAdoptResponse, responses=_TIMELINE_ERROR_RESPONSES, tags=["generation"],
    )
    def api_generation_adopt(
        project_id: str, request_id: str, payload: GenerationAdoptRequest,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> GenerationAdoptResponse:
        return generation.adopt(principal.user_id, project_id, request_id, payload)

    @app.get(
        "/api/projects/{project_id}/timeline",
        response_model=TimelineEnvelope,
        responses=_TIMELINE_ERROR_RESPONSES,
        tags=["timeline"],
    )
    def api_timeline(
        project_id: str, principal: SessionPrincipal = Depends(require_session),
    ) -> TimelineEnvelope:
        return timelines.get_or_create(principal.user_id, project_id)

    @app.get(
        "/api/projects/{project_id}/timeline/history",
        response_model=TimelineHistoryResponse,
        responses=_TIMELINE_ERROR_RESPONSES,
        tags=["timeline"],
    )
    def api_timeline_history(
        project_id: str, principal: SessionPrincipal = Depends(require_session),
    ) -> TimelineHistoryResponse:
        return timelines.history(principal.user_id, project_id)

    @app.post(
        "/api/projects/{project_id}/commands",
        response_model=TimelineCommandResponse,
        responses=_TIMELINE_ERROR_RESPONSES,
        tags=["timeline"],
    )
    def api_timeline_commands(
        project_id: str,
        payload: TimelineCommandRequest,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> TimelineCommandResponse:
        return timelines.execute(principal.user_id, project_id, payload)

    @app.get("/api/effects", response_model=RegistryResponse, tags=["effects"])
    def api_effect_registry(principal: SessionPrincipal = Depends(require_session)) -> RegistryResponse:
        from server.effects import registry
        return RegistryResponse.model_validate(registry())

    @app.post("/api/projects/{project_id}/command-previews",
              response_model=TimelineCommandPreview, responses=_TIMELINE_ERROR_RESPONSES,
              tags=["timeline"])
    def api_command_preview(
        project_id: str, payload: TimelineCommandRequest,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> TimelineCommandPreview:
        return timelines.preview_commands(principal.user_id, project_id, payload)

    @app.post(
        "/api/projects/{project_id}/normalization-scope-previews",
        response_model=NormalizationScopePreviewResponse,
        responses=_TIMELINE_ERROR_RESPONSES,
        tags=["timeline", "audio"],
    )
    def api_normalization_scope_preview(
        project_id: str, payload: NormalizationScopePreviewRequest,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> NormalizationScopePreviewResponse:
        return NormalizationScopePreviewResponse.model_validate(
            timelines.normalization_scope_preview(principal.user_id, project_id, payload)
        )

    @app.post(
        "/api/projects/{project_id}/normalization-authorizations",
        response_model=NormalizationAuthorizationResponse,
        status_code=201,
        responses={200: {"model": NormalizationAuthorizationResponse}, **_TIMELINE_ERROR_RESPONSES},
        tags=["timeline", "audio"],
    )
    def api_create_normalization_authorization(
        project_id: str, payload: NormalizationAuthorizationCreateRequest,
        response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> NormalizationAuthorizationResponse:
        result, created = timelines.create_normalization_authorization(
            principal.user_id, project_id, payload,
        )
        response.status_code = 201 if created else 200
        return NormalizationAuthorizationResponse.model_validate(result)

    @app.post("/api/projects/{project_id}/preview-jobs", response_model=JobCreateResponse,
              status_code=202, responses={200: {"model": JobCreateResponse}, **_TIMELINE_ERROR_RESPONSES},
              tags=["timeline", "jobs"])
    def api_create_preview(
        project_id: str, payload: TimelineExportRequest, response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> JobCreateResponse:
        from server.preview import PreviewService
        job, project, created = PreviewService(timelines).create(principal.user_id, project_id, payload)
        response.status_code = 202 if created else 200
        return JobCreateResponse(job=job, project=project, created=created)

    @app.post(
        "/api/projects/{project_id}/agent-tasks",
        response_model=JobCreateResponse,
        status_code=202,
        responses={200: {"model": JobCreateResponse}, **_ERROR_RESPONSES},
        tags=["agent"],
    )
    def api_create_agent_task(
        project_id: str,
        payload: AgentTaskCreateRequest,
        response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> JobCreateResponse:
        job, project, created = agents.create_task(principal.user_id, project_id, payload)
        response.status_code = 202 if created else 200
        return JobCreateResponse(job=job, project=project, created=created)

    @app.post(
        "/api/projects/{project_id}/authorizations",
        response_model=AuthorizationResponse,
        status_code=201,
        responses={200: {"model": AuthorizationResponse}, **_TIMELINE_ERROR_RESPONSES},
        tags=["agent"],
    )
    def api_create_authorization(
        project_id: str,
        payload: AuthorizationCreateRequest,
        response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> AuthorizationResponse:
        result, created = agents.approve(principal.user_id, project_id, payload)
        response.status_code = 201 if created else 200
        return result

    @app.get(
        "/api/projects/{project_id}/authorizations",
        response_model=AuthorizationListResponse,
        responses=_ERROR_RESPONSES,
        tags=["agent"],
    )
    def api_list_authorizations(
        project_id: str, principal: SessionPrincipal = Depends(require_session),
    ) -> AuthorizationListResponse:
        return agents.list_authorizations(principal.user_id, project_id)

    @app.post(
        "/api/projects/{project_id}/export-jobs",
        response_model=JobCreateResponse,
        status_code=202,
        responses={200: {"model": JobCreateResponse}, **_TIMELINE_ERROR_RESPONSES},
        tags=["timeline", "jobs"],
    )
    def api_create_export(
        project_id: str,
        payload: TimelineExportRequest,
        response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> JobCreateResponse:
        job, project, created = timelines.create_export(
            principal.user_id, project_id, timeline_id=payload.timeline_id,
            expected_revision=payload.expected_revision,
            idempotency_key=payload.idempotency_key,
            normalization_authorization_id=payload.normalization_authorization_id,
        )
        response.status_code = 202 if created else 200
        return JobCreateResponse(job=job, project=project, created=created)

    @app.post(
        "/api/projects/{project_id}/subtitle-recovery-jobs",
        response_model=JobCreateResponse,
        status_code=202,
        responses={200: {"model": JobCreateResponse}, **_TIMELINE_ERROR_RESPONSES},
        tags=["timeline", "jobs"],
    )
    def api_recover_subtitles(
        project_id: str,
        payload: TimelineExportRequest,
        response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> JobCreateResponse:
        from server.timeline_subtitles import LegacySubtitleRestorer
        job, project, created = LegacySubtitleRestorer(analysis).request_recovery(
            principal.user_id, project_id, timeline_id=payload.timeline_id,
            expected_revision=payload.expected_revision, idempotency_key=payload.idempotency_key,
        )
        response.status_code = 202 if created else 200
        return JobCreateResponse(job=job, project=project, created=created)

    @app.get('/api/projects/{project_id}/plans', response_model=PlanningResponse,
             responses=_ERROR_RESPONSES, tags=['shooting'])
    def api_shooting_plan(project_id: str, principal: SessionPrincipal = Depends(require_session)):
        return shooting.get(principal.user_id, project_id)

    @app.post('/api/projects/{project_id}/plan-commands', response_model=PlanningCommandResponse,
              responses={**_ERROR_RESPONSES, 409: {'model': PlanningConflictResponse}}, tags=['shooting'],
              max_body_size=128 * 1024)
    def api_shooting_command(project_id: str, payload: PlanCommand,
                             principal: SessionPrincipal = Depends(require_csrf)):
        return shooting.execute(principal.user_id, project_id, payload)

    @app.get('/api/projects/{project_id}/shot-matches', response_model=MatchResponse, responses=_ERROR_RESPONSES, tags=['matching'])
    def api_matches(project_id: str, principal: SessionPrincipal = Depends(require_session)):
        return matching.get(principal.user_id, project_id)

    @app.post('/api/projects/{project_id}/match-commands', response_model=MatchResponse, responses=_ERROR_RESPONSES, tags=['matching'])
    def api_match_command(project_id: str, payload: MatchCommand, principal: SessionPrincipal = Depends(require_csrf)):
        return matching.execute(principal.user_id, project_id, payload)

    @app.post('/api/projects/{project_id}/match-render', response_model=JobCreateResponse, responses=_ERROR_RESPONSES, tags=['matching'])
    def api_match_render(project_id: str, payload: MatchRenderCommand, principal: SessionPrincipal = Depends(require_csrf)):
        return matching.queue_render(principal.user_id, project_id, payload, jobs)

    @app.post(
        "/api/projects/{project_id}/assessment-jobs",
        response_model=JobCreateResponse,
        status_code=201,
        responses={200: {"model": JobCreateResponse}, **_ERROR_RESPONSES},
        tags=["jobs"],
    )
    def api_create_assessment(
        project_id: str,
        payload: AssessmentJobCreateRequest,
        response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> JobCreateResponse:
        job, project, created = analysis.create_assessment(
            owner_id=principal.user_id,
            project_id=project_id,
            asset_ids=payload.asset_ids,
            goal=payload.goal,
            target_duration_us=payload.target_duration_us,
            prompt=payload.prompt,
            skill_id=payload.skill_id,
            mode=payload.mode,
            render_options=payload.render_options.model_dump(),
            expected_revision=payload.expected_revision,
            idempotency_key=payload.idempotency_key,
        )
        response.status_code = 201 if created else 200
        return JobCreateResponse(job=job, project=project, created=created)

    @app.post(
        "/api/projects/{project_id}/plan-approvals",
        response_model=ApprovalResponse,
        responses=_ERROR_RESPONSES,
        tags=["plans"],
    )
    def api_approve_plan(
        project_id: str,
        payload: ApprovalRequest,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> ApprovalResponse:
        project, approved = plans.approve(
            owner_id=principal.user_id,
            project_id=project_id,
            milestone=payload.milestone,
            plan_revision=payload.plan_revision,
            plan_hash=payload.plan_hash,
            expected_revision=payload.expected_revision,
            automatic=False,
        )
        return ApprovalResponse(project=project, approved=approved)

    @app.get(
        "/api/projects/{project_id}/jobs",
        response_model=JobListResponse,
        responses=_ERROR_RESPONSES,
        tags=["jobs"],
    )
    def api_list_jobs(
        project_id: str, principal: SessionPrincipal = Depends(require_session),
    ) -> JobListResponse:
        return jobs.list(principal.user_id, project_id)

    @app.get(
        "/api/projects/{project_id}/jobs/{job_id}",
        response_model=JobResponse,
        responses=_ERROR_RESPONSES,
        tags=["jobs"],
    )
    def api_get_job(
        project_id: str,
        job_id: str,
        principal: SessionPrincipal = Depends(require_session),
    ) -> JobResponse:
        return jobs.get(principal.user_id, project_id, job_id)

    @app.post(
        "/api/projects/{project_id}/jobs/{job_id}/cancel",
        response_model=JobResponse,
        responses=_ERROR_RESPONSES,
        tags=["jobs"],
    )
    def api_cancel_job(
        project_id: str,
        job_id: str,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> JobResponse:
        return jobs.cancel(principal.user_id, project_id, job_id)

    @app.post(
        "/api/projects/{project_id}/jobs/{job_id}/retry",
        response_model=JobResponse,
        responses={200: {"model": JobResponse}, 201: {"model": JobResponse}, **_ERROR_RESPONSES},
        tags=["jobs"],
    )
    def api_retry_job(
        project_id: str,
        job_id: str,
        payload: JobRetryRequest,
        response: Response,
        principal: SessionPrincipal = Depends(require_csrf),
    ) -> JobResponse:
        job, created = jobs.retry(
            owner_id=principal.user_id,
            project_id=project_id,
            job_id=job_id,
            expected_revision=payload.expected_revision,
            idempotency_key=payload.idempotency_key,
        )
        response.status_code = 201 if created else 200
        return job

    @app.get(
        "/api/projects/{project_id}/artifacts",
        response_model=ArtifactListResponse,
        responses=_ERROR_RESPONSES,
        tags=["artifacts"],
    )
    def api_list_artifacts(
        project_id: str, principal: SessionPrincipal = Depends(require_session),
    ) -> ArtifactListResponse:
        return artifacts.list(principal.user_id, project_id)

    @app.head(
        "/api/projects/{project_id}/artifacts/{artifact_id}/download",
        include_in_schema=False,
    )
    @app.get(
        "/api/projects/{project_id}/artifacts/{artifact_id}/download",
        responses=_ERROR_RESPONSES,
        tags=["artifacts"],
    )
    def api_download_artifact(
        project_id: str,
        artifact_id: str,
        inline: bool = False,
        principal: SessionPrincipal = Depends(require_session),
    ) -> FileResponse:
        path, artifact = artifacts.download_path(
            principal.user_id, project_id, artifact_id,
        )
        return FileResponse(
            io_path(path),
            media_type=artifact["mime_type"] or "video/mp4",
            filename=f"aiclip-revision-{artifact['revision']}.mp4",
            content_disposition_type="inline" if inline else "attachment",
            headers={"Cache-Control": "private, no-store"},
        )

    # This catch-all must stay after every real API registration.
    @app.api_route(
        "/api",
        methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        include_in_schema=False,
    )
    @app.api_route(
        "/api/{unhandled_path:path}",
        methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        include_in_schema=False,
    )
    def api_unknown(request: Request, unhandled_path: str = "") -> JSONResponse:
        message = f"未知的 API 路径：/api/{unhandled_path}"
        error = ServiceError(404, "api_not_found", message)
        return JSONResponse(
            status_code=404,
            content={
                **_error_content(request, error),
                # DU-01 compatibility fields; new clients consume `code`.
                "error": "api_not_found",
                "detail": message,
            },
        )

    index_file = dist_dir / "index.html"
    is_built = index_file.is_file()
    if is_built:
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa_fallback(full_path: str) -> FileResponse:
            candidate = _resolve_static_file(dist_dir, full_path)
            if candidate is not None:
                return FileResponse(candidate)
            return FileResponse(index_file)
    else:

        @app.get("/{full_path:path}", include_in_schema=False)
        def not_built(full_path: str) -> JSONResponse:
            return JSONResponse(
                status_code=503, content=build_static_not_built_payload()
            )

    @app.exception_handler(ServiceError)
    def service_exception_handler(request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_content(request, exc),
            headers={"Cache-Control": "no-store"},
        )

    @app.exception_handler(StarletteHTTPException)
    def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        if request.url.path.startswith("/api"):
            error = ServiceError(
                exc.status_code,
                "http_error",
                str(exc.detail),
                retryable=exc.status_code >= 500,
            )
            return JSONResponse(
                status_code=exc.status_code,
                content=_error_content(request, error),
                headers=exc.headers,
            )
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": "http_error", "detail": str(exc.detail)},
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        if request.url.path.endswith("/authorizations"):
            for violation in exc.errors():
                ctx = violation.get("ctx") or {}
                if (
                    tuple(violation.get("loc", ())) == ("body", "grants")
                    and violation.get("type") == "too_long"
                    and ctx.get("max_length") == MAX_AUTHORIZATION_GRANTS
                ):
                    error = ServiceError(
                        413, "authorization_limit",
                        "单次逐字段授权数量超过受支持提案全集上限，未执行任何授权",
                        details={"max_grants": MAX_AUTHORIZATION_GRANTS},
                    )
                    return JSONResponse(
                        status_code=413, content=_error_content(request, error),
                    )
        error = ServiceError(422, "validation_failed", "请求格式或字段不合法")
        return JSONResponse(status_code=422, content=_error_content(request, error))

    @app.exception_handler(Exception)
    def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        if request.url.path.startswith("/api"):
            error = ServiceError(
                500, "internal_error", "服务器处理失败", retryable=True
            )
            return JSONResponse(status_code=500, content=_error_content(request, error))
        return JSONResponse(status_code=500, content={"error": "internal_error"})

    return app


def _resolve_static_file(root: Path, relative: str) -> Path | None:
    if not relative:
        return None
    try:
        candidate = (root / relative).resolve()
    except OSError:
        return None
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    if candidate.is_file():
        return candidate
    return None


def _jsonable(errors: Any) -> Any:
    return json.loads(json.dumps(errors, default=str, ensure_ascii=False))


def default_web_dist() -> Path:
    return DEFAULT_WEB_DIST


# Global ASGI entry point.  Construction performs no filesystem/database writes.
app: FastAPI = create_app()
