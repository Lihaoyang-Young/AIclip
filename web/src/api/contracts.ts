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
