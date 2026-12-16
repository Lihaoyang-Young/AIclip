import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { WorkspacePage } from "./WorkspacePage";
import {
  createAgentTask,
  getMe,
  getProject,
  getTimeline,
  getTimelineHistory,
  getWorkspace,
  listAssets,
  updateProject,
  type Asset,
  type Job,
  type Project,
  type Workspace,
} from "../api/client";
import type {
  Timeline,
  TimelineClip,
  TimelineEnvelope,
  TimelineHistoryResponse,
  TimelineTrack,
} from "../api/contracts";
import type { MetaState } from "../useAppMeta";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    getMe: vi.fn(),
    getProject: vi.fn(),
    getWorkspace: vi.fn(),
    getTimeline: vi.fn(),
    getTimelineHistory: vi.fn(),
    editTimeline: vi.fn(),
    createTimelineExport: vi.fn(),
    updateProject: vi.fn(),
    listAssets: vi.fn(),
    createAgentTask: vi.fn(),
    createAuthorization: vi.fn(),
    cancelJob: vi.fn(),
    retryJob: vi.fn(),
  };
});

const NOW = "2026-12-16T00:00:00Z";
const META: MetaState & { retry: () => void } = {
  status: "ready",
  data: {
    app_name: "AIclip", version: "3.0.0-du05", phase: "phase3", du: "DU-05",
    release_stage: "skeleton",
    baseline_commit: "7bdbd350568eac7f90bbe74253e5bc8818bc9aea",
    build_commit: "du05-unit-test",
    stages: [
      { key: "planning", label: "拍摄规划", status: "planned" },
      { key: "assets", label: "素材准备", status: "planned" },
      { key: "editing", label: "智能剪辑", status: "planned" },
      { key: "delivery", label: "成片交付", status: "planned" },
    ],
  },
  error: null,
  retry: vi.fn(),
};

function projectFixture(revision: number): Project {
  return {
    project_id: "p1", name: "项目一人机", start_mode: "assets", status: "active",
    active_stage: "editing", project_revision: revision, schema_version: 1,
    created_at: NOW, updated_at: NOW,
  };
}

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

function clip(id: string, duration: number): TimelineClip {
  return {
    id, asset_id: "a1", track_id: "video-v1", source_in: 0, source_out: duration,
    timeline_start: 0, duration_us: duration, playback_rate: { num: 1, den: 1 },
    linked_group_id: null, text: null, locked: false, muted: false, loop: false, volume: 1,
    protected_properties: [], effects: [], reason: "", source: null, provenance: "user",
  };
}

function track(id: string, role: TimelineTrack["role"], clips: TimelineClip[] = []): TimelineTrack {
  return {
    id, role, kind: role === "video" ? "video" : role === "subtitle" ? "subtitle" : "audio",
    name: { video: "视频 V1", original: "原声 A1", music: "音乐 M1", subtitle: "字幕 S1" }[role],
    z_order: 0, clips,
  };
}

function timelineFixture(revision: number, duration: number): Timeline {
  return {
    schema_version: 1, id: "timeline-1", project_id: "p1", revision, timebase: 1_000_000,
    fps: { num: 30, den: 1 }, canvas: { width: 1280, height: 720 }, audio_sample_rate: 48000,
    tracks: [
      track("video-v1", "video", [clip("c1", duration)]),
      track("audio-original", "original"), track("audio-music", "music"), track("subtitle-s1", "subtitle"),
    ],
    transitions: [], duration_us: duration, metadata: {},
  };
}

function historyFixture(revision: number, canUndo = false): TimelineHistoryResponse {
  return {
    timeline_id: "timeline-1", revision, can_undo: canUndo, can_redo: false,
    undo_stack: canUndo ? [{
      transaction_id: "tx-1", kind: "manual", actor_id: "user:u1", summary: "已裁切",
      commands: ["trim_clip"], revision_before: revision - 1, revision_after: revision, created_at: NOW,
    }] : [],
    redo_stack: [], transactions: [],
  };
}

function agentJob(overrides: Partial<Job> = {}): Job {
  return {
    job_id: "job-agent", project_id: "p1", type: "agent_edit", status: "running",
    input_revision: 2, input_hash: "b".repeat(64), attempt: 1, progress: 0.4,
    cancel_requested: false, result: null, error_code: null, error_message: null,
    retry_of_job_id: null, created_at: NOW, updated_at: NOW, finished_at: null,
    ...overrides,
  };
}

function workspaceFixture(project: Project, timeline: Timeline, jobs: Job[] = []): Workspace {
  return {
    project, assets: [video], jobs, artifacts: [], workflow_mode: "collaborative",
    workflow_stage: "assess", pending_milestone: null, goal: "", target_duration_us: null,
    prompt: null, render_options: { subtitles: false, keep_original: true, fade: false },
    conversation: [], creation_plan: null, edit_plan: null, creation_plan_ref: null, edit_plan_ref: null,
    timeline, timeline_ref: null, last_success_artifact_id: null,
  };
}

function renderWorkspace() {
  return render(
    <MemoryRouter initialEntries={["/projects/p1/workspace/editing"]}>
      <AuthProvider>
        <Routes>
          <Route path="/projects/:projectId/workspace/:stageId" element={<WorkspacePage meta={META} />} />
        </Routes>
      </AuthProvider>
    </MemoryRouter>,
  );
}

type Deferred<T> = { promise: Promise<T>; resolve: (value: T) => void; reject: (reason?: unknown) => void };
function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((onResolve, onReject) => { resolve = onResolve; reject = onReject; });
  return { promise, resolve, reject };
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(getMe).mockResolvedValue({
    user: { user_id: "user-1", username: "creator" }, expires_at: "2026-12-20T10:00:00Z",
  });
  vi.mocked(updateProject).mockRejectedValue(new Error("unexpected updateProject"));
  vi.mocked(getTimelineHistory).mockResolvedValue(historyFixture(2, true));
});

describe("DU-05 WorkspacePage chips, Agent context removal and stale response fencing", () => {
  it("wires clip selection and playhead into removable chips and sends removed clip out of context", async () => {
    const user = userEvent.setup();
    const project = projectFixture(2);
    const timeline = timelineFixture(3, 2_000_000);
    const ws = workspaceFixture(project, timeline);
    vi.mocked(getProject).mockResolvedValue(project);
    vi.mocked(listAssets).mockResolvedValue([video]);
    vi.mocked(getWorkspace).mockResolvedValue(ws);
    vi.mocked(getTimeline).mockResolvedValue({
      timeline, project_revision: 2, migrated: false, history: historyFixture(3, true),
    } satisfies TimelineEnvelope);
    vi.mocked(createAgentTask).mockResolvedValue({
      job: agentJob(), project, created: true,
    });
    renderWorkspace();
    await user.click(await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    const assistant = screen.getByRole("complementary", { name: "AI 剪辑助手" });
    expect(within(assistant).getByText("项目 项目一人机")).toBeInTheDocument();
    expect(within(assistant).getByText("阶段 智能剪辑")).toBeInTheDocument();
    expect(within(assistant).getByText("Timeline revision 3")).toBeInTheDocument();
    expect(await within(assistant).findByText(/片段 source\.mp4/)).toBeInTheDocument();
    expect(within(assistant).getByText(/轨道 视频 V1/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("时间轴播放位置"), { target: { value: "500000" } });
    expect(await within(assistant).findByText(/播放位置 00:00\.500/)).toBeInTheDocument();
    await user.click(within(assistant).getByRole("button", { name: "移除上下文：片段 source.mp4" }));
    expect(within(assistant).queryByText(/片段 source\.mp4/)).not.toBeInTheDocument();
    await user.type(within(assistant).getByLabelText("告诉 AI 想怎么改"), "这里只改剩余上下文");
    await user.click(within(assistant).getByRole("button", { name: "发送给 AI" }));
    await waitFor(() => expect(createAgentTask).toHaveBeenCalledTimes(1));
    const payload = vi.mocked(createAgentTask).mock.calls[0][1];
    expect(payload.context.active_stage).toBe("editing");
    expect(payload.context.timeline_revision).toBe(3);
    expect(payload.context.selected_clip_ids).toEqual([]);
    expect(payload.context.selected_track_id).toBe("video-v1");
    expect(payload.context.playhead_us).toBe(500_000);
    expect(payload.expected_revision).toBe(2);
    expect(JSON.stringify(payload)).not.toContain('"selected_clip_ids":["c1"]');
  });

  it("does not let a delayed stale poll roll back a newer Agent revision in preview or editor", async () => {
    const p1 = projectFixture(2);
    const p1New = projectFixture(3);
    const timeline1 = timelineFixture(1, 2_000_000);
    const timeline2 = timelineFixture(2, 500_000);
    const ws1 = workspaceFixture(p1, timeline1, [agentJob()]);
    const ws2 = workspaceFixture(p1New, timeline2, [agentJob({
      status: "succeeded", progress: 1,
      result: { status: "applied", new_revision: 2, summary: "Agent裁切" },
    })]);
    const newerPoll = deferred<Workspace>();
    const stalePoll = deferred<Workspace>();
    let calls = 0;
    vi.mocked(getProject).mockResolvedValue(p1);
    vi.mocked(listAssets).mockResolvedValue([video]);
    vi.mocked(getTimeline).mockResolvedValue({
      timeline: timeline1, project_revision: 2, migrated: false, history: historyFixture(1, false),
    });
    vi.mocked(getTimelineHistory).mockResolvedValue(historyFixture(2, true));
    vi.mocked(getWorkspace).mockImplementation(() => {
      calls += 1;
      if (calls === 1) return Promise.resolve(ws1);
      if (calls === 2) return newerPoll.promise;
      if (calls === 3) return stalePoll.promise;
      return new Promise<Workspace>(() => undefined);
    });
    renderWorkspace();
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    await waitFor(() => expect(calls).toBeGreaterThanOrEqual(3), { timeout: 3_500 });
    newerPoll.resolve(ws2);
    await waitFor(() => expect(document.querySelector(".preview-mode")).toHaveTextContent("Timeline revision 2"));
    expect(document.querySelector(".preview-revision")).toHaveTextContent("Timeline revision 2");
    await waitFor(() => expect(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ })).toHaveTextContent("0.500s"));
    stalePoll.resolve(ws1);
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    await new Promise((resolve) => setTimeout(resolve, 40));
    expect(document.querySelector(".preview-mode")).toHaveTextContent("Timeline revision 2");
    expect(document.querySelector(".preview-revision")).toHaveTextContent("Timeline revision 2");
    expect(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ })).toHaveTextContent("0.500s");
    expect(document.querySelector(".save-state")).toHaveTextContent("revision 3");
  });

  it("keeps manual timeline editing enabled while an Agent job is running", async () => {
    const user = userEvent.setup();
    const project = projectFixture(2);
    const timeline = timelineFixture(1, 2_000_000);
    const ws = workspaceFixture(project, timeline, [agentJob({ status: "running", progress: 0.4 })]);
    vi.mocked(getProject).mockResolvedValue(project);
    vi.mocked(listAssets).mockResolvedValue([video]);
    vi.mocked(getWorkspace).mockResolvedValue(ws);
    vi.mocked(getTimeline).mockResolvedValue({
      timeline, project_revision: 2, migrated: false, history: historyFixture(1, true),
    });
    renderWorkspace();
    await user.click(await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    expect(await screen.findByText(/不会冻结手动编辑/)).toBeInTheDocument();
    expect(screen.getByLabelText("到（秒）")).toBeEnabled();
    expect(screen.getByRole("button", { name: "保存裁切" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "撤销" })).toBeEnabled();
    await user.selectOptions(screen.getByLabelText("选择素材"), "a1");
    expect(screen.getByRole("button", { name: "加入时间轴" })).toBeEnabled();
  });
});
