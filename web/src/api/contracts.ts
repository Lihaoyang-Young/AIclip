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
type GeneratedWorkspace = paths["/api/projects/{project_id}/workspace"]["get"]["responses"][200]["content"]["application/json"];
type GeneratedTimeline = paths["/api/projects/{project_id}/timeline"]["get"]["responses"][200]["content"]["application/json"]["timeline"];
type GeneratedTrack = GeneratedTimeline["tracks"][number];
type GeneratedClip = NonNullable<GeneratedTrack["clips"]>[number];
export type TimelineClip = Omit<GeneratedClip, "asset_id" | "playback_rate" | "linked_group_id" | "text"> & {
  asset_id: string | null;
  playback_rate: NonNullable<GeneratedClip["playback_rate"]>;
  linked_group_id: string | null;
  text: string | null;
};
export type TimelineTrack = Omit<GeneratedTrack, "clips"> & { clips: TimelineClip[] };
export type Timeline = Omit<GeneratedTimeline, "tracks" | "fps"> & {
  tracks: TimelineTrack[];
  fps: NonNullable<GeneratedTimeline["fps"]>;
};
export type Workspace = Omit<GeneratedWorkspace, "timeline"> & { timeline?: Timeline | null };
type GeneratedEnvelope = paths["/api/projects/{project_id}/timeline"]["get"]["responses"][200]["content"]["application/json"];
export type TimelineEnvelope = Omit<GeneratedEnvelope, "timeline"> & { timeline: Timeline };
export type TimelineCommandRequest = paths["/api/projects/{project_id}/commands"]["post"]["requestBody"]["content"]["application/json"];
export type TimelineCommand = TimelineCommandRequest["commands"][number];
export type Effect = NonNullable<GeneratedClip["effects"]>[number];
export type CurvePoint = NonNullable<Effect["keyframes"]>[number];
export type CommandPreview = Omit<paths["/api/projects/{project_id}/command-previews"]["post"]["responses"][200]["content"]["application/json"], "timeline"> & { timeline: Timeline };
type GeneratedCommandResponse = paths["/api/projects/{project_id}/commands"]["post"]["responses"][200]["content"]["application/json"];
export type TimelineCommandResponse = Omit<GeneratedCommandResponse, "timeline"> & { timeline: Timeline };
export type TimelineExportRequest = paths["/api/projects/{project_id}/export-jobs"]["post"]["requestBody"]["content"]["application/json"];
export type TimelineHistoryResponse = paths["/api/projects/{project_id}/timeline/history"]["get"]["responses"][200]["content"]["application/json"];
export type TimelineHistoryEntry = NonNullable<TimelineHistoryResponse["undo_stack"]>[number];
export type AgentTaskCreateRequest = paths["/api/projects/{project_id}/agent-tasks"]["post"]["requestBody"]["content"]["application/json"];
export type AgentContext = AgentTaskCreateRequest["context"];
export type AuthorizationCreateRequest = paths["/api/projects/{project_id}/authorizations"]["post"]["requestBody"]["content"]["application/json"];
export type AuthorizationResponse = paths["/api/projects/{project_id}/authorizations"]["post"]["responses"][201]["content"]["application/json"];
export type AuthorizationListResponse = paths["/api/projects/{project_id}/authorizations"]["get"]["responses"][200]["content"]["application/json"];
export type AuthorizationRecord = AuthorizationResponse["authorizations"][number];
