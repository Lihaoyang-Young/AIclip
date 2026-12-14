import type { paths } from "./generated";

/** DU-03 API types are generated from the live FastAPI OpenAPI contract. */
export type StageId = "planning" | "assets" | "editing" | "delivery";
export type StartMode = "idea" | "assets";

export type AuthResponse = paths["/api/auth/login"]["post"]["responses"][200]["content"]["application/json"];
export type LoginRequest = paths["/api/auth/login"]["post"]["requestBody"]["content"]["application/json"];
export type RegisterRequest = paths["/api/auth/register"]["post"]["requestBody"]["content"]["application/json"];
export type Project = paths["/api/projects"]["post"]["responses"][201]["content"]["application/json"];
export type ProjectListResponse = paths["/api/projects"]["get"]["responses"][200]["content"]["application/json"];
export type ProjectCreateRequest = paths["/api/projects"]["post"]["requestBody"]["content"]["application/json"];
export type ProjectPatchRequest = paths["/api/projects/{project_id}"]["patch"]["requestBody"]["content"]["application/json"];
export type Asset = paths["/api/projects/{project_id}/assets"]["post"]["responses"][201]["content"]["application/json"];
export type AssetListResponse = paths["/api/projects/{project_id}/assets"]["get"]["responses"][200]["content"]["application/json"];
export type WorkflowMode = "auto" | "collaborative" | "fine";
export type RenderOptions = paths["/api/projects/{project_id}/assessment-jobs"]["post"]["requestBody"]["content"]["application/json"]["render_options"];
export type AssessmentJobCreateRequest = paths["/api/projects/{project_id}/assessment-jobs"]["post"]["requestBody"]["content"]["application/json"];
export type JobCreateResponse = paths["/api/projects/{project_id}/assessment-jobs"]["post"]["responses"][201]["content"]["application/json"];
export type Job = paths["/api/projects/{project_id}/jobs/{job_id}"]["get"]["responses"][200]["content"]["application/json"];
export type ApprovalRequest = paths["/api/projects/{project_id}/plan-approvals"]["post"]["requestBody"]["content"]["application/json"];
export type ApprovalResponse = paths["/api/projects/{project_id}/plan-approvals"]["post"]["responses"][200]["content"]["application/json"];
export type JobRetryRequest = paths["/api/projects/{project_id}/jobs/{job_id}/retry"]["post"]["requestBody"]["content"]["application/json"];
export type Artifact = paths["/api/projects/{project_id}/artifacts"]["get"]["responses"][200]["content"]["application/json"]["artifacts"][number];
export type Workspace = paths["/api/projects/{project_id}/workspace"]["get"]["responses"][200]["content"]["application/json"];
