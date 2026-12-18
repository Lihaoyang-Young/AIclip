import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AgentAssistant } from "./AgentAssistant";
import {
  ApiError,
  cancelJob,
  createAgentTask,
  createAuthorization,
  type Asset,
  type Job,
  type Project,
  type Workspace,
} from "../api/client";
import type { Timeline, TimelineClip, TimelineTrack } from "../api/contracts";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    createAgentTask: vi.fn(),
    createAuthorization: vi.fn(),
    cancelJob: vi.fn(),
    retryJob: vi.fn(),
  };
});

const NOW = "2026-12-16T00:00:00Z";
const project: Project = {
  project_id: "p1", name: "人机编辑项目", start_mode: "assets", status: "active",
  active_stage: "editing", project_revision: 4, schema_version: 1, created_at: NOW, updated_at: NOW,
};
const video: Asset = {
  asset_id: "a1", project_id: "p1", media_type: "video", origin: "upload", display_name: "source.mp4",
  content_hash: "a".repeat(64), size_bytes: 1000, mime_type: "video/mp4",
  probe: {
    video_start_us: 0, video_end_us: 2_000_000, container_duration_us: 2_000_000, has_audio: true,
    video_stream_index: 0, audio_stream_index: 1, video_codec: "h264", audio_codec: "aac",
    width: 320, height: 180, pix_fmt: "yuv420p", frame_rate: "30/1", audio_sample_rate: 48000, audio_channels: 2,
  },
  source_range: { start_us: 0, end_us: 2_000_000 }, media_url: "/media/a1", created_at: NOW,
};

function clip(id: string, trackId: string, extra: Partial<TimelineClip> = {}): TimelineClip {
  return {
    id, asset_id: "a1", track_id: trackId, source_in: 0, source_out: 2_000_000,
    timeline_start: 0, duration_us: 2_000_000, playback_rate: { num: 1, den: 1 },
    linked_group_id: null, text: null, locked: false, muted: false, loop: false, volume: 1,
    protected_properties: [], effects: [], reason: "", source: null, provenance: "user", ...extra,
  };
}

function track(id: string, role: TimelineTrack["role"], clips: TimelineClip[] = []): TimelineTrack {
  return {
    id, role, kind: role === "video" ? "video" : role === "subtitle" ? "subtitle" : "audio",
    name: { video: "视频 V1", original: "原声 A1", music: "音乐 M1", subtitle: "字幕 S1" }[role],
    z_order: 0, clips,
  };
}

function timelineFixture(): Timeline {
  return {
    schema_version: 1, id: "timeline-1", project_id: "p1", revision: 3, timebase: 1_000_000,
    fps: { num: 30, den: 1 }, canvas: { width: 1280, height: 720 }, audio_sample_rate: 48000,
    tracks: [
      track("video-v1", "video", [clip("clip-video", "video-v1")]),
      track("audio-original", "original", [clip("clip-audio", "audio-original")]),
      track("audio-music", "music"), track("subtitle-s1", "subtitle"),
    ],
    transitions: [], duration_us: 2_000_000, metadata: {},
  };
}

function agentJob(overrides: Partial<Job>): Job {
  return {
    job_id: "job-agent", project_id: "p1", type: "agent_edit", status: "queued",
    input_revision: 4, input_hash: "b".repeat(64), attempt: 1, progress: 0,
    cancel_requested: false, result: null, error_code: null, error_message: null,
    retry_of_job_id: null, created_at: NOW, updated_at: NOW, finished_at: null,
    ...overrides,
  };
}

function workspaceFixture(timeline: Timeline, jobs: Job[] = []): Workspace {
  return {
    project, assets: [video], jobs, artifacts: [], workflow_mode: "collaborative",
    workflow_stage: "assess", pending_milestone: null, goal: "", target_duration_us: null,
    prompt: null, render_options: { subtitles: false, keep_original: true, fade: false },
    conversation: [], creation_plan: null, edit_plan: null, creation_plan_ref: null,
    edit_plan_ref: null, timeline, timeline_ref: null, last_success_artifact_id: null,
  };
}

const selection = {
  clipId: "clip-video", trackId: "video-v1", trackName: "视频 V1", clipLabel: "source.mp4",
};

beforeEach(() => vi.clearAllMocks());

describe("DU-05 AgentAssistant visible/removable context and governed grants", () => {
  it("DU06 explicitly adds and removes the next shot for two-endpoint transition commands", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture();
    timeline.tracks[0].clips.push(clip("next-video", "video-v1", { timeline_start: 2_000_000 }));
    vi.mocked(createAgentTask).mockResolvedValue({ job: agentJob({}), project, created: true });
    render(<AgentAssistant workspace={workspaceFixture(timeline)} stageLabel="智能剪辑" timeline={timeline}
      selection={selection} playheadUs={0} disabled={false} onRefresh={vi.fn().mockResolvedValue(workspaceFixture(timeline))} />);
    await user.click(screen.getByRole("button", { name: "附加下一镜上下文（两镜头转场）" }));
    await user.type(screen.getByLabelText("告诉 AI 想怎么改"), "给这两镜加交叉溶解");
    await user.click(screen.getByRole("button", { name: "发送给 AI" }));
    await waitFor(() => expect(createAgentTask).toHaveBeenCalledTimes(1));
    expect(vi.mocked(createAgentTask).mock.calls[0][1].context.selected_clip_ids).toEqual(["clip-video", "next-video"]);
    await user.click(screen.getByRole("button", { name: "移除上下文：下一镜" }));
    await user.type(screen.getByLabelText("告诉 AI 想怎么改"), "只改当前片段");
    await user.click(screen.getByRole("button", { name: "发送给 AI" }));
    await waitFor(() => expect(createAgentTask).toHaveBeenCalledTimes(2));
    expect(vi.mocked(createAgentTask).mock.calls[1][1].context.selected_clip_ids).toEqual(["clip-video"]);
  });
  it("shows context chips and omits a removed clip/track/playhead from the provider request", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture();
    vi.mocked(createAgentTask).mockResolvedValue({
      job: agentJob({}), project, created: true,
    });
    const onRefresh = vi.fn().mockResolvedValue(workspaceFixture(timeline));
    const { rerender } = render(
      <AgentAssistant
        workspace={workspaceFixture(timeline)}
        stageLabel="智能剪辑"
        timeline={timeline}
        selection={selection}
        playheadUs={32_000_000}
        disabled={false}
        onRefresh={onRefresh}
      />,
    );
    const chips = screen.getByLabelText("AI 上下文芯片");
    expect(within(chips).getByText("项目 人机编辑项目")).toBeInTheDocument();
    expect(within(chips).getByText("阶段 智能剪辑")).toBeInTheDocument();
    expect(within(chips).getByText("Timeline revision 3")).toBeInTheDocument();
    expect(within(chips).getByText(/片段 source\.mp4/)).toBeInTheDocument();
    expect(within(chips).getByText(/轨道 视频 V1/)).toBeInTheDocument();
    expect(within(chips).getByText(/播放位置 00:32\.000/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "移除上下文：片段 source.mp4" }));
    expect(within(chips).queryByText(/片段 source\.mp4/)).not.toBeInTheDocument();
    expect(screen.getByText(/片段引用已移除/)).toBeInTheDocument();
    // A parent refresh/re-render must not silently re-attach the removed chip.
    rerender(
      <AgentAssistant
        workspace={workspaceFixture(timeline)}
        stageLabel="智能剪辑"
        timeline={timeline}
        selection={selection}
        playheadUs={32_000_000}
        disabled={false}
        onRefresh={onRefresh}
      />,
    );
    expect(within(chips).queryByText(/片段 source\.mp4/)).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("告诉 AI 想怎么改"), "只调整剩余上下文");
    await user.click(screen.getByRole("button", { name: "发送给 AI" }));
    await waitFor(() => expect(createAgentTask).toHaveBeenCalledTimes(1));
    const firstPayload = vi.mocked(createAgentTask).mock.calls[0][1];
    expect(firstPayload.context.selected_clip_ids).toEqual([]);
    expect(firstPayload.context.selected_track_id).toBe("video-v1");
    expect(firstPayload.context.playhead_us).toBe(32_000_000);
    expect(firstPayload.context.timeline_revision).toBe(3);
    expect(firstPayload.context.active_stage).toBe("editing");
    expect(firstPayload.expected_revision).toBe(4);
    expect(JSON.stringify(firstPayload)).not.toContain("clip-video");

    // Removing track and playhead chips removes them from later requests as well.
    await user.click(screen.getByRole("button", { name: "移除上下文：轨道 视频 V1" }));
    await user.click(screen.getByRole("button", { name: "移除上下文：播放位置" }));
    await user.type(screen.getByLabelText("告诉 AI 想怎么改"), "全部移除后请求");
    await user.click(screen.getByRole("button", { name: "发送给 AI" }));
    await waitFor(() => expect(createAgentTask).toHaveBeenCalledTimes(2));
    const secondPayload = vi.mocked(createAgentTask).mock.calls[1][1];
    expect(secondPayload.context.selected_track_id).toBeNull();
    expect(secondPayload.context.playhead_us).toBe(0);
    expect(JSON.stringify(secondPayload)).not.toContain("video-v1");
    expect(JSON.stringify(secondPayload)).not.toContain("32000000");
    expect(JSON.stringify(secondPayload)).not.toContain("clip-video");
    expect(onRefresh).toHaveBeenCalled();
  });

  it("lists protected fields and sends only checked grants with revision/job bindings", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture();
    const proposalResult = {
      status: "approval_required", proposal_id: "job-agent", job_id: "job-agent",
      timeline_id: "timeline-1", base_revision: 3, candidate_fingerprint: "f".repeat(64),
      summary: "调整音量", conflicts: [
        {
          clip_id: "clip-audio", property: "volume", old_value: 0.5, new_value: 0.2,
          old_digest: "a".repeat(64), new_digest: "b".repeat(64),
        },
        {
          clip_id: "clip-audio", property: "muted", old_value: true, new_value: false,
          old_digest: "c".repeat(64), new_digest: "d".repeat(64),
        },
      ],
    };
    const workspace = workspaceFixture(timeline, [agentJob({
      status: "waiting_approval", progress: 0.8, result: proposalResult,
    })]);
    vi.mocked(createAuthorization).mockResolvedValue({
      project: { ...project, project_revision: 5 },
      timeline: { ...timeline, revision: 4 },
      timeline_ref: { kind: "timeline", revision: 4, hash: "e".repeat(64) },
      transaction_id: "tx-1", new_revision: 4,
      authorizations: [], job: agentJob({ status: "succeeded" }), created: true,
    });
    const onRefresh = vi.fn().mockResolvedValue(workspace);
    render(
      <AgentAssistant
        workspace={workspace}
        stageLabel="智能剪辑"
        timeline={timeline}
        selection={selection}
        playheadUs={0}
        disabled={false}
        onRefresh={onRefresh}
      />,
    );
    expect(screen.getByText(/受保护的手动属性需要确认/)).toBeInTheDocument();
    expect(screen.getByText(/音量：0\.5 → 0\.2/)).toBeInTheDocument();
    expect(screen.getByText(/静音：是 → 否/)).toBeInTheDocument();
    const checkboxes = screen.getAllByRole("checkbox");
    expect(checkboxes).toHaveLength(2);
    await user.click(checkboxes[1]); // uncheck muted -> grant only volume
    await user.click(screen.getByRole("button", { name: "允许本次覆盖" }));
    await waitFor(() => expect(createAuthorization).toHaveBeenCalledTimes(1));
    const payload = vi.mocked(createAuthorization).mock.calls[0][1];
    expect(payload.timeline_id).toBe("timeline-1");
    expect(payload.expected_revision).toBe(3);
    expect(payload.job_id).toBe("job-agent");
    expect(payload.grants).toEqual([{ clip_id: "clip-audio", property: "volume" }]);
    expect(await screen.findByText(/已逐字段授权并应用整批编辑/)).toBeInTheDocument();
    expect(onRefresh).toHaveBeenCalled();
  });

  it("surfaces authorization scope errors, running cancellation and stale conflict states", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture();
    const conflictWorkspace = workspaceFixture(timeline, [agentJob({
      status: "waiting_approval", progress: 0.8, result: {
        status: "approval_required", job_id: "job-agent", timeline_id: "timeline-1",
        base_revision: 3, conflicts: [{
          clip_id: "clip-audio", property: "volume", old_value: 0.5, new_value: 0.2,
          old_digest: "a".repeat(64), new_digest: "b".repeat(64),
        }],
      },
    })]);
    vi.mocked(createAuthorization).mockRejectedValue(new ApiError("授权必须逐项且仅列明提案涉及的受保护字段", {
      status: 409, code: "authorization_scope_mismatch", retryable: false, traceId: "t", currentRevision: 3,
    }));
    const onRefresh = vi.fn().mockResolvedValue(conflictWorkspace);
    const { rerender } = render(
      <AgentAssistant
        workspace={conflictWorkspace} stageLabel="智能剪辑" timeline={timeline}
        selection={selection} playheadUs={0} disabled={false} onRefresh={onRefresh}
      />,
    );
    await user.click(screen.getByRole("button", { name: "允许本次覆盖" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("授权必须逐项且仅列明");
    // Running state shows cancel and leaves manual editing independent (no busy lock).
    const runningWorkspace = workspaceFixture(timeline, [agentJob({ status: "running", progress: 0.3 })]);
    vi.mocked(cancelJob).mockResolvedValue(agentJob({ status: "running", cancel_requested: true }));
    rerender(
      <AgentAssistant
        workspace={runningWorkspace} stageLabel="智能剪辑" timeline={timeline}
        selection={selection} playheadUs={0} disabled={false} onRefresh={vi.fn().mockResolvedValue(runningWorkspace)}
      />,
    );
    expect(screen.getByText(/不会冻结手动编辑/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("告诉 AI 想怎么改"), "新一轮请求");
    expect(screen.getByRole("button", { name: "发送给 AI" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "取消 AI 任务" }));
    await waitFor(() => expect(cancelJob).toHaveBeenCalledWith("p1", "job-agent"));
    // Late Agent conflict and invalidated proposal are explained clearly.
    const failedWorkspace = workspaceFixture(timeline, [agentJob({
      status: "failed", error_code: "revision_conflict", error_message: "Timeline已在Agent运行期间更新",
    })]);
    rerender(
      <AgentAssistant
        workspace={failedWorkspace} stageLabel="智能剪辑" timeline={timeline}
        selection={selection} playheadUs={0} disabled={false} onRefresh={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("迟到结果未覆盖");
    const staleWorkspace = workspaceFixture(timeline, [agentJob({
      status: "cancelled", error_code: "proposal_stale",
    })]);
    rerender(
      <AgentAssistant
        workspace={staleWorkspace} stageLabel="智能剪辑" timeline={timeline}
        selection={selection} playheadUs={0} disabled={false} onRefresh={vi.fn()}
      />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("旧提案已失效");
  });
});
