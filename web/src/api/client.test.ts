import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  SESSION_EXPIRED_EVENT,
  deleteProject,
  getMe,
  getProject,
  listProjects,
  readCsrfCookie,
  updateProject,
  type Project,
} from "./client";

const project: Project = {
  project_id: "p1",
  name: "测试项目",
  start_mode: "idea",
  status: "active",
  active_stage: "planning",
  project_revision: 2,
  schema_version: 1,
  created_at: "2026-12-13T10:00:00Z",
  updated_at: "2026-12-13T10:00:00Z",
};

function jsonResponse(body: unknown, status = 200): Response {
  if (status === 204) return new Response(null, { status });
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "aiclip_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
});

describe("DU-03 API client security and runtime contracts", () => {
  it("uses same-origin cookies and sends the exact CSRF cookie value on mutations", async () => {
    document.cookie = "aiclip_csrf=raw%2Ftoken+123; path=/";
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ...project, name: "新名字" }));
    vi.stubGlobal("fetch", fetchMock);
    await updateProject("p1", { name: "新名字" }, 2);
    const [input, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(input).toBe("/api/projects/p1");
    expect(init.credentials).toBe("same-origin");
    expect(init.method).toBe("PATCH");
    expect(init.headers).toMatchObject({ "X-CSRF-Token": "raw%2Ftoken+123" });
    expect(JSON.parse(String(init.body))).toEqual({ name: "新名字", expected_revision: 2 });
    expect(readCsrfCookie()).toBe("raw%2Ftoken+123");
  });

  it.each([401, 403, 404, 422, 429])("preserves the unified error envelope for HTTP %i", async (status) => {
    const event = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, event);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({
      code: `error_${status}`,
      message: `服务器消息 ${status}`,
      retryable: status === 429,
      trace_id: `trace-${status}`,
    }, status)));
    const promise = getProject("p1");
    await expect(promise).rejects.toMatchObject({
      name: "ApiError",
      status,
      code: `error_${status}`,
      message: `服务器消息 ${status}`,
      retryable: status === 429,
      traceId: `trace-${status}`,
    });
    if (status === 401) expect(event).toHaveBeenCalledOnce();
    else expect(event).not.toHaveBeenCalled();
    window.removeEventListener(SESSION_EXPIRED_EVENT, event);
  });

  it("exposes conflict revision and does not emit a session event for a normal me probe", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({
      code: "revision_conflict",
      message: "版本冲突",
      retryable: false,
      trace_id: "trace-conflict",
      current_revision: 8,
    }, 409)));
    const conflict = await updateProject("p1", { active_stage: "assets" }, 2).catch((error: unknown) => error);
    expect(conflict).toBeInstanceOf(ApiError);
    expect((conflict as ApiError).currentRevision).toBe(8);

    const event = vi.fn();
    window.addEventListener(SESSION_EXPIRED_EVENT, event);
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({
      code: "unauthorized", message: "未登录", retryable: false, trace_id: "trace-auth",
    }, 401)));
    await expect(getMe()).rejects.toMatchObject({ status: 401 });
    expect(event).not.toHaveBeenCalled();
    window.removeEventListener(SESSION_EXPIRED_EVENT, event);
  });

  it("rejects malformed project responses instead of treating them as real projects", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ projects: [{ project_id: "p1" }] })));
    await expect(listProjects()).rejects.toMatchObject({ code: "invalid_response", retryable: true });
  });

  it("supports 204 deletion and 202 deleting responses", async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(jsonResponse(null, 204))
      .mockResolvedValueOnce(jsonResponse({ status: "deleting" }, 202));
    vi.stubGlobal("fetch", fetchMock);
    await expect(deleteProject("p1", 2)).resolves.toEqual({ status: "deleted" });
    await expect(deleteProject("p2", 4)).resolves.toEqual({ status: "deleting", project: null });
    expect(String(fetchMock.mock.calls[0][0])).toBe("/api/projects/p1?expected_revision=2");
    expect(String(fetchMock.mock.calls[1][0])).toBe("/api/projects/p2?expected_revision=4");
  });
});
