import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TimelineEditor } from "./TimelineEditor";
import {
  ApiError,
  createTimelineExport,
  editTimeline,
  getTimeline,
  getTimelineHistory,
  type Asset,
  type Project,
  type Workspace,
} from "../api/client";
import type {
  Timeline,
  TimelineClip,
  TimelineCommandResponse,
  TimelineEnvelope,
  TimelineHistoryResponse,
  TimelineTrack,
} from "../api/contracts";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    getTimeline: vi.fn(),
    getTimelineHistory: vi.fn(),
    editTimeline: vi.fn(),
    createTimelineExport: vi.fn(),
    recoverTimelineSubtitles: vi.fn(),
  };
});

const NOW = "2026-12-16T00:00:00Z";
const project: Project = {
  project_id: "p1", name: "Timeline", start_mode: "assets", status: "active",
  active_stage: "editing", project_revision: 2, schema_version: 1, created_at: NOW, updated_at: NOW,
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

function clip(id: string, duration = 2_000_000): TimelineClip {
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

function timelineFixture(revision = 1, sourceOut = 2_000_000): Timeline {
  return {
    schema_version: 1, id: "timeline-1", project_id: "p1", revision, timebase: 1_000_000,
    fps: { num: 30, den: 1 }, canvas: { width: 1280, height: 720 }, audio_sample_rate: 48000,
    tracks: [
      track("video-v1", "video", [clip("c1", sourceOut)]),
      track("audio-original", "original"), track("audio-music", "music"), track("subtitle-s1", "subtitle"),
    ],
    transitions: [], duration_us: sourceOut, metadata: {},
  };
}

function historyFixture(revision = 1, canUndo = false, canRedo = false): TimelineHistoryResponse {
  return {
    timeline_id: "timeline-1", revision, can_undo: canUndo, can_redo: canRedo,
    undo_stack: canUndo ? [{
      transaction_id: "tx-prev", kind: "manual", actor_id: "user:u1", summary: "已裁切",
      commands: ["trim_clip"], revision_before: revision - 1, revision_after: revision, created_at: NOW,
    }] : [],
    redo_stack: canRedo ? [{
      transaction_id: "tx-redo", kind: "agent", actor_id: "agent:job:j1", summary: "Agent整批",
      commands: ["trim_clip"], revision_before: revision - 1, revision_after: revision, created_at: NOW,
    }] : [],
    transactions: [],
  };
}

function workspaceFixture(timeline: Timeline): Workspace {
  return {
    project, assets: [video], jobs: [], artifacts: [], workflow_mode: "collaborative",
    workflow_stage: "assess", pending_milestone: null, goal: "", target_duration_us: null,
    prompt: null, render_options: { subtitles: false, keep_original: true, fade: false },
    conversation: [], creation_plan: null, edit_plan: null, creation_plan_ref: null, edit_plan_ref: null,
    timeline, timeline_ref: null, last_success_artifact_id: null,
  };
}

function commandResponse(timeline: Timeline, history: TimelineHistoryResponse, tx = "tx-new"): TimelineCommandResponse {
  return {
    transaction_id: tx, timeline_id: timeline.id, new_revision: timeline.revision,
    project_revision: timeline.revision + 1,
    changes: [{ command: "test", clip_ids: [], summary: "已保存" }],
    notices: [], timeline, history,
  };
}

function setup(envelope: TimelineEnvelope) {
  const workspace = workspaceFixture(envelope.timeline);
  vi.mocked(getTimeline).mockResolvedValue(envelope);
  const onRefresh = vi.fn().mockResolvedValue(workspace);
  const onBusyChange = vi.fn();
  const utils = render(
    <TimelineEditor
      workspace={workspace} disabled={false} onRefresh={onRefresh}
      onBusyChange={onBusyChange} onPreview={vi.fn()} onSelectionChange={vi.fn()}
    />,
  );
  return { ...utils, workspace, onRefresh, onBusyChange };
}

type Deferred<T> = { promise: Promise<T>; resolve: (value: T) => void; reject: (reason?: unknown) => void };
function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((onResolve, onReject) => { resolve = onResolve; reject = onReject; });
  return { promise, resolve, reject };
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getTimelineHistory).mockResolvedValue(historyFixture());
  vi.mocked(createTimelineExport).mockRejectedValue(new Error("unexpected export"));
});

describe("DU-05 TimelineEditor undo/redo and autosave draft feedback", () => {
  it("renders undo/redo availability from history and sends unified undo/redo commands with new revisions", async () => {
    const user = userEvent.setup();
    const timeline1 = timelineFixture(1, 2_000_000);
    setup({ timeline: timeline1, project_revision: 2, migrated: false, history: historyFixture(1, false, false) });
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    expect(screen.getByRole("button", { name: "撤销" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "重做" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    await user.clear(screen.getByLabelText("到（秒）"));
    await user.type(screen.getByLabelText("到（秒）"), "1");
    const timeline2 = timelineFixture(2, 1_000_000);
    vi.mocked(editTimeline).mockResolvedValueOnce(
      commandResponse(timeline2, historyFixture(2, true, false), "tx-trim"),
    );
    await user.click(screen.getByRole("button", { name: "保存裁切" }));
    await waitFor(() => expect(screen.getByText(/Timeline revision 2/)).toBeInTheDocument());
    expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      expected_revision: 1,
      commands: [{ type: "trim_clip", clip_id: "c1", source_in: 0, source_out: 1_000_000, link_mode: "linked" }],
    }));
    const undoButton = screen.getByRole("button", { name: "撤销" });
    await waitFor(() => expect(undoButton).toBeEnabled());
    expect(screen.getByRole("button", { name: "重做" })).toBeDisabled();

    const timeline3 = timelineFixture(3, 2_000_000);
    vi.mocked(editTimeline).mockResolvedValueOnce(
      commandResponse(timeline3, historyFixture(3, true, true), "tx-undo"),
    );
    await user.click(undoButton);
    await waitFor(() => expect(screen.getByText(/Timeline revision 3/)).toBeInTheDocument());
    expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      expected_revision: 2,
      commands: [{ type: "undo" }],
    }));
    await waitFor(() => expect(screen.getByRole("button", { name: "重做" })).toBeEnabled());
    expect(screen.getByRole("button", { name: /视频 V1 source\.mp4/ })).toHaveTextContent("2.000s");

    const timeline4 = timelineFixture(4, 1_000_000);
    vi.mocked(editTimeline).mockResolvedValueOnce(
      commandResponse(timeline4, historyFixture(4, true, false), "tx-redo"),
    );
    await user.click(screen.getByRole("button", { name: "重做" }));
    await waitFor(() => expect(screen.getByText(/Timeline revision 4/)).toBeInTheDocument());
    expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      expected_revision: 3,
      commands: [{ type: "redo" }],
    }));
    expect(screen.getByRole("button", { name: /视频 V1 source\.mp4/ })).toHaveTextContent("1.000s");
  });

  it("shows saving/save-failure status and keeps local drafts after network failure and 409", async () => {
    const user = userEvent.setup();
    const timeline1 = timelineFixture(1, 2_000_000);
    setup({ timeline: timeline1, project_revision: 2, migrated: false, history: historyFixture(1, false, false) });
    await user.click(await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    const end = screen.getByLabelText("到（秒）");
    await user.clear(end);
    await user.type(end, "0.75");
    const pending = deferred<TimelineCommandResponse>();
    vi.mocked(editTimeline).mockReturnValueOnce(pending.promise);
    await user.click(screen.getByRole("button", { name: "保存裁切" }));
    expect(await screen.findByText(/保存中…/)).toBeInTheDocument();
    pending.reject(new ApiError("网络中断，编辑未保存", {
      status: null, code: "network_error", retryable: true, traceId: null, currentRevision: null,
    }));
    expect(await screen.findByRole("alert")).toHaveTextContent("网络中断，编辑未保存");
    expect(end).toHaveValue(0.75); // draft preserved
    expect(screen.getByText(/保存失败，草稿保留/)).toBeInTheDocument();
    // 409 conflict also keeps the draft and asks the user to reload latest.
    vi.mocked(editTimeline).mockRejectedValueOnce(new ApiError("Timeline已在其他请求中更新", {
      status: 409, code: "revision_conflict", retryable: false, traceId: "t", currentRevision: 7,
    }));
    await user.click(screen.getByRole("button", { name: "保存裁切" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("草稿仍保留");
    expect(end).toHaveValue(0.75);
  });

  it("refreshes persisted history when workspace receives a newer Agent revision", async () => {
    const timeline1 = timelineFixture(1, 2_000_000);
    vi.mocked(getTimeline).mockResolvedValue({
      timeline: timeline1, project_revision: 2, migrated: false, history: historyFixture(1, false, false),
    });
    const { rerender } = render(
      <TimelineEditor
        workspace={workspaceFixture(timeline1)} disabled={false}
        onRefresh={vi.fn().mockResolvedValue(workspaceFixture(timeline1))}
        onBusyChange={vi.fn()} onPreview={vi.fn()} onSelectionChange={vi.fn()}
      />,
    );
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    expect(screen.getByRole("button", { name: "撤销" })).toBeDisabled();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    const end = screen.getByLabelText("到（秒）");
    await user.clear(end);
    await user.type(end, "0.75"); // local unsaved inspector draft
    const timeline2 = timelineFixture(2, 500_000);
    vi.mocked(getTimelineHistory).mockResolvedValue(historyFixture(2, true, false));
    rerender(
      <TimelineEditor
        workspace={{ ...workspaceFixture(timeline2), project: { ...project, project_revision: 3 } }}
        disabled={false}
        onRefresh={vi.fn().mockResolvedValue(workspaceFixture(timeline2))}
        onBusyChange={vi.fn()} onPreview={vi.fn()} onSelectionChange={vi.fn()}
      />,
    );
    await waitFor(() => expect(getTimelineHistory).toHaveBeenCalledWith("p1"));
    await waitFor(() => expect(screen.getByRole("button", { name: "撤销" })).toBeEnabled());
    expect(screen.getByText(/Timeline revision 2/)).toBeInTheDocument();
    // An external Agent revision update refreshes the timeline/history but does not wipe the local draft.
    expect(end).toHaveValue(0.75);
  });
});
