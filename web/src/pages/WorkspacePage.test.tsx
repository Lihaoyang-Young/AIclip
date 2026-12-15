import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../auth/AuthContext";
import { WorkspacePage } from "./WorkspacePage";
import {
  createTimelineExport,
  editTimeline,
  getMe,
  getProject,
  getTimeline,
  getWorkspace,
  listAssets,
  updateProject,
  type Asset,
  type Job,
  type Project,
  type Workspace,
} from "../api/client";
import type { Timeline, TimelineClip, TimelineCommandResponse, TimelineTrack } from "../api/contracts";
import type { MetaState } from "../useAppMeta";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    getMe: vi.fn(),
    getProject: vi.fn(),
    getWorkspace: vi.fn(),
    getTimeline: vi.fn(),
    editTimeline: vi.fn(),
    createTimelineExport: vi.fn(),
    updateProject: vi.fn(),
    listAssets: vi.fn(),
  };
});

const NOW = "2026-12-15T00:00:00Z";
const META: MetaState & { retry: () => void } = {
  status: "ready",
  data: {
    app_name: "AIclip",
    version: "3.0.0-du04",
    phase: "phase3",
    du: "DU-04",
    release_stage: "skeleton",
    baseline_commit: "7bdbd350568eac7f90bbe74253e5bc8818bc9aea",
    build_commit: "stale-response-test",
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

function projectFixture(id: string, name: string, revision: number): Project {
  return {
    project_id: id, name, start_mode: "assets", status: "active", active_stage: "editing",
    project_revision: revision, schema_version: 1, created_at: NOW, updated_at: NOW,
  };
}

function assetFixture(projectId: string, assetId: string, displayName: string): Asset {
  return {
    asset_id: assetId, project_id: projectId, media_type: "video", origin: "upload", display_name: displayName,
    content_hash: "a".repeat(64), size_bytes: 1000, mime_type: "video/mp4",
    probe: {
      video_start_us: 0, video_end_us: 2_000_000, container_duration_us: 2_000_000, has_audio: true,
      video_stream_index: 0, audio_stream_index: 1, video_codec: "h264", audio_codec: "aac",
      width: 320, height: 180, pix_fmt: "yuv420p", frame_rate: "30/1", audio_sample_rate: 48000, audio_channels: 2,
    },
    source_range: { start_us: 0, end_us: 2_000_000 }, media_url: `/media/${assetId}`, created_at: NOW,
  };
}

function clip(id: string, trackId: string, assetId: string, duration: number): TimelineClip {
  return {
    id, asset_id: assetId, track_id: trackId, source_in: 0, source_out: duration,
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

function timelineFixture(projectId: string, revision: number, assetId: string, sourceOut: number, clipId: string): Timeline {
  const duration = sourceOut;
  const clipWithDuration: TimelineClip = { ...clip(clipId, "video-v1", assetId, duration), source_out: sourceOut, duration_us: duration };
  return {
    schema_version: 1, id: "timeline-1", project_id: projectId, revision, timebase: 1_000_000,
    fps: { num: 30, den: 1 }, canvas: { width: 1280, height: 720 }, audio_sample_rate: 48000,
    tracks: [
      track("video-v1", "video", [clipWithDuration]),
      track("audio-original", "original"), track("audio-music", "music"), track("subtitle-s1", "subtitle"),
    ],
    transitions: [], duration_us: duration, metadata: {},
  };
}

function workspaceFixture(project: Project, timeline: Timeline, assets: Asset[], jobs: Job[] = []): Workspace {
  return {
    project, assets, jobs, artifacts: [], workflow_mode: "collaborative", workflow_stage: "assess",
    pending_milestone: null, goal: "", target_duration_us: null, prompt: null,
    render_options: { subtitles: false, keep_original: true, fade: false },
    conversation: [], creation_plan: null, edit_plan: null, creation_plan_ref: null, edit_plan_ref: null,
    timeline, timeline_ref: null, last_success_artifact_id: null,
  };
}

function runningJob(projectId: string): Job {
  return {
    job_id: "job-running", project_id: projectId, type: "selection", status: "running", input_revision: 2,
    input_hash: "c".repeat(64), attempt: 1, progress: 0.5, cancel_requested: false, result: null,
    error_code: null, error_message: null, retry_of_job_id: null, created_at: NOW, updated_at: NOW, finished_at: null,
  };
}

type Deferred<T> = { promise: Promise<T>; resolve: (value: T) => void; reject: (reason?: unknown) => void };

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((onResolve, onReject) => { resolve = onResolve; reject = onReject; });
  return { promise, resolve, reject };
}

function WorkspaceHarness() {
  const navigate = useNavigate();
  return (
    <>
      <button type="button" onClick={() => navigate("/projects/p2/workspace/editing")}>go-p2</button>
      <Routes>
        <Route path="/projects/:projectId/workspace/:stageId" element={<WorkspacePage meta={META} />} />
        <Route path="*" element={<div>route-fallback</div>} />
      </Routes>
    </>
  );
}

function renderWorkspace() {
  return render(
    <MemoryRouter initialEntries={["/projects/p1/workspace/editing"]}>
      <AuthProvider>
        <WorkspaceHarness />
      </AuthProvider>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(getMe).mockResolvedValue({ user: { user_id: "user-1", username: "creator" }, expires_at: "2026-12-20T10:00:00Z" });
  vi.mocked(updateProject).mockRejectedValue(new Error("unexpected updateProject in test"));
  vi.mocked(createTimelineExport).mockRejectedValue(new Error("unexpected createTimelineExport in test"));
});

describe("DU-04 WorkspacePage stale response fencing", () => {
  it("does not let a delayed Load Latest workspace GET overwrite a newer saved edit", async () => {
    const user = userEvent.setup();
    const p1 = projectFixture("p1", "项目一", 2);
    const p1New = projectFixture("p1", "项目一", 3);
    const video = assetFixture("p1", "a1", "source.mp4");
    const timeline1 = timelineFixture("p1", 1, "a1", 2_000_000, "c1");
    const timeline2 = timelineFixture("p1", 2, "a1", 500_000, "c1");
    const ws1 = workspaceFixture(p1, timeline1, [video]);
    const ws2 = workspaceFixture(p1New, timeline2, [video]);
    const staleReload = deferred<Workspace>();
    const laterRecovery = deferred<Workspace>();
    let phase: "initial" | "stale" | "new" = "initial";
    let newCalls = 0;
    vi.mocked(getProject).mockResolvedValue(p1);
    vi.mocked(listAssets).mockResolvedValue([video]);
    vi.mocked(getTimeline).mockResolvedValue({ timeline: timeline1, project_revision: 2, migrated: false });
    vi.mocked(editTimeline).mockResolvedValue({
      transaction_id: "tx-1", timeline_id: timeline1.id, new_revision: 2, project_revision: 3,
      changes: [{ command: "trim_clip", clip_ids: ["c1"], summary: "已裁切当前轨" }], notices: [], timeline: timeline2,
    } satisfies TimelineCommandResponse);
    vi.mocked(getWorkspace).mockImplementation(() => {
      if (phase === "initial") return Promise.resolve(ws1);
      if (phase === "stale") {
        phase = "new";
        return staleReload.promise;
      }
      newCalls += 1;
      if (newCalls <= 2) return Promise.resolve(ws2);
      return laterRecovery.promise;
    });
    renderWorkspace();
    await user.click(await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    expect(document.querySelector(".preview-mode")).toHaveTextContent("Timeline revision 1");

    phase = "stale";
    await user.click(screen.getByRole("button", { name: /载入最新/ }));
    await waitFor(() => expect(phase).toBe("new"));
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    await user.click(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    const end = screen.getByLabelText("到（秒）");
    await user.clear(end);
    await user.type(end, "0.5");
    await user.click(screen.getByRole("button", { name: "保存裁切" }));
    await waitFor(() => expect(newCalls).toBeGreaterThanOrEqual(2));
    await waitFor(() => {
      expect(document.querySelector(".preview-mode")).toHaveTextContent("Timeline revision 2");
      expect(document.querySelector(".save-state")).toHaveTextContent("revision 3");
    });
    expect(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ })).toHaveTextContent("0.500s");

    await act(async () => {
      staleReload.resolve(ws1);
      await Promise.resolve();
    });
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(document.querySelector(".preview-mode")).toHaveTextContent("Timeline revision 2");
    expect(document.querySelector(".preview-revision")).toHaveTextContent("Timeline revision 2");
    expect(document.querySelector(".save-state")).toHaveTextContent("revision 3");
    expect(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ })).toHaveTextContent("0.500s");
    expect(newCalls).toBe(2);
  });

  it("ignores delayed success and error responses from a previous project after navigating", async () => {
    const user = userEvent.setup();
    const p1 = projectFixture("p1", "项目一", 2);
    const p2 = projectFixture("p2", "项目二", 7);
    const video1 = assetFixture("p1", "a1", "source.mp4");
    const video2 = assetFixture("p2", "a2", "p2-source.mp4");
    const timeline1 = timelineFixture("p1", 1, "a1", 2_000_000, "c1");
    const timeline2 = timelineFixture("p2", 5, "a2", 2_000_000, "c9");
    const ws1 = workspaceFixture(p1, timeline1, [video1]);
    const ws2 = workspaceFixture(p2, timeline2, [video2]);
    const staleSuccess = deferred<Workspace>();
    const staleError = deferred<Workspace>();
    const recovery = deferred<Workspace>();
    let p1Phase: "initial" | "stale" = "initial";
    let p1StaleCalls = 0;
    let p2Calls = 0;
    vi.mocked(getProject).mockImplementation(async (projectId) => projectId === "p2" ? p2 : p1);
    vi.mocked(listAssets).mockImplementation(async (projectId) => projectId === "p2" ? [video2] : [video1]);
    vi.mocked(getTimeline).mockImplementation(async (projectId) => projectId === "p2"
      ? { timeline: timeline2, project_revision: 7, migrated: false }
      : { timeline: timeline1, project_revision: 2, migrated: false });
    vi.mocked(getWorkspace).mockImplementation((projectId) => {
      if (projectId === "p2") {
        p2Calls += 1;
        if (p2Calls <= 3) return Promise.resolve(ws2);
        return recovery.promise;
      }
      if (p1Phase === "initial") return Promise.resolve(ws1);
      p1StaleCalls += 1;
      return p1StaleCalls === 1 ? staleSuccess.promise : staleError.promise;
    });
    renderWorkspace();
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    p1Phase = "stale";
    await user.click(screen.getByRole("button", { name: /载入最新/ }));
    await waitFor(() => expect(p1StaleCalls).toBe(1));
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    await user.click(screen.getByRole("button", { name: /载入最新/ }));
    await waitFor(() => expect(p1StaleCalls).toBe(2));

    await user.click(screen.getByRole("button", { name: "go-p2" }));
    expect(await screen.findByText("项目二")).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector(".preview-mode")).toHaveTextContent("Timeline revision 5"));
    expect(document.querySelector(".save-state")).toHaveTextContent("revision 7");
    expect(document.querySelector(".preview-revision")).toHaveTextContent("Timeline revision 5");
    const p2CallsBeforeStale = p2Calls;

    await act(async () => {
      staleSuccess.resolve(ws1);
      staleError.reject(new Error("项目一旧请求失败"));
      await Promise.resolve();
      await Promise.resolve();
    });
    await new Promise((resolve) => setTimeout(resolve, 30));
    expect(screen.getByText("项目二")).toBeInTheDocument();
    expect(document.querySelector(".preview-mode")).toHaveTextContent("Timeline revision 5");
    expect(document.querySelector(".preview-revision")).toHaveTextContent("Timeline revision 5");
    expect(document.querySelector(".save-state")).toHaveTextContent("revision 7");
    expect(document.querySelector(".workflow-load-error")).toBeNull();
    expect(p2Calls).toBe(p2CallsBeforeStale);
  });

  it("does not let an older delayed poll response overwrite a newer poll response", async () => {
    const p1 = projectFixture("p1", "项目一", 2);
    const p1New = projectFixture("p1", "项目一", 3);
    const video = assetFixture("p1", "a1", "source.mp4");
    const timeline1 = timelineFixture("p1", 1, "a1", 2_000_000, "c1");
    const timeline2 = timelineFixture("p1", 2, "a1", 500_000, "c1");
    const ws1 = workspaceFixture(p1, timeline1, [video], [runningJob("p1")]);
    const ws2 = workspaceFixture(p1New, timeline2, [video], [runningJob("p1")]);
    const stalePoll = deferred<Workspace>();
    const newerPoll = deferred<Workspace>();
    let calls = 0;
    vi.mocked(getProject).mockResolvedValue(p1);
    vi.mocked(listAssets).mockResolvedValue([video]);
    vi.mocked(getTimeline).mockResolvedValue({ timeline: timeline1, project_revision: 2, migrated: false });
    vi.mocked(getWorkspace).mockImplementation(() => {
      calls += 1;
      if (calls === 1) return Promise.resolve(ws1);
      if (calls === 2) return stalePoll.promise;
      if (calls === 3) return Promise.resolve(ws1);
      if (calls === 4) return newerPoll.promise;
      return new Promise<Workspace>(() => undefined);
    });
    renderWorkspace();
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    await waitFor(() => expect(calls).toBeGreaterThanOrEqual(3));
    await waitFor(() => expect(calls).toBeGreaterThanOrEqual(4), { timeout: 2_500 });

    newerPoll.resolve(ws2);
    stalePoll.resolve(ws1);
    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(document.querySelector(".preview-mode")).toHaveTextContent("Timeline revision 2");
    expect(document.querySelector(".preview-revision")).toHaveTextContent("Timeline revision 2");
    expect(document.querySelector(".save-state")).toHaveTextContent("revision 3");
  });
});
