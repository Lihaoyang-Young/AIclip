import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { GenerationPanel } from "./GenerationPanel";
import {
  adoptGeneration,
  authorizeGeneration,
  createGenerationRequest,
  discardGeneration,
  getGeneration,
  getGenerationProviders,
  getProject,
  getTimeline,
  reconcileGeneration,
  updateGenerationPolicy,
} from "../api/client";
import type { GenerationAdoptResponse, GenerationRequest, GenerationSnapshot, Job, Project, Timeline } from "../api/contracts";

vi.mock("../api/client", () => ({
  adoptGeneration: vi.fn(), authorizeGeneration: vi.fn(), cancelGeneration: vi.fn(),
  createGenerationRequest: vi.fn(), createGenerationSuggestions: vi.fn(), discardGeneration: vi.fn(),
  getGeneration: vi.fn(), getGenerationProviders: vi.fn(), getProject: vi.fn(), getTimeline: vi.fn(),
  reconcileGeneration: vi.fn(), updateGenerationPolicy: vi.fn(),
}));

const project = {
  project_id: "p1", name: "生成项目", start_mode: "assets", status: "active", active_stage: "editing",
  project_revision: 2, schema_version: 1, created_at: "2026-12-18T00:00:00Z", updated_at: "2026-12-18T00:00:00Z",
} as Project;
const timeline = { id: "timeline-1", revision: 1 } as Timeline;
const job = { job_id: "job-1", project_id: "p1", type: "generation", status: "queued" } as Job;

function request(changes: Partial<GenerationRequest> = {}): GenerationRequest {
  return {
    request_id: "req-1", project_id: "p1", status: "awaiting_approval", purpose: "broll",
    mode: "text_to_video", prompt: "校园空镜", negative_prompt: "", duration_us: 2_000_000,
    size: "1280*720", reference_asset_ids: [], reference_content_hashes: [],
    source_suggestion_id: null, regeneration_of: null, provider: "dashscope", model: "wan2.6-t2v",
    request_fingerprint: "a".repeat(64), timeline_id: "timeline-1", timeline_revision: 1,
    target_track_id: "video-v1", target_timeline_start: null, job_id: null, provider_task_id: null,
    candidate_asset_id: null, adopted_clip_ids: [], usage: {}, cost_status: "unknown",
    error_code: null, error_message: null, created_at: "2026-12-18T00:00:00Z", updated_at: "2026-12-18T00:00:00Z",
    ...changes,
  } as GenerationRequest;
}

function snapshot(enabled = true, requests: GenerationRequest[] = []): GenerationSnapshot {
  return {
    policy: { enabled, allowed_purposes: ["broll"] }, requests,
    usage: {
      uploaded_duration_us: 10_000_000, generated_duration_us: 0, adopted_generated_duration_us: 0,
      timeline_duration_us: 10_000_000, generated_assets: 0, adopted_generated_clips: 0,
      actual_cost: null, cost_status: "unknown",
    },
  } as GenerationSnapshot;
}

function renderPanel(onRefresh = vi.fn().mockResolvedValue({})) {
  render(<GenerationPanel project={project} timeline={timeline} jobs={[]} onRefresh={onRefresh} />);
  return onRefresh;
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getGeneration).mockResolvedValue(snapshot());
  vi.mocked(getGenerationProviders).mockResolvedValue({ providers: [{
    provider: "dashscope", model: "wan2.6-t2v", configured: false, modes: ["text_to_video"],
    min_duration_us: 2_000_000, max_duration_us: 15_000_000, sizes: ["1280*720"],
    async_submit: true, query: true, cancel: false, reference_transport: "not_required", notes: [],
  }] });
  vi.mocked(getProject).mockResolvedValue(project);
  vi.mocked(getTimeline).mockResolvedValue({ timeline, project_revision: 2, migrated: false });
});

describe("GenerationPanel", () => {
  it("hides stale suggestions and shows the latest pending and failed states", async () => {
    const previous = { ...job, type: "generation_suggestion", status: "succeeded",
      result: { suggestions: [{ suggestion_id: "s1", prompt: "旧建议", purpose: "broll",
        duration_us: 5000000, rationale: "场景转换", reference_asset_ids: [] }] } } as Job;
    const running = { ...job, type: "generation_suggestion", job_id: "next", status: "running" } as Job;
    const panel = (jobs: Job[]) => <GenerationPanel project={project} timeline={timeline}
      jobs={jobs} onRefresh={vi.fn()} />;
    const view = render(panel([previous]));
    expect(await screen.findByText("旧建议")).toBeVisible();
    view.rerender(panel([previous, running]));
    expect(screen.queryByText("旧建议")).not.toBeInTheDocument();
    expect(screen.getByText(/正在获取 AI 建议/)).toBeVisible();
    const button = screen.getByRole("button", { name: /获取AI建议/ });
    expect(button).toBeDisabled();
    view.rerender(panel([previous, { ...running, status: "failed", error_message: "AI建议格式无效" }]));
    expect(screen.getByRole("alert")).toHaveTextContent("AI建议格式无效");
    await waitFor(() => expect(button).toBeEnabled());
    expect(screen.queryByText("旧建议")).not.toBeInTheDocument();
    expect(createGenerationRequest).not.toHaveBeenCalled();
  });

  it("explains blocked reference modes before freezing a request and allows switching back", async () => {
    const state = snapshot();
    state.policy.allowed_purposes = ["broll", "image_to_video"];
    vi.mocked(getGeneration).mockResolvedValue(state);
    renderPanel();
    const prepare = await screen.findByRole("button", { name: "准备生成请求（尚未提交）" });
    await waitFor(() => expect(prepare).toBeEnabled());
    const purpose = screen.getByRole("combobox", { name: "用途" });
    await userEvent.selectOptions(purpose, "image_to_video");
    expect(screen.getByText(/尚未启用参考图传输/)).toBeVisible();
    expect(prepare).toBeDisabled();
    await userEvent.selectOptions(purpose, "broll");
    const mode = screen.getByRole("combobox", { name: "生成方式" });
    for (const option of ["image_to_video", "first_last_frame"]) {
      await userEvent.selectOptions(mode, option);
      expect(prepare).toBeDisabled();
    }
    await userEvent.selectOptions(mode, "text_to_video");
    expect(prepare).toBeEnabled();
    expect(createGenerationRequest).not.toHaveBeenCalled();
    expect(authorizeGeneration).not.toHaveBeenCalled();
  });

  it("saves an explicit project switch and purpose whitelist", async () => {
    vi.mocked(getGeneration).mockResolvedValue(snapshot(false));
    vi.mocked(updateGenerationPolicy).mockImplementation(async (_id, input) => ({
      policy: { enabled: input.enabled, allowed_purposes: input.allowed_purposes ?? [] }, project, created: true,
    }));
    renderPanel();
    const master = await screen.findByRole("checkbox", { name: "允许本项目使用AI补充素材" });
    await userEvent.click(master);
    await userEvent.click(screen.getByRole("button", { name: "保存生成设置" }));
    await waitFor(() => expect(updateGenerationPolicy).toHaveBeenCalledWith("p1", expect.objectContaining({
      enabled: true, allowed_purposes: ["broll"], expected_revision: 2,
    })));
    expect(await screen.findByText(/每次视频仍需单独确认/)).toBeInTheDocument();
  });

  it("requires per-request confirmation, previews the candidate and adopts through CAS", async () => {
    const pending = request();
    const ready = request({ status: "ready_for_review", candidate_asset_id: "generated-1", job_id: "job-1" });
    let current = snapshot(true, []);
    vi.mocked(getGeneration).mockImplementation(async () => current);
    vi.mocked(createGenerationRequest).mockResolvedValue({ request: pending, created: true });
    vi.mocked(authorizeGeneration).mockImplementation(async () => {
      current = snapshot(true, [ready]);
      return { request: ready, job, project, created: true };
    });
    vi.mocked(adoptGeneration).mockResolvedValue({
      request: request({ status: "adopted" }), timeline: { timeline },
    } as GenerationAdoptResponse);
    const refresh = renderPanel();
    await userEvent.type(await screen.findByLabelText("补充素材描述"), "图书馆外的校园空镜");
    await userEvent.click(screen.getByRole("button", { name: "准备生成请求（尚未提交）" }));
    expect(await screen.findByRole("region", { name: "本次生成确认" })).toHaveTextContent("费用未知");
    expect(createGenerationRequest).toHaveBeenCalledWith("p1", expect.objectContaining({
      prompt: "图书馆外的校园空镜", expected_revision: 2, expected_timeline_revision: 1,
    }));
    expect(authorizeGeneration).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "确认并生成这一次" }));
    expect(await screen.findByRole("button", { name: "采用并插入当前Timeline" })).toBeInTheDocument();
    expect(authorizeGeneration).toHaveBeenCalledWith("p1", "req-1", expect.objectContaining({
      request_fingerprint: "a".repeat(64), expected_timeline_revision: 1,
    }));
    await userEvent.click(screen.getByRole("button", { name: "采用并插入当前Timeline" }));
    await waitFor(() => expect(adoptGeneration).toHaveBeenCalledWith("p1", "req-1", expect.objectContaining({
      timeline_id: "timeline-1", expected_revision: 1, expected_project_revision: 2,
    })));
    expect(refresh).toHaveBeenCalled();
  });

  it("does not prepare another request if discard failed", async () => {
    const ready = request({ status: "ready_for_review", candidate_asset_id: "generated-1" });
    vi.mocked(getGeneration).mockResolvedValue(snapshot(true, [ready]));
    vi.mocked(discardGeneration).mockRejectedValueOnce(new Error("舍弃失败"));
    const refresh = renderPanel();
    await userEvent.click(await screen.findByRole("button", { name: "重新生成（需新授权）" }));
    expect(await screen.findByText("舍弃失败")).toBeVisible();
    expect(createGenerationRequest).not.toHaveBeenCalled();
    expect(authorizeGeneration).not.toHaveBeenCalled();
    expect(refresh).not.toHaveBeenCalled();
  });

  it("refreshes both the request and workspace assets after discard", async () => {
    const ready = request({ status: "ready_for_review", candidate_asset_id: "generated-1" });
    const discarded = request({ status: "discarded" });
    vi.mocked(getGeneration).mockResolvedValue(snapshot(true, [ready]));
    vi.mocked(discardGeneration).mockImplementationOnce(async () => {
      vi.mocked(getGeneration).mockResolvedValue(snapshot(true, [discarded]));
      return { request: discarded };
    });
    const refresh = renderPanel();
    await userEvent.click(await screen.findByRole("button", { name: "舍弃" }));
    expect(await screen.findByText("已舍弃")).toBeVisible();
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it("regeneration creates a fresh pending request without replaying authorization", async () => {
    const ready = request({ status: "ready_for_review", candidate_asset_id: "generated-1" });
    vi.mocked(getGeneration).mockResolvedValue(snapshot(true, [ready]));
    vi.mocked(discardGeneration).mockResolvedValue({ request: request({ status: "discarded" }) });
    vi.mocked(createGenerationRequest).mockResolvedValue({
      request: request({ request_id: "req-2", regeneration_of: "req-1" }), created: true,
    });
    const refresh = renderPanel();
    await userEvent.click(await screen.findByRole("button", { name: "重新生成（需新授权）" }));
    expect(await screen.findByRole("region", { name: "本次生成确认" })).toBeInTheDocument();
    expect(discardGeneration).toHaveBeenCalled();
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(createGenerationRequest).toHaveBeenCalledWith("p1", expect.objectContaining({ regeneration_of: "req-1" }));
    expect(authorizeGeneration).not.toHaveBeenCalled();
  });

  it("shows unknown outcome reconciliation without another submission", async () => {
    const uncertain = request({ status: "reconcile_required", provider_task_id: "task-1", error_message: "结果未知" });
    vi.mocked(getGeneration).mockResolvedValue(snapshot(true, [uncertain]));
    vi.mocked(reconcileGeneration).mockImplementationOnce(async () => {
      const ready = request({ status: "ready_for_review", candidate_asset_id: "generated-1" });
      vi.mocked(getGeneration).mockResolvedValue(snapshot(true, [ready]));
      return { job, project, created: true };
    });
    renderPanel();
    await userEvent.click(await screen.findByRole("button", { name: "查询原Provider任务（不重新生成）" }));
    expect(await screen.findByRole("button", { name: "采用并插入当前Timeline" })).toBeVisible();
    await waitFor(() => expect(reconcileGeneration).toHaveBeenCalledWith("p1", "req-1", expect.any(Object)));
    expect(createGenerationRequest).not.toHaveBeenCalled();
    expect(authorizeGeneration).not.toHaveBeenCalled();
  });
});
