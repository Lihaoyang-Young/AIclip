import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { WorkflowPanel } from "./WorkflowPanel";
import {
  approvePlan,
  createAssessmentJob,
  retryJob,
  type Asset,
  type Job,
  type Project,
  type Workspace,
} from "../api/client";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    createAssessmentJob: vi.fn(),
    approvePlan: vi.fn(),
    cancelJob: vi.fn(),
    retryJob: vi.fn(),
  };
});

const project: Project = {
  project_id: "p1",
  name: "Workflow",
  start_mode: "assets",
  status: "active",
  active_stage: "assets",
  project_revision: 1,
  schema_version: 1,
  created_at: "2026-12-14T08:00:00Z",
  updated_at: "2026-12-14T08:00:00Z",
};

const asset: Asset = {
  asset_id: "a1",
  project_id: "p1",
  media_type: "video",
  origin: "upload",
  display_name: "sample.mp4",
  content_hash: "a".repeat(64),
  size_bytes: 1000,
  mime_type: "video/mp4",
  probe: {
    video_start_us: 0,
    video_end_us: 1_000_000,
    container_duration_us: 1_000_000,
    has_audio: true,
    video_stream_index: 0,
    audio_stream_index: 1,
    video_codec: "h264",
    audio_codec: "aac",
    width: 1280,
    height: 720,
    pix_fmt: "yuv420p",
    frame_rate: "30/1",
    audio_sample_rate: 48000,
    audio_channels: 2,
  },
  source_range: { start_us: 0, end_us: 1_000_000 },
  media_url: "/api/projects/p1/assets/a1/media",
  created_at: "2026-12-14T08:00:00Z",
};

const musicAsset: Asset = {
  ...asset,
  asset_id: "music1",
  media_type: "audio",
  display_name: "music.wav",
  content_hash: "e".repeat(64),
  mime_type: "audio/wav",
  probe: {
    video_start_us: null,
    video_end_us: null,
    container_duration_us: 1_000_000,
    has_audio: true,
    video_stream_index: null,
    audio_stream_index: 0,
    video_codec: null,
    audio_codec: "pcm_s16le",
    width: null,
    height: null,
    pix_fmt: null,
    frame_rate: null,
    audio_sample_rate: 48000,
    audio_channels: 2,
  },
  media_url: "/api/projects/p1/assets/music1/media",
};

function jobFixture(type = "assessment", status: Job["status"] = "queued"): Job {
  return {
    job_id: `${type}-1`,
    project_id: "p1",
    type,
    status,
    input_revision: 1,
    input_hash: "b".repeat(64),
    attempt: 1,
    progress: 0,
    cancel_requested: false,
    result: null,
    error_code: null,
    error_message: null,
    retry_of_job_id: null,
    created_at: "2026-12-14T08:00:00Z",
    updated_at: "2026-12-14T08:00:00Z",
    finished_at: null,
  };
}

function baseWorkspace(): Workspace {
  return {
    project,
    assets: [asset],
    jobs: [],
    artifacts: [],
    workflow_mode: "collaborative",
    workflow_stage: "assess",
    pending_milestone: null,
    goal: "",
    target_duration_us: null,
    prompt: null,
    render_options: { subtitles: false, keep_original: true, fade: false },
    conversation: [],
    creation_plan: null,
    edit_plan: null,
    creation_plan_ref: null,
    last_success_artifact_id: null,
  };
}

describe("WorkflowPanel real API actions", () => {
  beforeEach(() => vi.clearAllMocks());

  it("submits the complete assessment goal, mode, options and idempotency key", async () => {
    const user = userEvent.setup();
    const createdProject = { ...project, project_revision: 2 };
    vi.mocked(createAssessmentJob).mockResolvedValue({
      job: jobFixture(),
      project: createdProject,
      created: true,
    });
    const onProjectChange = vi.fn();
    const workspace = { ...baseWorkspace(), assets: [asset, musicAsset] };
    const onRefresh = vi.fn().mockResolvedValue(workspace);
    render(<WorkflowPanel workspace={workspace} stage="assets" disabled={false} onProjectChange={onProjectChange} onRefresh={onRefresh} />);

    await user.type(screen.getByLabelText("剪辑目标"), "5秒测试目标");
    await user.clear(screen.getByLabelText("目标时长（秒）"));
    await user.type(screen.getByLabelText("目标时长（秒）"), "5");
    await user.selectOptions(screen.getByLabelText("协作模式"), "fine");
    await user.click(screen.getByLabelText("烧录字幕"));
    await user.selectOptions(screen.getByLabelText("本地配乐"), "music1");
    await user.click(screen.getByRole("button", { name: "开始素材评估" }));

    expect(createAssessmentJob).toHaveBeenCalledWith("p1", expect.objectContaining({
      asset_ids: ["a1"],
      goal: "5秒测试目标",
      target_duration_us: 5_000_000,
      mode: "fine",
      prompt: null,
      render_options: { subtitles: true, keep_original: true, fade: false, music_asset_id: "music1" },
      expected_revision: 1,
    }));
    const input = vi.mocked(createAssessmentJob).mock.calls[0][1];
    expect(input.idempotency_key).toMatch(/^assessment-/);
    expect(onProjectChange).toHaveBeenCalledWith(createdProject);
    expect(onRefresh).toHaveBeenCalledTimes(2);
  });

  it("submits a custom prompt while the existing blank path stays on the default", async () => {
    const user = userEvent.setup();
    const workspace = baseWorkspace();
    vi.mocked(createAssessmentJob).mockResolvedValue({
      job: jobFixture(), project, created: true,
    });
    render(<WorkflowPanel workspace={workspace} stage="assets" disabled={false} onProjectChange={vi.fn()} onRefresh={vi.fn().mockResolvedValue(workspace)} />);
    await user.type(screen.getByLabelText("剪辑目标"), "自定义提示词目标");
    await user.type(screen.getByLabelText("自定义提示词（可选）"), "保留完整动作，不虚构缺失素材。");
    await user.click(screen.getByRole("button", { name: "开始素材评估" }));
    expect(createAssessmentJob).toHaveBeenCalledWith("p1", expect.objectContaining({
      prompt: "保留完整动作，不虚构缺失素材。",
    }));
  });

  it("binds creation approval to the current revision and full plan hash", async () => {
    const user = userEvent.setup();
    const workspace = {
      ...baseWorkspace(),
      workflow_stage: "creation_review",
      pending_milestone: "creation" as const,
      creation_plan: {
        revision: 1,
        goal: "测试目标",
        summary: "开场、活动、结果均有依据",
        asset_bindings: [{
          source_id: "video_01", asset_id: "a1", content_hash: "a".repeat(64),
        }],
        steps: [{
          node: "开场交代",
          source_ids: ["video_01"],
          evidence: "可见场地",
          action: "",
          purpose: "",
          fallback: "",
        }],
      },
      creation_plan_ref: { kind: "creation_plan", revision: 1, hash: "c".repeat(64) },
      project: { ...project, project_revision: 2, active_stage: "editing" as const },
    };
    vi.mocked(approvePlan).mockResolvedValue({
      project: { ...workspace.project, project_revision: 3 },
      approved: true,
    });
    const onRefresh = vi.fn().mockResolvedValue(workspace);
    render(<WorkflowPanel workspace={workspace} stage="editing" disabled={false} onProjectChange={vi.fn()} onRefresh={onRefresh} />);

    expect(screen.getByText("开场、活动、结果均有依据")).toBeInTheDocument();
    expect(screen.getByText("可见场地")).toBeInTheDocument();
    expect(screen.getByText("video_01 · sample.mp4")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "确认创作计划" }));
    expect(approvePlan).toHaveBeenCalledWith("p1", {
      milestone: "creation",
      plan_revision: 1,
      plan_hash: "c".repeat(64),
      expected_revision: 2,
    });
    expect(onRefresh).toHaveBeenCalledTimes(2);
  });

  it("keeps the last success playable and retries a failed render with a new attempt", async () => {
    const user = userEvent.setup();
    const failed = {
      ...jobFixture("render", "failed"),
      error_code: "internal_error",
      error_message: "渲染失败，可安全重试",
      result: { warnings: ["配乐不存在或无法读取，已按原声设置继续导出。"] },
      finished_at: "2026-12-14T08:01:00Z",
    };
    const artifact = {
      artifact_id: "out1",
      project_id: "p1",
      job_id: "previous-render",
      kind: "render",
      revision: 1,
      content_hash: "d".repeat(64),
      size_bytes: 1000,
      mime_type: "video/mp4",
      status: "ready" as const,
      current: true,
      download_url: "/api/projects/p1/artifacts/out1/download",
      created_at: "2026-12-14T08:00:00Z",
    };
    const workspace = {
      ...baseWorkspace(),
      project: { ...project, active_stage: "delivery" as const },
      jobs: [failed],
      artifacts: [artifact],
      last_success_artifact_id: "out1",
    };
    vi.mocked(retryJob).mockResolvedValue({
      ...jobFixture("render", "queued"),
      attempt: 2,
      retry_of_job_id: failed.job_id,
    });
    const onRefresh = vi.fn().mockResolvedValue(workspace);
    render(<WorkflowPanel workspace={workspace} stage="delivery" disabled={false} onProjectChange={vi.fn()} onRefresh={onRefresh} />);

    expect(screen.getByText("渲染失败，可安全重试")).toBeInTheDocument();
    expect(screen.getByText("配乐不存在或无法读取，已按原声设置继续导出。")).toBeInTheDocument();
    expect(screen.getByLabelText("当前成功成片")).toHaveAttribute("src", `${artifact.download_url}?inline=1`);
    expect(screen.getByRole("link", { name: /下载 MP4/ })).toHaveAttribute("href", artifact.download_url);
    await user.click(screen.getByRole("button", { name: "重试任务" }));
    expect(retryJob).toHaveBeenCalledWith("p1", failed.job_id, expect.objectContaining({
      expected_revision: 1,
    }));
    expect(vi.mocked(retryJob).mock.calls[0][2].idempotency_key).toMatch(/^retry-/);
    expect(onRefresh).toHaveBeenCalledTimes(2);
  });

  it("does not present a stale historical artifact as the current new-goal success", () => {
    const workspace = {
      ...baseWorkspace(),
      project: { ...project, active_stage: "delivery" as const },
      workflow_stage: "assess",
      goal: "新目标",
      artifacts: [{
        artifact_id: "old-render",
        project_id: "p1",
        job_id: "old-job",
        kind: "render",
        revision: 1,
        content_hash: "d".repeat(64),
        size_bytes: 1000,
        mime_type: "video/mp4",
        status: "ready" as const,
        current: false,
        download_url: "/api/projects/p1/artifacts/old-render/download",
        created_at: "2026-12-14T08:00:00Z",
      }],
      last_success_artifact_id: null,
    };
    render(<WorkflowPanel workspace={workspace} stage="delivery" disabled={false} onProjectChange={vi.fn()} onRefresh={vi.fn()} />);
    expect(screen.queryByLabelText("当前成功成片")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /下载 MP4/ })).not.toBeInTheDocument();
    expect(screen.getByText(/还没有成功成片/)).toBeInTheDocument();
  });
});
