import type { paths } from "./generated";
import type {
  AgentTaskCreateRequest,
  ApprovalRequest,
  ApprovalResponse,
  Asset,
  AssetListResponse,
  AssessmentJobCreateRequest,
  AuthResponse,
  Artifact,
  AuthorizationCreateRequest,
  AuthorizationListResponse,
  AuthorizationResponse,
  Job,
  JobCreateResponse,
  JobRetryRequest,
  LoginRequest,
  Project,
  ProjectCreateRequest,
  ProjectListResponse,
  ProjectPatchRequest,
  RegisterRequest,
  StageId,
  Workspace,
  Timeline,
  TimelineEnvelope,
  TimelineCommandRequest,
  TimelineCommandResponse,
  TimelineExportRequest,
  TimelineHistoryResponse,
  CommandPreview,
  NormalizationAuthorizationCreateRequest,
  NormalizationAuthorizationResponse,
  NormalizationScopePreviewRequest,
  NormalizationScopePreviewResponse,
  GenerationProviderResponse,
  GenerationSnapshot,
  GenerationPolicyUpdate,
  GenerationPolicyResponse,
  GenerationSuggestionJobCreate,
  GenerationRequestCreate,
  GenerationRequestCreateResponse,
  GenerationAuthorizeRequest,
  GenerationAuthorizeResponse,
  GenerationActionRequest,
  GenerationActionResponse,
  GenerationAdoptRequest,
  GenerationAdoptResponse,
} from "./contracts";

export type {
  AgentContext,
  AgentTaskCreateRequest,
  Asset,
  AuthResponse,
  AuthorizationCreateRequest,
  AuthorizationListResponse,
  AuthorizationResponse,
  Job,
  Project,
  ProjectCreateRequest,
  RenderOptions,
  StageId,
  StartMode,
  WorkflowMode,
  Workspace,
  Timeline,
  TimelineEnvelope,
  TimelineCommandRequest,
  TimelineCommandResponse,
  TimelineExportRequest,
  TimelineHistoryResponse,
  NormalizationAuthorizationCreateRequest,
  NormalizationAuthorizationResponse,
  NormalizationScopePreviewRequest,
  NormalizationScopePreviewResponse,
  GenerationProviderResponse,
  GenerationSnapshot,
  GenerationPolicyUpdate,
  GenerationPolicyResponse,
  GenerationSuggestionJobCreate,
  GenerationRequestCreate,
  GenerationRequestCreateResponse,
  GenerationAuthorizeRequest,
  GenerationAuthorizeResponse,
  GenerationActionRequest,
  GenerationActionResponse,
  GenerationAdoptRequest,
  GenerationAdoptResponse,
} from "./contracts";
export type AppMeta = paths["/api/meta"]["get"]["responses"][200]["content"]["application/json"];
export type Health = paths["/api/health"]["get"]["responses"][200]["content"]["application/json"];

export const SESSION_EXPIRED_EVENT = "aiclip:session-expired";
// The raw, non-HttpOnly double-submit cookie. Never persist it in web storage.
export const CSRF_COOKIE_NAME = "aiclip_csrf";

type ErrorDetails = {
  status: number | null;
  code: string;
  retryable: boolean;
  traceId: string | null;
  currentRevision: number | null;
  details?: Record<string, unknown> | null;
};

export class ApiError extends Error {
  readonly status: number | null;
  readonly code: string;
  readonly retryable: boolean;
  readonly traceId: string | null;
  readonly currentRevision: number | null;
  readonly details: Record<string, unknown> | null;

  constructor(message: string, details: ErrorDetails, options?: ErrorOptions) {
    super(message, options);
    this.name = "ApiError";
    this.status = details.status;
    this.code = details.code;
    this.retryable = details.retryable;
    this.traceId = details.traceId;
    this.currentRevision = details.currentRevision;
    this.details = details.details ?? null;
  }
}

type RequestOptions = {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number>;
  signal?: AbortSignal;
  expectedStatuses?: number[];
  notifyUnauthorized?: boolean;
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === "AbortError";
}

function defaultErrorMessage(status: number): string {
  switch (status) {
    case 401: return "登录状态已失效，请重新登录。";
    case 403: return "安全校验失败，或你没有权限执行此操作。";
    case 404: return "请求的内容不存在，或你没有访问权限。";
    case 409: return "项目已在其他地方更新，请载入最新版本后重试。";
    case 422: return "提交的信息不符合要求，请检查后重试。";
    case 429: return "操作太频繁，请稍等片刻再重试。";
    default: return `创作服务暂时不可用（HTTP ${status}），请稍后重试。`;
  }
}

function notifySessionExpired(message: string): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(SESSION_EXPIRED_EVENT, { detail: { message } }));
  }
}

function apiErrorFromResponse(
  status: number,
  data: unknown,
  notifyUnauthorized = true,
): ApiError {
  const envelope = isRecord(data) ? data : {};
  const message = typeof envelope.message === "string" && envelope.message.trim()
    ? envelope.message
    : defaultErrorMessage(status);
  const error = new ApiError(message, {
    status,
    code: typeof envelope.code === "string" ? envelope.code : `http_${status}`,
    retryable: typeof envelope.retryable === "boolean" ? envelope.retryable : status === 429 || status >= 500,
    traceId: typeof envelope.trace_id === "string" ? envelope.trace_id : null,
    currentRevision: typeof envelope.current_revision === "number" && Number.isInteger(envelope.current_revision)
      ? envelope.current_revision
      : null,
    details: isRecord(envelope.details) ? envelope.details : null,
  });
  if (status === 401 && notifyUnauthorized) notifySessionExpired(message);
  return error;
}

/** Return the exact cookie value; do not decode or store the token elsewhere. */
export function readCsrfCookie(cookieHeader = document.cookie): string | null {
  for (const item of cookieHeader.split(";")) {
    const entry = item.trim();
    const separator = entry.indexOf("=");
    if (separator > 0 && entry.slice(0, separator) === CSRF_COOKIE_NAME) {
      return entry.slice(separator + 1) || null;
    }
  }
  return null;
}

export function request<T>(
  path: string,
  options: RequestOptions,
  validate: (value: unknown) => value is T,
): Promise<T>;
export function request(
  path: string,
  options: RequestOptions,
  validate: (value: unknown) => boolean,
): Promise<unknown>;
export async function request(
  path: string,
  options: RequestOptions,
  validate: (value: unknown) => boolean,
): Promise<unknown> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    const csrfToken = readCsrfCookie();
    if (csrfToken) headers["X-CSRF-Token"] = csrfToken;
  }
  const query = options.query
    ? `?${new URLSearchParams(Object.entries(options.query).map(([key, value]) => [key, String(value)])).toString()}`
    : "";

  let response: Response;
  try {
    response = await fetch(`${path}${query}`, {
      method,
      credentials: "same-origin",
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw new ApiError(
      "无法连接创作服务，请确认服务已启动后重试。",
      { status: null, code: "network_error", retryable: true, traceId: null, currentRevision: null },
      { cause: error },
    );
  }

  let data: unknown;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text) as unknown;
    } catch (error) {
      if (response.ok) {
        throw new ApiError(
          "创作服务返回了无法读取的数据，请重试。",
          { status: response.status, code: "invalid_response", retryable: true, traceId: null, currentRevision: null },
          { cause: error },
        );
      }
    }
  }

  const expected = options.expectedStatuses ?? [200];
  if (!response.ok || !expected.includes(response.status)) {
    throw apiErrorFromResponse(
      response.status,
      data,
      options.notifyUnauthorized !== false,
    );
  }

  if (!validate(data)) {
    throw new ApiError(
      "创作服务返回的数据不完整，请重试。",
      { status: response.status, code: "invalid_response", retryable: true, traceId: null, currentRevision: null },
    );
  }
  return data;
}

function isAppMeta(value: unknown): value is AppMeta {
  if (!isRecord(value)) return false;
  const strings = ["app_name", "version", "phase", "du", "release_stage", "baseline_commit", "build_commit"];
  if (!strings.every((key) => typeof value[key] === "string")) return false;
  return Array.isArray(value.stages) && value.stages.length === 4 && value.stages.every(
    (stage) => isRecord(stage)
      && typeof stage.key === "string"
      && ["planning", "assets", "editing", "delivery"].includes(stage.key)
      && typeof stage.label === "string"
      && typeof stage.status === "string",
  );
}

function isAuthResponse(value: unknown): value is AuthResponse {
  if (!isRecord(value) || !isRecord(value.user) || typeof value.expires_at !== "string") return false;
  return typeof value.user.user_id === "string" && value.user.user_id.length > 0
    && typeof value.user.username === "string" && value.user.username.length > 0;
}

function isStage(value: unknown): value is StageId {
  return value === "planning" || value === "assets" || value === "editing" || value === "delivery";
}

function isProject(value: unknown): value is Project {
  if (!isRecord(value)) return false;
  return typeof value.project_id === "string" && value.project_id.length > 0
    && typeof value.name === "string"
    && (value.start_mode === "idea" || value.start_mode === "assets")
    && typeof value.status === "string" && value.status.length > 0
    && isStage(value.active_stage)
    && typeof value.project_revision === "number" && Number.isInteger(value.project_revision) && value.project_revision >= 0
    && typeof value.schema_version === "number" && Number.isInteger(value.schema_version) && value.schema_version >= 1
    && typeof value.created_at === "string"
    && typeof value.updated_at === "string";
}

function isProjectList(value: unknown): value is ProjectListResponse {
  return isRecord(value) && Array.isArray(value.projects) && value.projects.every(isProject);
}

export async function getAppMeta(signal?: AbortSignal): Promise<AppMeta> {
  return await request("/api/meta", { signal }, isAppMeta) as AppMeta;
}

export async function getHealth(signal?: AbortSignal): Promise<Health> {
  return await request("/api/health", { signal }, (value) => (
    isRecord(value) && value.status === "ok" && typeof value.app_name === "string"
  )) as Health;
}

export async function getMe(signal?: AbortSignal): Promise<AuthResponse> {
  return await request("/api/auth/me", { signal, notifyUnauthorized: false }, isAuthResponse) as AuthResponse;
}

export async function login(input: LoginRequest): Promise<AuthResponse> {
  return await request(
    "/api/auth/login",
    { method: "POST", body: input, notifyUnauthorized: false },
    isAuthResponse,
  ) as AuthResponse;
}

export async function register(input: RegisterRequest): Promise<AuthResponse> {
  return await request(
    "/api/auth/register",
    { method: "POST", body: input, expectedStatuses: [201], notifyUnauthorized: false },
    isAuthResponse,
  ) as AuthResponse;
}

export async function logout(): Promise<void> {
  await request("/api/auth/logout", { method: "POST", expectedStatuses: [204] }, (value) => value === undefined);
}

export async function listProjects(signal?: AbortSignal): Promise<Project[]> {
  const result = await request("/api/projects", { signal }, isProjectList) as ProjectListResponse;
  return result.projects;
}

export async function createProject(input: ProjectCreateRequest): Promise<Project> {
  return await request(
    "/api/projects",
    { method: "POST", body: input, expectedStatuses: [200, 201] },
    isProject,
  ) as Project;
}

export async function getProject(projectId: string, signal?: AbortSignal): Promise<Project> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}`,
    { signal },
    isProject,
  ) as Project;
}

export async function updateProject(
  projectId: string,
  changes: Partial<Pick<ProjectPatchRequest, "name" | "active_stage">>,
  expectedRevision: number,
): Promise<Project> {
  const body: ProjectPatchRequest = { ...changes, expected_revision: expectedRevision };
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}`,
    { method: "PATCH", body },
    isProject,
  ) as Project;
}

export type DeleteProjectResult =
  | { status: "deleted" }
  | { status: "deleting"; project: Project | null };

export async function deleteProject(projectId: string, expectedRevision: number): Promise<DeleteProjectResult> {
  const result = await request(
    `/api/projects/${encodeURIComponent(projectId)}`,
    {
      method: "DELETE",
      query: { expected_revision: expectedRevision },
      expectedStatuses: [202, 204],
    },
    (value) => value === undefined || isProject(value) || (isRecord(value) && value.status === "deleting"),
  );
  if (result === undefined) return { status: "deleted" };
  if (isProject(result)) return { status: "deleting", project: result };
  return { status: "deleting", project: null };
}

function isAsset(value: unknown): value is Asset {
  if (!isRecord(value)) return false;
  const strings = ["asset_id", "project_id", "display_name", "content_hash", "mime_type", "media_url", "created_at"];
  if (!strings.every((key) => typeof value[key] === "string" && value[key])) return false;
  if (!/^[0-9a-f]{64}$/.test(value.content_hash as string)) return false;
  if (value.media_type !== "video" && value.media_type !== "audio" && value.media_type !== "image") return false;
  if (value.origin !== "upload" && value.origin !== "generated") return false;
  if (typeof value.size_bytes !== "number" || !Number.isInteger(value.size_bytes) || value.size_bytes < 0) return false;
  if (!isRecord(value.probe) || !isRecord(value.source_range)) return false;
  const probe = value.probe;
  const range = value.source_range;
  if (typeof probe.has_audio !== "boolean") return false;
  if (value.media_type === "video") {
    if (typeof probe.video_codec !== "string") return false;
    const probeNumbers = ["video_start_us", "video_end_us", "video_stream_index", "width", "height"];
    if (!probeNumbers.every((key) => typeof probe[key] === "number" && Number.isInteger(probe[key]))) return false;
  } else if (value.media_type === "audio" && (
    !probe.has_audio || typeof probe.audio_codec !== "string"
    || typeof probe.audio_stream_index !== "number" || !Number.isInteger(probe.audio_stream_index)
  )) return false;
  if (typeof range.start_us !== "number" || !Number.isInteger(range.start_us) || range.start_us < 0) return false;
  return typeof range.end_us === "number" && Number.isInteger(range.end_us)
    && range.end_us > range.start_us;
}

export async function listAssets(projectId: string, signal?: AbortSignal): Promise<Asset[]> {
  const result = await request(
    `/api/projects/${encodeURIComponent(projectId)}/assets`,
    { signal },
    (value): value is AssetListResponse => (
      isRecord(value) && Array.isArray(value.assets) && value.assets.every(isAsset)
    ),
  ) as AssetListResponse;
  return result.assets;
}

export type UploadProgress = { loaded: number; total: number };

export async function uploadAsset(
  projectId: string,
  input: {
    file: File;
    expectedRevision: number;
    idempotencyKey: string;
    mediaType?: "video" | "audio";
    onProgress?: (progress: UploadProgress) => void;
    signal?: AbortSignal;
  },
): Promise<{ asset: Asset; created: boolean }> {
  return await new Promise((resolve, reject) => {
    let settled = false;
    const xhr = new XMLHttpRequest();
    const signal = input.signal;
    const cleanup = () => signal?.removeEventListener("abort", abort);
    const fail = (error: unknown) => {
      if (settled) return;
      settled = true;
      cleanup();
      reject(error);
    };
    const abort = () => xhr.abort();
    if (signal?.aborted) {
      fail(new DOMException("Upload aborted", "AbortError"));
      return;
    }
    signal?.addEventListener("abort", abort, { once: true });
    xhr.upload.addEventListener("progress", (event) => {
      input.onProgress?.({ loaded: event.loaded, total: event.total });
    });
    xhr.addEventListener("error", () => fail(new ApiError(
      "无法连接创作服务，上传未完成；可使用同一文件安全重试。",
      { status: null, code: "network_error", retryable: true, traceId: null, currentRevision: null },
    )));
    xhr.addEventListener("abort", () => fail(new DOMException("Upload aborted", "AbortError")));
    xhr.addEventListener("load", () => {
      let data: unknown;
      try {
        data = xhr.responseText ? JSON.parse(xhr.responseText) as unknown : undefined;
      } catch (cause) {
        fail(new ApiError(
          "创作服务返回了无法读取的上传结果，请重试。",
          { status: xhr.status, code: "invalid_response", retryable: true, traceId: null, currentRevision: null },
          { cause },
        ));
        return;
      }
      if (![200, 201].includes(xhr.status)) {
        fail(apiErrorFromResponse(xhr.status, data));
        return;
      }
      if (!isAsset(data)) {
        fail(new ApiError(
          "创作服务返回的素材数据不完整，请重试。",
          { status: xhr.status, code: "invalid_response", retryable: true, traceId: null, currentRevision: null },
        ));
        return;
      }
      if (settled) return;
      settled = true;
      cleanup();
      resolve({ asset: data, created: xhr.status === 201 });
    });
    xhr.open("POST", `/api/projects/${encodeURIComponent(projectId)}/assets`);
    xhr.setRequestHeader("Accept", "application/json");
    const csrf = readCsrfCookie();
    if (csrf) xhr.setRequestHeader("X-CSRF-Token", csrf);
    const form = new FormData();
    form.append("expected_revision", String(input.expectedRevision));
    form.append("idempotency_key", input.idempotencyKey);
    form.append("media_type", input.mediaType ?? "video");
    form.append("file", input.file, input.file.name);
    xhr.send(form);
  });
}

function isJob(value: unknown): value is Job {
  if (!isRecord(value)) return false;
  const strings = ["job_id", "project_id", "type", "status", "input_hash", "created_at", "updated_at"];
  if (!strings.every((key) => typeof value[key] === "string" && value[key])) return false;
  if (!/^[0-9a-f]{64}$/.test(value.input_hash as string)) return false;
  if (!["queued", "running", "waiting_approval", "succeeded", "failed", "cancelled", "interrupted"].includes(value.status as string)) return false;
  if (typeof value.input_revision !== "number" || !Number.isInteger(value.input_revision) || value.input_revision < 1) return false;
  if (typeof value.attempt !== "number" || !Number.isInteger(value.attempt) || value.attempt < 1) return false;
  if (typeof value.progress !== "number" || value.progress < 0 || value.progress > 1) return false;
  if (typeof value.cancel_requested !== "boolean") return false;
  if (value.error_code !== null && typeof value.error_code !== "string") return false;
  if (value.error_message !== null && typeof value.error_message !== "string") return false;
  if (value.finished_at !== null && typeof value.finished_at !== "string") return false;
  return value.retry_of_job_id === null || typeof value.retry_of_job_id === "string";
}

function isArtifact(value: unknown): value is Artifact {
  if (!isRecord(value)) return false;
  const strings = ["artifact_id", "project_id", "job_id", "kind", "content_hash", "mime_type", "download_url", "created_at"];
  if (!strings.every((key) => typeof value[key] === "string" && value[key])) return false;
  if (!/^[0-9a-f]{64}$/.test(value.content_hash as string)) return false;
  if (!["pending", "ready", "failed", "deleted"].includes(value.status as string)) return false;
  if (typeof value.current !== "boolean") return false;
  if (typeof value.size_bytes !== "number" || !Number.isInteger(value.size_bytes) || value.size_bytes < 0) return false;
  return typeof value.revision === "number" && Number.isInteger(value.revision) && value.revision >= 1;
}

function isPlanRef(value: unknown): boolean {
  return isRecord(value) && typeof value.kind === "string"
    && typeof value.revision === "number" && Number.isInteger(value.revision) && value.revision >= 1
    && typeof value.hash === "string" && /^[0-9a-f]{64}$/.test(value.hash);
}

function isAssetBinding(value: unknown): boolean {
  return isRecord(value) && typeof value.source_id === "string"
    && typeof value.asset_id === "string" && typeof value.content_hash === "string"
    && /^[0-9a-f]{64}$/.test(value.content_hash);
}

function isCreationPlan(value: unknown): boolean {
  return isRecord(value) && typeof value.summary === "string" && typeof value.goal === "string"
    && Array.isArray(value.steps) && value.steps.every((step) => (
      isRecord(step) && typeof step.node === "string"
      && Array.isArray(step.source_ids) && step.source_ids.every((id) => typeof id === "string")
      && ["evidence", "action", "purpose", "fallback"].every((key) => typeof step[key] === "string")
    )) && Array.isArray(value.asset_bindings) && value.asset_bindings.every(isAssetBinding);
}

function isEditPlan(value: unknown): boolean {
  return isRecord(value) && Array.isArray(value.clips) && value.clips.every((clip) => (
    isRecord(clip) && typeof clip.source_id === "string" && typeof clip.reason === "string"
    && typeof clip.start_us === "number" && Number.isInteger(clip.start_us)
    && typeof clip.end_us === "number" && Number.isInteger(clip.end_us) && clip.end_us > clip.start_us
  )) && Array.isArray(value.repairs) && Array.isArray(value.preferences)
    && Array.isArray(value.asset_bindings) && value.asset_bindings.every(isAssetBinding);
}

function isWorkspace(value: unknown): value is Workspace {
  if (!isRecord(value) || !isProject(value.project)) return false;
  if (!Array.isArray(value.assets) || !value.assets.every(isAsset)) return false;
  if (!Array.isArray(value.jobs) || !value.jobs.every(isJob)) return false;
  if (!Array.isArray(value.artifacts) || !value.artifacts.every(isArtifact)) return false;
  if (value.effect_registry !== undefined && !isEffectRegistry(value.effect_registry)) return false;
  if (value.preview_artifacts !== undefined && (
    !Array.isArray(value.preview_artifacts)
    || !value.preview_artifacts.every((artifact) => isArtifact(artifact) && artifact.kind === "preview" && !artifact.current)
  )) return false;
  if (!["auto", "collaborative", "fine"].includes(value.workflow_mode as string)) return false;
  if (typeof value.workflow_stage !== "string" || typeof value.goal !== "string") return false;
  if (!(value.prompt === undefined || value.prompt === null || typeof value.prompt === "string")) return false;
  if (!(value.pending_milestone === null || ["creation", "preference", "cut"].includes(value.pending_milestone as string))) return false;
  if (!(value.target_duration_us === null || (typeof value.target_duration_us === "number" && Number.isInteger(value.target_duration_us)))) return false;
  const renderOptions = value.render_options;
  if (!isRecord(renderOptions)) return false;
  if (!["subtitles", "keep_original", "fade"].every((key) => typeof renderOptions[key] === "boolean")) return false;
  if (renderOptions.music_asset_id !== undefined && renderOptions.music_asset_id !== null && typeof renderOptions.music_asset_id !== "string") return false;
  if (!Array.isArray(value.conversation) || !value.conversation.every((message) => (
    isRecord(message) && (message.role === "user" || message.role === "system")
    && typeof message.text === "string" && typeof message.created_at === "string"
  ))) return false;
  if (!(value.creation_plan === null || isCreationPlan(value.creation_plan))) return false;
  if (!(value.edit_plan === null || isEditPlan(value.edit_plan))) return false;
  if (!(value.creation_plan_ref === null || isPlanRef(value.creation_plan_ref))) return false;
  if (!(value.edit_plan_ref === null || isPlanRef(value.edit_plan_ref))) return false;
  if (!(value.timeline === undefined || value.timeline === null || isTimeline(value.timeline))) return false;
  if (!(value.timeline_ref === undefined || value.timeline_ref === null || isPlanRef(value.timeline_ref))) return false;
  return value.last_success_artifact_id === null || typeof value.last_success_artifact_id === "string";
}

export async function getWorkspace(projectId: string, signal?: AbortSignal): Promise<Workspace> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/workspace`,
    { signal },
    isWorkspace,
  ) as Workspace;
}

function isJobCreateResponse(value: unknown): value is JobCreateResponse {
  return isRecord(value) && isJob(value.job) && isProject(value.project) && typeof value.created === "boolean";
}

export async function createAssessmentJob(
  projectId: string,
  input: AssessmentJobCreateRequest,
): Promise<JobCreateResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/assessment-jobs`,
    { method: "POST", body: input, expectedStatuses: [200, 201] },
    isJobCreateResponse,
  ) as JobCreateResponse;
}

export async function approvePlan(
  projectId: string,
  input: ApprovalRequest,
): Promise<ApprovalResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/plan-approvals`,
    { method: "POST", body: input },
    (value): value is ApprovalResponse => (
      isRecord(value) && isProject(value.project) && typeof value.approved === "boolean"
    ),
  ) as ApprovalResponse;
}

export async function cancelJob(projectId: string, jobId: string): Promise<Job> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/jobs/${encodeURIComponent(jobId)}/cancel`,
    { method: "POST" },
    isJob,
  ) as Job;
}

export async function retryJob(
  projectId: string,
  jobId: string,
  input: JobRetryRequest,
): Promise<Job> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/jobs/${encodeURIComponent(jobId)}/retry`,
    { method: "POST", body: input, expectedStatuses: [200, 201] },
    isJob,
  ) as Job;
}

function isStrictTime(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

export function isTimeline(value: unknown): value is Timeline {
  if (!isRecord(value) || value.schema_version !== 1 || value.timebase !== 1_000_000) return false;
  if (typeof value.id !== "string" || typeof value.project_id !== "string") return false;
  if (!Number.isInteger(value.revision) || (value.revision as number) < 1 || !isStrictTime(value.duration_us)) return false;
  if (!isRecord(value.fps) || !Number.isInteger(value.fps.num) || !Number.isInteger(value.fps.den)) return false;
  if (!Array.isArray(value.tracks)) return false;
  return value.tracks.every((track) => {
    if (!isRecord(track) || typeof track.id !== "string" || typeof track.name !== "string") return false;
    if (!["video", "audio", "subtitle"].includes(track.kind as string) || !Array.isArray(track.clips)) return false;
    return track.clips.every((clip) => (
      isRecord(clip) && typeof clip.id === "string" && typeof clip.track_id === "string"
      && clip.track_id === track.id && isStrictTime(clip.source_in) && isStrictTime(clip.source_out)
      && isStrictTime(clip.timeline_start) && isStrictTime(clip.duration_us)
      && (clip.source_out as number) > (clip.source_in as number) && (clip.duration_us as number) > 0
      && (clip.asset_id === null || typeof clip.asset_id === "string")
      && typeof clip.locked === "boolean" && typeof clip.muted === "boolean"
      && typeof clip.volume === "number" && Number.isFinite(clip.volume)
    ));
  });
}

function isTimelineHistoryEntry(value: unknown): boolean {
  if (!isRecord(value)) return false;
  return typeof value.transaction_id === "string"
    && ["manual", "agent", "undo", "redo", "recovery"].includes(value.kind as string)
    && typeof value.actor_id === "string"
    && typeof value.summary === "string"
    && Array.isArray(value.commands) && value.commands.every((item) => typeof item === "string")
    && typeof value.revision_before === "number" && Number.isInteger(value.revision_before)
    && typeof value.revision_after === "number" && Number.isInteger(value.revision_after)
    && typeof value.created_at === "string";
}

export function isTimelineHistory(value: unknown): value is TimelineHistoryResponse {
  if (!isRecord(value) || typeof value.timeline_id !== "string") return false;
  if (typeof value.revision !== "number" || !Number.isInteger(value.revision) || value.revision < 1) return false;
  if (typeof value.can_undo !== "boolean" || typeof value.can_redo !== "boolean") return false;
  for (const key of ["undo_stack", "redo_stack", "transactions"] as const) {
    const stack = value[key];
    if (stack !== undefined && (!Array.isArray(stack) || !stack.every(isTimelineHistoryEntry))) return false;
  }
  return true;
}

function isTimelineEnvelope(value: unknown): value is TimelineEnvelope {
  return isRecord(value) && isTimeline(value.timeline)
    && Number.isInteger(value.project_revision) && (value.project_revision as number) >= 1
    && typeof value.migrated === "boolean"
    && (value.history === undefined || value.history === null || isTimelineHistory(value.history));
}

function isTimelineCommandResponse(value: unknown): value is TimelineCommandResponse {
  return isRecord(value) && typeof value.transaction_id === "string"
    && isTimeline(value.timeline) && value.new_revision === value.timeline.revision
    && Number.isInteger(value.project_revision) && Array.isArray(value.changes) && Array.isArray(value.notices)
    && (value.history === undefined || value.history === null || isTimelineHistory(value.history));
}

export async function getTimeline(projectId: string, signal?: AbortSignal): Promise<TimelineEnvelope> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/timeline`, { signal }, isTimelineEnvelope,
  ) as TimelineEnvelope;
}

export async function editTimeline(
  projectId: string, input: TimelineCommandRequest,
): Promise<TimelineCommandResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/commands`,
    { method: "POST", body: input }, isTimelineCommandResponse,
  ) as TimelineCommandResponse;
}

export async function createTimelineExport(
  projectId: string, input: TimelineExportRequest,
): Promise<JobCreateResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/export-jobs`,
    { method: "POST", body: input, expectedStatuses: [200, 202] }, isJobCreateResponse,
  ) as JobCreateResponse;
}

export async function previewTimelineCommands(projectId: string, input: TimelineCommandRequest): Promise<CommandPreview> {
  return await request(`/api/projects/${encodeURIComponent(projectId)}/command-previews`,
    { method: "POST", body: input }, (value): value is CommandPreview => (
      isRecord(value) && isTimeline(value.timeline) && Number.isInteger(value.base_revision) && Array.isArray(value.changes)
    )) as CommandPreview;
}

export async function createTimelinePreview(projectId: string, input: TimelineExportRequest): Promise<JobCreateResponse> {
  return await request(`/api/projects/${encodeURIComponent(projectId)}/preview-jobs`,
    { method: "POST", body: input, expectedStatuses: [200, 202] }, isJobCreateResponse) as JobCreateResponse;
}

export async function getJob(projectId: string, jobId: string): Promise<Job> {
  return await request(`/api/projects/${encodeURIComponent(projectId)}/jobs/${encodeURIComponent(jobId)}`,
    {}, isJob) as Job;
}

export type EffectRegistry = {
  version: string;
  effects: { id: string; version: number; parameters: { properties: Record<string, {
    default: number | boolean; minimum?: number; maximum?: number;
  }> }; dynamic_properties: string[]; units: Record<string, string>; preview: string; renderer: string }[];
  normalization?: Record<string, unknown>;
};
function isEffectRegistry(value: unknown): value is EffectRegistry {
  return (
    isRecord(value) && typeof value.version === "string" && Array.isArray(value.effects)
    && value.effects.every((e) => isRecord(e) && typeof e.id === "string" && isRecord(e.parameters)
      && isRecord(e.parameters.properties) && Array.isArray(e.dynamic_properties))
    && (value.normalization === undefined || isRecord(value.normalization))
  );
}

function isNormalizationScopePreviewResponse(value: unknown): value is NormalizationScopePreviewResponse {
  return isRecord(value) && typeof value.timeline_id === "string"
    && typeof value.base_revision === "number" && Number.isInteger(value.base_revision)
    && isPlanRef(value.timeline_ref) && (value.purpose === "preview" || value.purpose === "export")
    && typeof value.allow_dynamic === "boolean" && typeof value.overrides_protected_audio === "boolean"
    && Array.isArray(value.affected_protected_clips) && typeof value.scope_digest === "string"
    && typeof value.candidate_fingerprint === "string" && Array.isArray(value.warnings);
}

function isNormalizationAuthorizationResponse(value: unknown): value is NormalizationAuthorizationResponse {
  return isRecord(value) && typeof value.authorization_id === "string" && value.status === "active"
    && typeof value.timeline_id === "string" && typeof value.base_revision === "number"
    && isPlanRef(value.timeline_ref) && (value.purpose === "preview" || value.purpose === "export")
    && typeof value.allow_dynamic === "boolean" && typeof value.overrides_protected_audio === "boolean"
    && Array.isArray(value.affected_protected_clips) && typeof value.scope_digest === "string"
    && typeof value.candidate_fingerprint === "string" && typeof value.created_at === "string"
    && typeof value.created === "boolean";
}

export async function previewNormalizationScope(
  projectId: string, input: NormalizationScopePreviewRequest,
): Promise<NormalizationScopePreviewResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/normalization-scope-previews`,
    { method: "POST", body: input }, isNormalizationScopePreviewResponse,
  ) as NormalizationScopePreviewResponse;
}

export async function createNormalizationAuthorization(
  projectId: string, input: NormalizationAuthorizationCreateRequest,
): Promise<NormalizationAuthorizationResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/normalization-authorizations`,
    { method: "POST", body: input, expectedStatuses: [200, 201] }, isNormalizationAuthorizationResponse,
  ) as NormalizationAuthorizationResponse;
}
export function workspaceEffectRegistry(workspace: Workspace): EffectRegistry | null {
  return isEffectRegistry(workspace.effect_registry) ? workspace.effect_registry : null;
}
export async function getEffectRegistry(): Promise<EffectRegistry> {
  return await request("/api/effects", {}, isEffectRegistry) as EffectRegistry;
}

export async function recoverTimelineSubtitles(
  projectId: string, input: TimelineExportRequest,
): Promise<JobCreateResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/subtitle-recovery-jobs`,
    { method: "POST", body: input, expectedStatuses: [200, 202] }, isJobCreateResponse,
  ) as JobCreateResponse;
}

export async function getTimelineHistory(projectId: string, signal?: AbortSignal): Promise<TimelineHistoryResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/timeline/history`, { signal }, isTimelineHistory,
  ) as TimelineHistoryResponse;
}

export async function createAgentTask(
  projectId: string, input: AgentTaskCreateRequest,
): Promise<JobCreateResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/agent-tasks`,
    { method: "POST", body: input, expectedStatuses: [200, 202] }, isJobCreateResponse,
  ) as JobCreateResponse;
}

function isAuthorizationRecord(value: unknown): boolean {
  if (!isRecord(value)) return false;
  return typeof value.authorization_id === "string" && typeof value.project_id === "string"
    && typeof value.timeline_id === "string" && typeof value.job_id === "string"
    && typeof value.base_revision === "number" && Number.isInteger(value.base_revision)
    && typeof value.clip_id === "string" && typeof value.property === "string"
    && typeof value.old_digest === "string" && typeof value.new_digest === "string"
    && typeof value.candidate_fingerprint === "string"
    && ["active", "consumed", "invalidated"].includes(value.status as string)
    && typeof value.created_at === "string";
}

function isAuthorizationResponse(value: unknown): value is AuthorizationResponse {
  return isRecord(value) && isProject(value.project) && isTimeline(value.timeline)
    && isPlanRef(value.timeline_ref) && typeof value.transaction_id === "string"
    && typeof value.new_revision === "number" && Number.isInteger(value.new_revision)
    && Array.isArray(value.authorizations) && value.authorizations.every(isAuthorizationRecord)
    && isJob(value.job) && typeof value.created === "boolean";
}

function isAuthorizationListResponse(value: unknown): value is AuthorizationListResponse {
  return isRecord(value) && Array.isArray(value.authorizations)
    && value.authorizations.every(isAuthorizationRecord);
}

export async function createAuthorization(
  projectId: string, input: AuthorizationCreateRequest,
): Promise<AuthorizationResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/authorizations`,
    { method: "POST", body: input, expectedStatuses: [200, 201] }, isAuthorizationResponse,
  ) as AuthorizationResponse;
}

export async function listAuthorizations(
  projectId: string, signal?: AbortSignal,
): Promise<AuthorizationListResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/authorizations`, { signal }, isAuthorizationListResponse,
  ) as AuthorizationListResponse;
}

function isGenerationRequest(value: unknown): value is GenerationSnapshot["requests"][number] {
  if (!isRecord(value)) return false;
  const strings = [
    "request_id", "project_id", "status", "purpose", "mode", "prompt", "negative_prompt",
    "size", "provider", "model", "request_fingerprint", "timeline_id", "target_track_id",
    "created_at", "updated_at", "cost_status",
  ];
  return strings.every((key) => typeof value[key] === "string")
    && typeof value.duration_us === "number" && Number.isInteger(value.duration_us)
    && typeof value.timeline_revision === "number" && Number.isInteger(value.timeline_revision)
    && Array.isArray(value.reference_asset_ids) && Array.isArray(value.reference_content_hashes)
    && Array.isArray(value.adopted_clip_ids) && isRecord(value.usage);
}

function isGenerationSnapshot(value: unknown): value is GenerationSnapshot {
  return isRecord(value) && isRecord(value.policy) && typeof value.policy.enabled === "boolean"
    && Array.isArray(value.policy.allowed_purposes)
    && Array.isArray(value.requests) && value.requests.every(isGenerationRequest)
    && isRecord(value.usage);
}

function isGenerationPolicyResponse(value: unknown): value is GenerationPolicyResponse {
  return isRecord(value) && isRecord(value.policy) && typeof value.policy.enabled === "boolean"
    && Array.isArray(value.policy.allowed_purposes) && isProject(value.project)
    && typeof value.created === "boolean";
}

function isGenerationAuthorizeResponse(value: unknown): value is GenerationAuthorizeResponse {
  return isRecord(value) && isGenerationRequest(value.request) && isJob(value.job)
    && isProject(value.project) && typeof value.created === "boolean";
}

function isGenerationActionResponse(value: unknown): value is GenerationActionResponse {
  return isRecord(value) && isGenerationRequest(value.request);
}

export async function getGenerationProviders(): Promise<GenerationProviderResponse> {
  return await request("/api/generation/providers", {}, (value): value is GenerationProviderResponse => (
    isRecord(value) && Array.isArray(value.providers) && value.providers.every((provider) => (
      isRecord(provider) && typeof provider.provider === "string" && typeof provider.model === "string"
      && typeof provider.configured === "boolean" && Array.isArray(provider.modes)
    ))
  )) as GenerationProviderResponse;
}

export async function getGeneration(projectId: string, signal?: AbortSignal): Promise<GenerationSnapshot> {
  return await request(`/api/projects/${encodeURIComponent(projectId)}/generation`, { signal }, isGenerationSnapshot) as GenerationSnapshot;
}

export async function updateGenerationPolicy(
  projectId: string, input: GenerationPolicyUpdate,
): Promise<GenerationPolicyResponse> {
  return await request(`/api/projects/${encodeURIComponent(projectId)}/generation/policy`,
    { method: "POST", body: input }, isGenerationPolicyResponse) as GenerationPolicyResponse;
}

export async function createGenerationSuggestions(
  projectId: string, input: GenerationSuggestionJobCreate,
): Promise<JobCreateResponse> {
  return await request(`/api/projects/${encodeURIComponent(projectId)}/generation/suggestion-jobs`,
    { method: "POST", body: input, expectedStatuses: [200, 202] }, isJobCreateResponse) as JobCreateResponse;
}

export async function createGenerationRequest(
  projectId: string, input: GenerationRequestCreate,
): Promise<GenerationRequestCreateResponse> {
  return await request(`/api/projects/${encodeURIComponent(projectId)}/generation/requests`,
    { method: "POST", body: input, expectedStatuses: [200, 201] }, (value): value is GenerationRequestCreateResponse => (
      isRecord(value) && isGenerationRequest(value.request) && typeof value.created === "boolean"
    )) as GenerationRequestCreateResponse;
}

export async function authorizeGeneration(
  projectId: string, requestId: string, input: GenerationAuthorizeRequest,
): Promise<GenerationAuthorizeResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/generation/requests/${encodeURIComponent(requestId)}/authorize`,
    { method: "POST", body: input, expectedStatuses: [200, 202] }, isGenerationAuthorizeResponse,
  ) as GenerationAuthorizeResponse;
}

async function generationAction(
  projectId: string, requestId: string, action: "cancel" | "discard", input: GenerationActionRequest,
): Promise<GenerationActionResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/generation/requests/${encodeURIComponent(requestId)}/${action}`,
    { method: "POST", body: input }, isGenerationActionResponse,
  ) as GenerationActionResponse;
}

export async function cancelGeneration(
  projectId: string, requestId: string, input: GenerationActionRequest,
): Promise<GenerationActionResponse> {
  return generationAction(projectId, requestId, "cancel", input);
}

export async function discardGeneration(
  projectId: string, requestId: string, input: GenerationActionRequest,
): Promise<GenerationActionResponse> {
  return generationAction(projectId, requestId, "discard", input);
}

export async function reconcileGeneration(
  projectId: string, requestId: string, input: GenerationActionRequest,
): Promise<JobCreateResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/generation/requests/${encodeURIComponent(requestId)}/reconcile`,
    { method: "POST", body: input, expectedStatuses: [200, 202] }, isJobCreateResponse,
  ) as JobCreateResponse;
}

export async function adoptGeneration(
  projectId: string, requestId: string, input: GenerationAdoptRequest,
): Promise<GenerationAdoptResponse> {
  return await request(
    `/api/projects/${encodeURIComponent(projectId)}/generation/requests/${encodeURIComponent(requestId)}/adopt`,
    { method: "POST", body: input }, (value): value is GenerationAdoptResponse => (
      isRecord(value) && isGenerationRequest(value.request) && isTimelineCommandResponse(value.timeline)
    ),
  ) as GenerationAdoptResponse;
}
