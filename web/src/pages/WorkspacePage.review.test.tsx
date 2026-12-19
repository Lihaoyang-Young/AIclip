import { act, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { WorkspacePage } from "./WorkspacePage";
import {
  getMe,
  getGeneration,
  getGenerationProviders,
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
    getGeneration: vi.fn(),
    getGenerationProviders: vi.fn(),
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
    build_commit: "du05-review-test",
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

function historyFixture(revision: number): TimelineHistoryResponse {
  return {
    timeline_id: "timeline-1", revision, can_undo: true, can_redo: false,
    undo_stack: [{
      transaction_id: "tx-1", kind: "agent", actor_id: "agent:job:j1", summary: "Agent裁切",
      commands: ["trim_clip"], revision_before: revision - 1, revision_after: revision, created_at: NOW,
    }],
    redo_stack: [], transactions: [],
  };
}

function agentJob(overrides: Partial<Job> = {}): Job {
  return {
    job_id: "job-agent", project_id: "p1", type: "agent_edit", status: "succeeded",
    input_revision: 2, input_hash: "b".repeat(64), attempt: 1, progress: 1,
    cancel_requested: false,
    result: { status: "applied", new_revision: 3, summary: "Agent裁切" },
    error_code: null, error_message: null, retry_of_job_id: null,
    created_at: NOW, updated_at: NOW, finished_at: NOW, ...overrides,
  };
}

function workspaceFixture(project: Project, timeline: Timeline, jobs: Job[]): Workspace {
  return {
    project, assets: [video], jobs, artifacts: [], workflow_mode: "collaborative",
    workflow_stage: "assess", pending_milestone: null, goal: "", target_duration_us: null,
    prompt: null, render_options: { subtitles: false, keep_original: true, fade: false },
    conversation: [], creation_plan: null, edit_plan: null, creation_plan_ref: null, edit_plan_ref: null,
    timeline, timeline_ref: { kind: "timeline", revision: timeline.revision, hash: "c".repeat(64) },
    last_success_artifact_id: null,
  };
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
  vi.mocked(getGeneration).mockResolvedValue({
    policy: { enabled: false, allowed_purposes: [] }, requests: [],
    usage: { uploaded_duration_us: 0, generated_duration_us: 0, adopted_generated_duration_us: 0,
      timeline_duration_us: 0, generated_assets: 0, adopted_generated_clips: 0,
      actual_cost: null, cost_status: "unknown" },
  });
  vi.mocked(getGenerationProviders).mockResolvedValue({ providers: [{
    provider: "dashscope", model: "wan2.6-t2v", configured: false, modes: ["text_to_video"],
    min_duration_us: 2_000_000, max_duration_us: 15_000_000, sizes: ["1280*720"],
    async_submit: true, query: true, cancel: false, reference_transport: "not_required", notes: [],
  }] });
  vi.mocked(getTimelineHistory).mockResolvedValue(historyFixture(3));
});

describe("DU-05 R1 review fix E7: terminal Agent result revision resync guard", () => {
  it("rejects an inconsistent workspace snapshot and immediately resyncs instead of stopping on stale IR", async () => {
    const p1 = projectFixture(7);
    const timelineOld = timelineFixture(2, 2_000_000);
    const timelineNew = timelineFixture(3, 500_000);
    const badWorkspace = workspaceFixture(p1, timelineOld, [agentJob()]);
    const goodWorkspace = workspaceFixture(p1, timelineNew, [agentJob()]);
    const goodDeferred = deferred<Workspace>();
    let calls = 0;
    vi.mocked(getProject).mockResolvedValue(p1);
    vi.mocked(listAssets).mockResolvedValue([video]);
    vi.mocked(getTimeline).mockResolvedValue({
      timeline: timelineOld, project_revision: 6, migrated: false,
    } satisfies TimelineEnvelope);
    vi.mocked(getTimelineHistory).mockResolvedValue(historyFixture(3));
    vi.mocked(getWorkspace).mockImplementation(() => {
      calls += 1;
      if (calls === 1) return Promise.resolve(badWorkspace);
      if (calls === 2) return goodDeferred.promise;
      return Promise.resolve(goodWorkspace);
    });
    render(
      <MemoryRouter initialEntries={["/projects/p1/workspace/editing"]}>
        <AuthProvider>
          <Routes>
            <Route path="/projects/:projectId/workspace/:stageId" element={<WorkspacePage meta={META} />} />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );
    // The inconsistent terminal snapshot (timeline rev2 + job applied new_revision3)
    // must not be applied silently; an immediate bounded resync starts even though no job is running.
    expect(await screen.findByRole("alert")).toHaveTextContent(/未同步|拒绝陈旧快照|重新同步/);
    await waitFor(() => expect(calls).toBeGreaterThanOrEqual(2), { timeout: 1_500 });
    expect(calls).toBe(2);
    // The stale snapshot was not applied into the preview/editor while resync is pending.
    expect(document.querySelector(".preview-mode")).toHaveTextContent("预览区域 · 暂无内容");
    expect(document.querySelector(".preview-mode")).not.toHaveTextContent("Timeline revision 2");
    expect(document.querySelector(".timeline-editor")).toBeNull();
    expect(document.querySelector(".timeline-toolbar")).not.toHaveTextContent("Timeline revision");
    await act(async () => {
      goodDeferred.resolve(goodWorkspace);
      await Promise.resolve();
    });
    await waitFor(() => expect(document.querySelector(".preview-mode")).toHaveTextContent("Timeline revision 3"));
    expect(document.querySelector(".preview-revision")).toHaveTextContent("Timeline revision 3");
    await waitFor(() => expect(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ })).toHaveTextContent("0.500s"));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(calls).toBeGreaterThanOrEqual(2);
  });
});
