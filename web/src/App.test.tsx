import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { AppMeta, Asset, Project, Workspace } from "./api/client";

const APP_META: AppMeta = {
  app_name: "AIclip",
  version: "3.0.0-du05",
  phase: "phase3",
  du: "DU-05",
  release_stage: "skeleton",
  baseline_commit: "7bdbd350568eac7f90bbe74253e5bc8818bc9aea",
  build_commit: "test-build",
  stages: [
    { key: "planning", label: "拍摄规划", status: "planned" },
    { key: "assets", label: "素材准备", status: "planned" },
    { key: "editing", label: "智能剪辑", status: "planned" },
    { key: "delivery", label: "成片交付", status: "planned" },
  ],
};

const PASSWORD = "strongPassword2026";
const NOW = "2026-12-13T10:00:00Z";
type RequestHandler = (url: URL, init: RequestInit | undefined) => Response | Promise<Response> | undefined;

function projectFixture(id: string, name: string, activeStage: Project["active_stage"] = "planning", startMode: Project["start_mode"] = "idea"): Project {
  return {
    project_id: id,
    name,
    start_mode: startMode,
    status: "active",
    active_stage: activeStage,
    project_revision: 1,
    schema_version: 1,
    created_at: NOW,
    updated_at: NOW,
  };
}

function assetFixture(projectId = "p1"): Asset {
  return {
    asset_id: "a1",
    project_id: projectId,
    media_type: "video",
    origin: "upload",
    display_name: "01-context.mp4",
    content_hash: "5dbdd8150105196c22ea3e646de1c40673ce56044bd8554fdf30db34e38fa687",
    size_bytes: 11276953,
    mime_type: "video/mp4",
    probe: {
      video_start_us: 0,
      video_end_us: 24_000_000,
      container_duration_us: 24_024_000,
      has_audio: true,
      video_stream_index: 0,
      audio_stream_index: 1,
      video_codec: "h264",
      audio_codec: "aac",
      width: 1280,
      height: 720,
      pix_fmt: "yuv420p",
      frame_rate: "30000/1001",
      audio_sample_rate: 48000,
      audio_channels: 2,
    },
    source_range: { start_us: 0, end_us: 24_000_000 },
    media_url: `/api/projects/${projectId}/assets/a1/media`,
    created_at: NOW,
  };
}

function workspaceFixture(project: Project): Workspace {
  return {
    project,
    assets: [],
    jobs: [],
    artifacts: [],
    workflow_mode: "collaborative",
    workflow_stage: "assess",
    pending_milestone: null,
    goal: "",
    target_duration_us: null,
    render_options: { subtitles: false, keep_original: true, fade: false },
    conversation: [],
    creation_plan: null,
    edit_plan: null,
    creation_plan_ref: null,
    edit_plan_ref: null,
    last_success_artifact_id: null,
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  if (status === 204) return new Response(null, { status });
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function errorResponse(status: number, code: string, message: string, currentRevision?: number): Response {
  return jsonResponse({
    code,
    message,
    retryable: status === 429 || status >= 500,
    trace_id: `trace-${status}`,
    ...(currentRevision === undefined ? {} : { current_revision: currentRevision }),
  }, status);
}

function installApi({ authenticated = true, initialProjects = [], onRequest }: {
  authenticated?: boolean;
  initialProjects?: Project[];
  onRequest?: RequestHandler;
} = {}) {
  let hasSession = authenticated;
  let projects = initialProjects.map((item) => ({ ...item }));
  let createCount = 0;
  const user = { user_id: "user-1", username: "creator" };
  const auth = { user, expires_at: "2026-12-20T10:00:00Z" };

  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const raw = typeof input === "string" ? input : input instanceof URL ? input.toString() : input.url;
    const url = new URL(raw, "http://test.local");
    const method = init?.method ?? "GET";
    if (onRequest) {
      const custom = await onRequest(url, init);
      if (custom) return custom;
    }
    if (url.pathname.endsWith("/shot-matches") && method === "GET") return jsonResponse({version:0,plan_version:0,input_hash:"",stale:true,skill_id:"campus",skill_version:"",skill_snapshot:{},model_snapshot:{},provider_calls:0,cache_hits:0,video_provider_calls:0,video_cache_hits:0,pair_provider_calls:0,pair_cache_hits:0,analysis_traces:[],rows:[],advice:[]});
    if (url.pathname === "/api/meta") return jsonResponse(APP_META);
    if (url.pathname === "/api/generation/providers") return jsonResponse({ providers: [{
      provider: "dashscope", model: "wan2.6-t2v", configured: false, modes: ["text_to_video"],
      min_duration_us: 2_000_000, max_duration_us: 15_000_000, sizes: ["1280*720"],
      async_submit: true, query: true, cancel: false, reference_transport: "not_required", notes: [],
    }] });
    const generationMatch = /^\/api\/projects\/([^/]+)\/generation$/.exec(url.pathname);
    if (generationMatch && method === "GET") return jsonResponse({
      policy: { enabled: false, allowed_purposes: [] }, requests: [],
      usage: { uploaded_duration_us: 0, generated_duration_us: 0, adopted_generated_duration_us: 0,
        timeline_duration_us: 0, generated_assets: 0, adopted_generated_clips: 0,
        actual_cost: null, cost_status: "unknown" },
    });
    if (url.pathname === "/api/auth/me") return hasSession ? jsonResponse(auth) : errorResponse(401, "unauthorized", "请先登录。");
    if (url.pathname === "/api/auth/login" && method === "POST") {
      hasSession = true;
      return jsonResponse(auth);
    }
    if (url.pathname === "/api/auth/register" && method === "POST") {
      hasSession = true;
      return jsonResponse(auth, 201);
    }
    if (url.pathname === "/api/auth/logout" && method === "POST") {
      hasSession = false;
      return jsonResponse(null, 204);
    }
    if (!hasSession) return errorResponse(401, "unauthorized", "会话已过期，请重新登录。");
    if (url.pathname === "/api/projects" && method === "GET") return jsonResponse({ projects });
    if (url.pathname === "/api/projects" && method === "POST") {
      const body = JSON.parse(String(init?.body)) as { name: string; start_mode: "idea" | "assets" };
      createCount += 1;
      const created = projectFixture(
        `created-${createCount}`,
        body.name,
        body.start_mode === "idea" ? "planning" : "assets",
        body.start_mode,
      );
      projects = [...projects, created];
      return jsonResponse(created, 201);
    }
    const planningMatch = /^\/api\/projects\/([^/]+)\/plans$/.exec(url.pathname);
    if (planningMatch && method === 'GET') {
      const current = projects.find((item) => item.project_id === decodeURIComponent(planningMatch[1]));
      return current ? jsonResponse({ plan: null, current_revision: 0, progress: { total: 0, filmed: 0, required: 0, required_filmed: 0 }, questions: [], warnings: [] }) : errorResponse(404, 'project_not_found', '项目不存在或无权访问。');
    }
    const workspaceMatch = /^\/api\/projects\/([^/]+)\/workspace$/.exec(url.pathname);
    if (workspaceMatch && method === "GET") {
      const current = projects.find((item) => item.project_id === decodeURIComponent(workspaceMatch[1]));
      return current ? jsonResponse(workspaceFixture(current)) : errorResponse(404, "project_not_found", "项目不存在或无权访问。");
    }
    const assetMatch = /^\/api\/projects\/([^/]+)\/assets$/.exec(url.pathname);
    if (assetMatch && method === "GET") {
      const current = projects.find((item) => item.project_id === decodeURIComponent(assetMatch[1]));
      return current ? jsonResponse({ assets: [] }) : errorResponse(404, "project_not_found", "项目不存在或无权访问。");
    }
    const match = /^\/api\/projects\/([^/]+)$/.exec(url.pathname);
    if (match) {
      const id = decodeURIComponent(match[1]);
      const current = projects.find((item) => item.project_id === id);
      if (!current) return errorResponse(404, "project_not_found", "项目不存在或无权访问。");
      if (method === "GET") return jsonResponse(current);
      if (method === "PATCH") {
        const body = JSON.parse(String(init?.body)) as { name?: string; active_stage?: Project["active_stage"]; expected_revision: number };
        if (body.expected_revision !== current.project_revision) return errorResponse(409, "revision_conflict", "项目版本已变化。", current.project_revision);
        const updated: Project = {
          ...current,
          ...(body.name === undefined ? {} : { name: body.name }),
          ...(body.active_stage === undefined ? {} : { active_stage: body.active_stage }),
          project_revision: current.project_revision + 1,
          updated_at: "2026-12-13T10:01:00Z",
        };
        projects = projects.map((item) => item.project_id === id ? updated : item);
        return jsonResponse(updated);
      }
      if (method === "DELETE") {
        const expected = Number(url.searchParams.get("expected_revision"));
        if (expected !== current.project_revision) return errorResponse(409, "revision_conflict", "项目版本已变化。", current.project_revision);
        projects = projects.filter((item) => item.project_id !== id);
        return jsonResponse(null, 204);
      }
    }
    return errorResponse(404, "not_found", `未实现的测试路径：${method} ${url.pathname}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { fetchMock, getProjects: () => projects };
}

function renderApp(path = "/") {
  return render(<MemoryRouter initialEntries={[path]}><App /></MemoryRouter>);
}

function requests(fetchMock: ReturnType<typeof vi.fn>, method: string, path: string) {
  return fetchMock.mock.calls.filter(([input, init]) => String(input).startsWith(path) && (init?.method ?? "GET") === method);
}

beforeEach(() => {
  localStorage.clear();
  document.cookie = "aiclip_csrf=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
});
afterEach(() => vi.unstubAllGlobals());

describe("DU-02 authentication and protected application", () => {
  it("registers with validated credentials, logs out, and never stores passwords or tokens", async () => {
    const { fetchMock } = installApi({ authenticated: false });
    const user = userEvent.setup();
    renderApp("/register");
    await user.type(await screen.findByLabelText("用户名"), "new-user");
    await user.type(screen.getByLabelText("密码"), "short");
    await user.click(screen.getByRole("button", { name: "注册并登录" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("12～128");
    expect(requests(fetchMock, "POST", "/api/auth/register")).toHaveLength(0);

    await user.clear(screen.getByLabelText("密码"));
    await user.type(screen.getByLabelText("密码"), PASSWORD);
    await user.click(screen.getByRole("button", { name: "注册并登录" }));
    expect(await screen.findByRole("heading", { name: /把零散的素材/ })).toBeInTheDocument();
    const registerBody = JSON.parse(String(requests(fetchMock, "POST", "/api/auth/register")[0][1]?.body)) as { username: string; password: string };
    expect(registerBody).toEqual({ username: "new-user", password: PASSWORD });
    expect(localStorage).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "退出登录" }));
    expect(await screen.findByRole("heading", { name: "登录 AIclip" })).toBeInTheDocument();
    expect(screen.getByRole("status", { name: "" })).toHaveTextContent("已安全退出登录");
    expect(requests(fetchMock, "POST", "/api/auth/logout")).toHaveLength(1);
    expect(localStorage).toHaveLength(0);
  });

  it("logs in and returns to the requested project deep link", async () => {
    const { fetchMock, getProjects } = installApi({ authenticated: false, initialProjects: [projectFixture("p1", "真实项目")] });
    const user = userEvent.setup();
    renderApp("/projects/p1/workspace/editing");
    await user.type(await screen.findByLabelText("用户名"), "creator");
    await user.type(screen.getByLabelText("密码"), PASSWORD);
    await user.click(screen.getByRole("button", { name: "登录" }));
    expect(await screen.findByRole("heading", { level: 1, name: "智能剪辑" })).toBeInTheDocument();
    expect(await screen.findByText("真实项目")).toBeInTheDocument();
    await waitFor(() => expect(getProjects()[0].active_stage).toBe("editing"));
    expect(requests(fetchMock, "PATCH", "/api/projects/p1")[0][1]?.body).toContain('"expected_revision":1');
  });

  it("turns a project-list 401 into a clear re-login entry", async () => {
    installApi({ onRequest: (url) => url.pathname === "/api/projects" ? errorResponse(401, "session_expired", "会话已过期，请重新登录。") : undefined });
    renderApp();
    expect(await screen.findByRole("heading", { name: "登录 AIclip" })).toBeInTheDocument();
    expect(screen.getByText(/会话已过期.*请重新登录后继续/)).toBeInTheDocument();
    expect(screen.getByLabelText("密码")).toBeInTheDocument();
  });
});

describe("DU-02 real project home", () => {
  it("creates both idea and asset projects through POST and opens their initial stages", async () => {
    const { fetchMock, getProjects } = installApi();
    const user = userEvent.setup();
    renderApp();
    expect(await screen.findByText("还没有项目")).toBeInTheDocument();
    await user.type(screen.getByLabelText("创意项目名称"), "我的创意");
    await user.click(screen.getByRole("button", { name: /开始规划/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "拍摄规划" })).toBeInTheDocument();
    expect(screen.getByText("我的创意")).toBeInTheDocument();
    const ideaBody = JSON.parse(String(requests(fetchMock, "POST", "/api/projects")[0][1]?.body)) as { name: string; start_mode: string; idempotency_key: string };
    expect(ideaBody.name).toBe("我的创意");
    expect(ideaBody.start_mode).toBe("idea");
    expect(ideaBody.idempotency_key).toBeTruthy();

    await user.click(screen.getByRole("link", { name: "返回 AIclip 项目首页" }));
    await user.type(await screen.findByLabelText("素材项目名称"), "我的素材");
    await user.click(screen.getByRole("button", { name: /整理素材/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "素材准备" })).toBeInTheDocument();
    expect(getProjects().map((item) => item.active_stage)).toEqual(["planning", "assets"]);
    expect(requests(fetchMock, "POST", "/api/projects")).toHaveLength(2);
  });

  it("shows project loading failures and retries the real list", async () => {
    let failed = false;
    const { fetchMock } = installApi({
      initialProjects: [projectFixture("p1", "恢复后的项目")],
      onRequest: (url) => {
        if (url.pathname === "/api/projects" && !failed) {
          failed = true;
          throw new TypeError("offline");
        }
        return undefined;
      },
    });
    const user = userEvent.setup();
    renderApp();
    expect(await screen.findByRole("alert")).toHaveTextContent("项目列表读取失败");
    await user.click(screen.getByRole("button", { name: "重试" }));
    expect(await screen.findByRole("heading", { name: "恢复后的项目" })).toBeInTheDocument();
    expect(requests(fetchMock, "GET", "/api/projects").length).toBeGreaterThanOrEqual(2);
  });

  it("renames one project and deletes only the confirmed target", async () => {
    const { fetchMock, getProjects } = installApi({ initialProjects: [projectFixture("p1", "项目一"), projectFixture("p2", "项目二", "assets", "assets")] });
    const user = userEvent.setup();
    renderApp();
    const first = await screen.findByRole("article", { name: "项目一" });
    await user.click(within(first).getByRole("button", { name: "重命名" }));
    const nameInput = within(first).getByLabelText("新项目名称");
    await user.clear(nameInput);
    await user.type(nameInput, "改名后的项目");
    await user.click(within(first).getByRole("button", { name: "保存名称" }));
    expect(await screen.findByRole("heading", { name: "改名后的项目" })).toBeInTheDocument();
    expect(requests(fetchMock, "PATCH", "/api/projects/p1")[0][1]?.body).toContain('"expected_revision":1');

    const second = screen.getByRole("article", { name: "项目二" });
    await user.click(within(second).getByRole("button", { name: "删除" }));
    expect(within(second).getByText(/其他项目不受影响/)).toBeInTheDocument();
    await user.click(within(second).getByRole("button", { name: "确认删除" }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "项目二" })).not.toBeInTheDocument());
    expect(screen.getByRole("heading", { name: "改名后的项目" })).toBeInTheDocument();
    expect(getProjects().map((item) => item.project_id)).toEqual(["p1"]);
    expect(String(requests(fetchMock, "DELETE", "/api/projects/p2")[0][0])).toContain("expected_revision=1");
  });
});

describe("DU-01 workspace regressions in a DU-02 project context", () => {
  it("navigates all four stages with expected_revision and preserves the project ID", async () => {
    const { fetchMock, getProjects } = installApi({ initialProjects: [projectFixture("p1", "四阶段项目")] });
    const user = userEvent.setup();
    renderApp("/projects/p1/workspace/planning");
    expect(await screen.findByRole("heading", { level: 1, name: "拍摄规划" })).toBeInTheDocument();
    for (const [index, label] of ["素材准备", "智能剪辑", "成片交付", "拍摄规划"].entries()) {
      await user.click(within(screen.getByRole("navigation", { name: "创作阶段" })).getByRole("button", { name: new RegExp(label) }));
      expect(await screen.findByRole("heading", { level: 1, name: label })).toBeInTheDocument();
      await waitFor(() => expect(getProjects()[0].project_revision).toBe(index + 2));
    }
    expect(getProjects()[0].project_id).toBe("p1");
    const revisions = requests(fetchMock, "PATCH", "/api/projects/p1").map(([, init]) => (
      JSON.parse(String(init?.body)) as { expected_revision: number }
    ).expected_revision);
    expect(revisions).toEqual([1, 2, 3, 4]);
    expect(screen.getByText(/已保存 · revision 5/)).toBeInTheDocument();
  });

  it("collapses and restores the asset and AI panels", async () => {
    installApi({ initialProjects: [projectFixture("p1", "面板项目", "assets", "assets")] });
    const user = userEvent.setup();
    renderApp("/projects/p1/workspace/assets");
    await user.click(await screen.findByRole("button", { name: "收起素材栏" }));
    expect(screen.queryByRole("complementary", { name: "素材库" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "展开素材栏" }));
    expect(screen.getByRole("complementary", { name: "素材库" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "收起 AI 助手" }));
    expect(screen.queryByRole("complementary", { name: "AI 剪辑助手" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "展开 AI 助手" }));
    expect(screen.getByRole("complementary", { name: "AI 剪辑助手" })).toBeInTheDocument();
  });

  it("shows real meta failure and retries without losing the project workspace", async () => {
    let failed = false;
    installApi({
      initialProjects: [projectFixture("p1", "断连项目", "assets", "assets")],
      onRequest: (url) => {
        if (url.pathname === "/api/meta" && !failed) {
          failed = true;
          throw new TypeError("offline");
        }
        return undefined;
      },
    });
    const user = userEvent.setup();
    renderApp("/projects/p1/workspace/assets");
    expect(await screen.findByRole("alert")).toHaveTextContent("暂时无法读取服务信息");
    expect(screen.getByRole("heading", { level: 1, name: "素材准备" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "重新连接" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect((await screen.findAllByText(APP_META.version)).length).toBeGreaterThan(0);
  });

  it("preserves the HTTP 503 meta regression without stale version or a blank workspace", async () => {
    let unavailable = true;
    installApi({
      initialProjects: [projectFixture("p1", "503项目")],
      onRequest: (url) => {
        if (url.pathname === "/api/meta" && unavailable) {
          return errorResponse(503, "service_unavailable", "HTTP 503：服务暂时不可用。");
        }
        return undefined;
      },
    });
    const user = userEvent.setup();
    renderApp("/projects/p1/workspace/planning");
    expect(await screen.findByRole("alert")).toHaveTextContent("HTTP 503");
    expect(screen.queryByText(APP_META.version)).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "拍摄规划" })).toBeInTheDocument();
    unavailable = false;
    await user.click(screen.getByRole("button", { name: "重新连接" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect((await screen.findAllByText(APP_META.version)).length).toBeGreaterThan(0);
  });

  it("rejects malformed success responses without crashing the shell", async () => {
    installApi({ onRequest: (url) => url.pathname === "/api/meta" ? jsonResponse({ version: 42, stages: [] }) : undefined });
    renderApp();
    expect(await screen.findByRole("alert")).toHaveTextContent("数据不完整");
    expect(screen.getByRole("heading", { name: /把零散的素材/ })).toBeInTheDocument();
  });

  it("shows a revision conflict and can reload instead of overwriting", async () => {
    let conflict = true;
    installApi({
      initialProjects: [projectFixture("p1", "冲突项目")],
      onRequest: (url, init) => {
        if (url.pathname === "/api/projects/p1" && init?.method === "PATCH" && conflict) {
          conflict = false;
          return errorResponse(409, "revision_conflict", "另一个标签页已保存。", 9);
        }
        return undefined;
      },
    });
    const user = userEvent.setup();
    renderApp("/projects/p1/workspace/planning");
    const navigation = within(await screen.findByRole("navigation", { name: "创作阶段" }));
    await user.click(navigation.getByRole("button", { name: /素材准备/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("另一个标签页已保存");
    expect(screen.getByText("服务器当前 revision：9")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "拍摄规划" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "载入最新项目" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(screen.getByText("冲突项目")).toBeInTheDocument();
  });

  it("keeps old workspace links project-neutral and provides a not-found route", async () => {
    const { fetchMock } = installApi({ initialProjects: [projectFixture("p1", "不能被隐式选择")] });
    const first = renderApp("/workspace/editing");
    expect(await screen.findByRole("heading", { name: "请先选择一个真实项目" })).toBeInTheDocument();
    expect(requests(fetchMock, "POST", "/api/projects")).toHaveLength(0);
    expect(fetchMock.mock.calls.some(([input]) => /\/api\/projects\/p1/.test(String(input)))).toBe(false);
    first.unmount();
    renderApp("/not-a-page");
    expect(await screen.findByRole("heading", { name: "没有找到这个页面" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "返回项目首页" })).toHaveAttribute("href", "/");
  });
});

describe("DU-03 real asset workspace", () => {
  it("loads an Asset from the API and selects its authorized original preview", async () => {
    const asset = assetFixture();
    installApi({
      initialProjects: [projectFixture("p1", "真实素材项目", "assets", "assets")],
      onRequest: (url) => url.pathname === "/api/projects/p1/assets"
        ? jsonResponse({ assets: [asset] })
        : undefined,
    });
    const user = userEvent.setup();
    renderApp("/projects/p1/workspace/assets");
    const card = await screen.findByRole("button", { name: /01-context\.mp4/ });
    expect(card).toHaveTextContent("含原声");
    expect(card).toHaveTextContent("SHA-256 5dbdd8150105");
    await user.click(card);
    expect(screen.getByLabelText("原片预览 01-context.mp4")).toHaveAttribute("src", asset.media_url);
    expect(screen.getByText("原片预览 · hash已校验")).toBeInTheDocument();
  });
});
