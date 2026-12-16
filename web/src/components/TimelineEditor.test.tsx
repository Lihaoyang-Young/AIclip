import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TimelineEditor } from "./TimelineEditor";
import {
  ApiError,
  createTimelineExport,
  editTimeline,
  getTimeline,
  recoverTimelineSubtitles,
  type Asset,
  type Project,
  type Workspace,
} from "../api/client";
import type { JobCreateResponse, Timeline, TimelineClip, TimelineCommandResponse, TimelineEnvelope, TimelineTrack } from "../api/contracts";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return {
    ...actual,
    getTimeline: vi.fn(),
    editTimeline: vi.fn(),
    createTimelineExport: vi.fn(),
    recoverTimelineSubtitles: vi.fn(),
  };
});

const NOW = "2026-12-15T00:00:00Z";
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
const music: Asset = {
  ...video, asset_id: "m1", media_type: "audio", display_name: "music.wav", mime_type: "audio/wav",
  source_range: { start_us: 0, end_us: 1_000_000 },
  probe: {
    video_start_us: null, video_end_us: null, container_duration_us: 1_000_000, has_audio: true,
    video_stream_index: null, audio_stream_index: 0, video_codec: null, audio_codec: "pcm_s16le",
    width: null, height: null, pix_fmt: null, frame_rate: null, audio_sample_rate: 44100, audio_channels: 2,
  },
};

function clip(id: string, trackId: string, start: number, duration = 2_000_000): TimelineClip {
  return {
    id, asset_id: trackId === "subtitle-s1" ? null : trackId === "audio-music" ? "m1" : "a1",
    track_id: trackId, source_in: 0, source_out: duration, timeline_start: start, duration_us: duration,
    playback_rate: { num: 1, den: 1 }, linked_group_id: null, text: null, locked: false,
    muted: false, loop: false, volume: 1, protected_properties: [], effects: [], reason: "",
    source: null, provenance: "user",
  };
}

function track(id: string, role: TimelineTrack["role"], clips: TimelineClip[] = []): TimelineTrack {
  return {
    id, role, kind: role === "video" ? "video" : role === "subtitle" ? "subtitle" : "audio",
    name: { video: "视频 V1", original: "原声 A1", music: "音乐 M1", subtitle: "字幕 S1" }[role],
    z_order: 0, clips,
  };
}

function timelineFixture(metadata: Record<string, unknown> = {}): Timeline {
  const tracks = [
    track("video-v1", "video", [clip("c1", "video-v1", 0), clip("c2", "video-v1", 2_000_000)]),
    track("audio-original", "original"), track("audio-music", "music"), track("subtitle-s1", "subtitle"),
  ];
  return {
    schema_version: 1, id: "timeline-1", project_id: "p1", revision: 1, timebase: 1_000_000,
    fps: { num: 30, den: 1 }, canvas: { width: 1280, height: 720 }, audio_sample_rate: 48000,
    tracks, transitions: [], duration_us: 4_000_000, metadata,
  };
}

function pendingTimeline(revision = 3): Timeline {
  return { ...timelineFixture({ legacy_subtitles_pending: true }), revision };
}

function recoveryResponse(created = true): JobCreateResponse {
  return {
    job: {
      job_id: "job-recovery", project_id: "p1", type: "timeline_subtitles", status: "queued",
      input_revision: 4, input_hash: "d".repeat(64), attempt: 1, progress: 0, cancel_requested: false,
      result: null, error_code: null, error_message: null, retry_of_job_id: null,
      created_at: NOW, updated_at: NOW, finished_at: null,
    },
    project: { ...project, project_revision: 4 },
    created,
  };
}

function workspaceFixture(timeline: Timeline): Workspace {
  return {
    project, assets: [video, music], jobs: [], artifacts: [], workflow_mode: "collaborative",
    workflow_stage: "assess", pending_milestone: null, goal: "", target_duration_us: null,
    prompt: null, render_options: { subtitles: false, keep_original: true, fade: false },
    conversation: [], creation_plan: null, edit_plan: null, creation_plan_ref: null, edit_plan_ref: null,
    timeline, timeline_ref: null, last_success_artifact_id: null,
  };
}

function response(timeline: Timeline): TimelineCommandResponse {
  return {
    transaction_id: "tx-1", timeline_id: timeline.id, new_revision: timeline.revision,
    project_revision: 3, changes: [{ command: "test", clip_ids: [], summary: "已保存" }],
    notices: [], timeline,
  };
}

function setup(timeline: Timeline = timelineFixture()) {
  const workspace = workspaceFixture(timeline);
  vi.mocked(getTimeline).mockResolvedValue({ timeline, project_revision: 2, migrated: false });
  const onRefresh = vi.fn().mockResolvedValue(workspace);
  const onBusyChange = vi.fn();
  const utils = render(<TimelineEditor workspace={workspace} disabled={false} onRefresh={onRefresh} onBusyChange={onBusyChange} onPreview={vi.fn()} />);
  return { timeline, workspace, onRefresh, onBusyChange, ...utils };
}

function linkedSubtitle(): TimelineClip {
  return {
    ...clip("s-linked", "subtitle-s1", 500_400, 400_000),
    asset_id: "a1", source_in: 500_400, source_out: 900_400, text: "ASR 字幕",
    linked_group_id: "group-1", provenance: "asr",
    source: { asset_id: "a1", content_hash: video.content_hash, media_type: "video" },
  };
}

type Deferred<T> = { promise: Promise<T>; resolve: (value: T) => void; reject: (reason?: unknown) => void };

function deferred<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((onResolve, onReject) => { resolve = onResolve; reject = onReject; });
  return { promise, resolve, reject };
}

beforeEach(() => vi.clearAllMocks());

describe("DU-04 TimelineEditor real command contracts", () => {
  it("adds the same Asset again without an export or reusing Clip IDs", async () => {
    const user = userEvent.setup();
    const { timeline } = setup();
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    vi.mocked(editTimeline).mockResolvedValue(response({ ...timeline, revision: 2 }));
    await user.selectOptions(screen.getByLabelText("选择素材"), "a1");
    await user.click(screen.getByRole("button", { name: "加入时间轴" }));
    expect(editTimeline).toHaveBeenCalledWith("p1", expect.objectContaining({
      expected_revision: 1,
      commands: [{ type: "add_clip", track_id: "video-v1", asset_id: "a1", loop: false, audio_mode: "linked" }],
    }));
    expect(createTimelineExport).not.toHaveBeenCalled();
  });

  it("trims only the selected Asset instance and keeps a stale draft after conflict", async () => {
    const user = userEvent.setup();
    const { timeline } = setup();
    await user.click(await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    const end = screen.getByLabelText("到（秒）");
    await user.clear(end);
    await user.type(end, "0.5");
    vi.mocked(editTimeline).mockRejectedValue(new ApiError("Timeline冲突", {
      status: 409, code: "revision_conflict", retryable: false, traceId: "t", currentRevision: 9,
    }));
    await user.click(screen.getByRole("button", { name: "保存裁切" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("草稿仍保留");
    expect(end).toHaveValue(0.5);
    expect(editTimeline).toHaveBeenCalledWith("p1", expect.objectContaining({
      commands: [{ type: "trim_clip", clip_id: "c1", source_in: 0, source_out: 500_000, link_mode: "linked" }],
    }));
    expect(createTimelineExport).not.toHaveBeenCalled();
    expect(timeline.tracks[0].clips[1].duration_us).toBe(2_000_000);
  });

  it("edits subtitle text/time and music without implicit full render jobs", async () => {
    const user = userEvent.setup();
    const { timeline } = setup();
    const subtitle = { ...clip("s1", "subtitle-s1", 0, 1_000_000), text: "Old" };
    timeline.tracks[3].clips.push(subtitle);
    timeline.tracks[2].clips.push(clip("m1", "audio-music", 0, 1_000_000));
    await screen.findByRole("button", { name: /字幕 S1 Old/ });
    vi.mocked(editTimeline).mockResolvedValue(response({ ...timeline, revision: 2 }));
    await user.click(screen.getByRole("button", { name: /字幕 S1 Old/ }));
    await user.clear(screen.getByLabelText("字幕文字"));
    await user.type(screen.getByLabelText("字幕文字"), "New subtitle");
    await user.click(screen.getByRole("button", { name: /保存字幕/ }));
    expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      commands: [expect.objectContaining({ type: "subtitle", clip_id: "s1", text: "New subtitle" })],
    }));
    await user.click(screen.getByRole("button", { name: /音乐 M1 music\.wav/ }));
    await user.clear(screen.getByLabelText("音量（0–4）"));
    await user.type(screen.getByLabelText("音量（0–4）"), "0.2");
    await user.click(screen.getByRole("button", { name: "保存声音" }));
    expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      commands: [{ type: "set_audio", clip_id: "m1", volume: 0.2, muted: false }],
    }));
    expect(createTimelineExport).not.toHaveBeenCalled();
  });

  it("saves linked subtitle text without timing so the source linkage survives", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture();
    timeline.tracks[3].clips.push(linkedSubtitle());
    setup(timeline);
    await user.click(await screen.findByRole("button", { name: /字幕 S1 ASR 字幕/ }));
    await user.clear(screen.getByLabelText("字幕文字"));
    await user.type(screen.getByLabelText("字幕文字"), "只改文字");
    vi.mocked(editTimeline).mockResolvedValue(response({ ...timeline, revision: 2 }));
    await user.click(screen.getByRole("button", { name: /保存字幕/ }));
    expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      expected_revision: 1,
      commands: [{ type: "subtitle", clip_id: "s-linked", text: "只改文字" }],
    }));
  });

  it("keeps untouched microsecond endpoints exact when one trim or subtitle edge changes", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture();
    timeline.tracks[0].clips = [{
      ...clip("c-precise", "video-v1", 0, 1_400_200),
      source_in: 100_400, source_out: 1_500_600,
    }];
    setup(timeline);
    await user.click(await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    const end = screen.getByLabelText("到（秒）");
    expect(end).toHaveValue(1.501);
    await user.clear(end);
    await user.type(end, "1.000");
    vi.mocked(editTimeline).mockResolvedValue(response({ ...timeline, revision: 2 }));
    await user.click(screen.getByRole("button", { name: "保存裁切" }));
    expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      expected_revision: 1,
      commands: [{ type: "trim_clip", clip_id: "c-precise", source_in: 100_400, source_out: 1_000_000, link_mode: "linked" }],
    }));
  });

  it("sends both subtitle times for a timing edit while preserving the untouched microsecond edge", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture();
    timeline.tracks[3].clips.push(linkedSubtitle());
    setup(timeline);
    await user.click(await screen.findByRole("button", { name: /字幕 S1 ASR 字幕/ }));
    const start = screen.getByLabelText("字幕开始（秒）");
    expect(start).toHaveValue(0.5);
    await user.clear(start);
    await user.type(start, "0.6");
    vi.mocked(editTimeline).mockResolvedValue(response({ ...timeline, revision: 2 }));
    await user.click(screen.getByRole("button", { name: /保存字幕/ }));
    expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      expected_revision: 1,
      commands: [{
        type: "subtitle", clip_id: "s-linked", text: "ASR 字幕",
        timeline_start: 600_000, timeline_end: 900_400,
      }],
    }));
  });

  it("keeps a 409 conflict draft across an explicit reload and resubmits against the latest revision", async () => {
    const user = userEvent.setup();
    const { timeline } = setup();
    await user.click(await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    const end = screen.getByLabelText("到（秒）");
    await user.clear(end);
    await user.type(end, "0.5");
    vi.mocked(editTimeline).mockRejectedValueOnce(new ApiError("Timeline冲突", {
      status: 409, code: "revision_conflict", retryable: false, traceId: "t", currentRevision: 9,
    }));
    await user.click(screen.getByRole("button", { name: "保存裁切" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("草稿仍保留");
    expect(end).toHaveValue(0.5);
    const latest: Timeline = { ...timeline, revision: 9 };
    vi.mocked(getTimeline).mockResolvedValueOnce({ timeline: latest, project_revision: 10, migrated: false });
    await user.click(screen.getByRole("button", { name: /载入最新/ }));
    expect(await screen.findByText(/2 个片段 · Timeline revision 9/)).toBeVisible();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(await screen.findByRole("status")).toHaveTextContent(/草稿/);
    await user.click(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    expect(screen.getByLabelText("到（秒）")).toHaveValue(0.5);
    vi.mocked(editTimeline).mockResolvedValueOnce(response({ ...latest, revision: 10 }));
    await user.click(screen.getByRole("button", { name: "保存裁切" }));
    await waitFor(() => expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      expected_revision: 9,
      commands: [{ type: "trim_clip", clip_id: "c1", source_in: 0, source_out: 500_000, link_mode: "linked" }],
    })));
  });

  it("keeps a committed edit and clears the form when the follow-up workspace refresh fails", async () => {
    const user = userEvent.setup();
    const { timeline, onRefresh } = setup();
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    await user.type(screen.getByLabelText("新字幕"), "刷新失败仍已保存");
    vi.mocked(editTimeline).mockResolvedValueOnce(response({ ...timeline, revision: 2 }));
    vi.mocked(onRefresh).mockRejectedValueOnce(new Error("工作区刷新失败"));
    await user.click(screen.getByRole("button", { name: "添加字幕" }));
    expect(await screen.findByText(/2 个片段 · Timeline revision 2/)).toBeVisible();
    expect(screen.getByLabelText("新字幕")).toHaveValue("");
    expect(screen.getByRole("status")).toHaveTextContent("已保存");
    expect(screen.getByRole("alert")).toHaveTextContent("刷新工作区失败");
  });

  it("holds initialization busy from Timeline load through onRefresh and releases once on success", async () => {
    const timelineDeferred = deferred<TimelineEnvelope>();
    const refreshDeferred = deferred<Workspace>();
    vi.mocked(getTimeline).mockReset();
    vi.mocked(getTimeline).mockReturnValueOnce(timelineDeferred.promise);
    const timeline = timelineFixture();
    const workspace = workspaceFixture(timeline);
    const onRefresh = vi.fn().mockReturnValueOnce(refreshDeferred.promise);
    const onBusyChange = vi.fn();
    render(<TimelineEditor workspace={workspace} disabled={false} onRefresh={onRefresh} onBusyChange={onBusyChange} onPreview={vi.fn()} />);
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true]);
    expect(getTimeline).toHaveBeenCalledTimes(1);
    await act(async () => {
      timelineDeferred.resolve({ timeline, project_revision: 2, migrated: false });
      await Promise.resolve();
    });
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true]);
    expect(screen.getByRole("button", { name: /载入最新/ })).toBeDisabled();
    expect(getTimeline).toHaveBeenCalledTimes(1);
    await act(async () => {
      refreshDeferred.resolve(workspace);
      await Promise.resolve();
    });
    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false));
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true, false]);
    expect(screen.getByRole("button", { name: /载入最新/ })).not.toBeDisabled();
  });

  it("releases initialization busy state and shows the error when getTimeline fails", async () => {
    const pending = deferred<TimelineEnvelope>();
    vi.mocked(getTimeline).mockReset();
    vi.mocked(getTimeline).mockReturnValueOnce(pending.promise);
    const workspace = workspaceFixture(timelineFixture());
    const onRefresh = vi.fn().mockResolvedValue(workspace);
    const onBusyChange = vi.fn();
    render(<TimelineEditor workspace={workspace} disabled={false} onRefresh={onRefresh} onBusyChange={onBusyChange} onPreview={vi.fn()} />);
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true]);
    await act(async () => {
      pending.reject(new Error("读取失败"));
      await Promise.resolve();
    });
    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false));
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true, false]);
    expect(screen.getByRole("alert")).toHaveTextContent("读取失败");
    expect(onRefresh).not.toHaveBeenCalled();
  });

  it("releases initialization busy state and shows the error when onRefresh fails", async () => {
    const timelineDeferred = deferred<TimelineEnvelope>();
    const refreshDeferred = deferred<Workspace>();
    vi.mocked(getTimeline).mockReset();
    vi.mocked(getTimeline).mockReturnValueOnce(timelineDeferred.promise);
    const timeline = timelineFixture();
    const workspace = workspaceFixture(timeline);
    const onRefresh = vi.fn().mockReturnValueOnce(refreshDeferred.promise);
    const onBusyChange = vi.fn();
    render(<TimelineEditor workspace={workspace} disabled={false} onRefresh={onRefresh} onBusyChange={onBusyChange} onPreview={vi.fn()} />);
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true]);
    await act(async () => {
      timelineDeferred.resolve({ timeline, project_revision: 2, migrated: false });
      await Promise.resolve();
    });
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true]);
    await act(async () => {
      refreshDeferred.reject(new Error("刷新失败"));
      await Promise.resolve();
    });
    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false));
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true, false]);
    expect(screen.getByRole("alert")).toHaveTextContent("刷新失败");
  });

  it("releases initialization busy state on unmount/abort and ignores late resolution", async () => {
    const pending = deferred<TimelineEnvelope>();
    vi.mocked(getTimeline).mockReset();
    vi.mocked(getTimeline).mockReturnValueOnce(pending.promise);
    const workspace = workspaceFixture(timelineFixture());
    const onRefresh = vi.fn();
    const onBusyChange = vi.fn();
    const { unmount } = render(<TimelineEditor workspace={workspace} disabled={false} onRefresh={onRefresh} onBusyChange={onBusyChange} onPreview={vi.fn()} />);
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true]);
    unmount();
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true, false]);
    await act(async () => {
      pending.resolve({ timeline: timelineFixture(), project_revision: 2, migrated: false });
      await Promise.resolve();
    });
    expect(onRefresh).not.toHaveBeenCalled();
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true, false]);
  });

  it("creates FFmpeg export only from the explicit current-revision action", async () => {
    const user = userEvent.setup();
    const { workspace } = setup();
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    vi.mocked(createTimelineExport).mockResolvedValue({
      job: {
        job_id: "job1", project_id: "p1", type: "timeline_export", status: "queued", input_revision: 2,
        input_hash: "b".repeat(64), attempt: 1, progress: 0, cancel_requested: false,
        result: null, error_code: null, error_message: null, retry_of_job_id: null,
        created_at: NOW, updated_at: NOW, finished_at: null,
      }, project, created: true,
    });
    await user.click(screen.getByRole("button", { name: "导出当前 Timeline" }));
    await waitFor(() => expect(createTimelineExport).toHaveBeenCalledWith("p1", {
      timeline_id: "timeline-1", expected_revision: 1, idempotency_key: expect.stringMatching(/^export-/),
    }));
    expect(workspace.timeline?.revision).toBe(1);
  });

  it("shows the legacy subtitle recovery entry with guidance and disables export only while pending", async () => {
    const first = setup(pendingTimeline(4));
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    await waitFor(() => expect(first.onRefresh).toHaveBeenCalledTimes(1));
    const region = await screen.findByRole("region", { name: "旧计划字幕恢复" });
    expect(within(region).getByText(/素材准备/)).toHaveTextContent(/确认开剪/);
    expect(within(region).getByText(/取消/)).toHaveTextContent(/编辑冲突/);
    expect(within(region).getByText(/当前 revision/)).toHaveTextContent(/现有手改会保留/);
    expect(within(region).getByText(/恢复完成前暂不能导出当前 Timeline/)).toBeVisible();
    const recoveryButton = within(region).getByRole("button", { name: "恢复旧计划字幕" });
    await waitFor(() => expect(recoveryButton).toBeEnabled());
    expect(recoverTimelineSubtitles).not.toHaveBeenCalled();
    const exportButton = screen.getByRole("button", { name: /导出当前 Timeline/ });
    expect(exportButton).toBeDisabled();
    expect(exportButton).toHaveAttribute("title", expect.stringMatching(/恢复/));
    first.unmount();

    vi.clearAllMocks();
    setup(timelineFixture());
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    expect(screen.queryByRole("region", { name: "旧计划字幕恢复" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "恢复旧计划字幕" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /导出当前 Timeline/ })).toBeEnabled();
  });

  it("queues legacy subtitle recovery from the current envelope with a fresh UUID key and holds busy through onRefresh", async () => {
    const user = userEvent.setup();
    const timeline = pendingTimeline(4);
    const { workspace, onRefresh, onBusyChange } = setup(timeline);
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    const recoveryButton = screen.getByRole("button", { name: "恢复旧计划字幕" });
    await waitFor(() => expect(recoveryButton).toBeEnabled());
    onBusyChange.mockClear();
    const recoveryDeferred = deferred<JobCreateResponse>();
    const refreshDeferred = deferred<Workspace>();
    vi.mocked(recoverTimelineSubtitles).mockReturnValueOnce(recoveryDeferred.promise);
    onRefresh.mockReturnValueOnce(refreshDeferred.promise);
    const uuidKey = /^subtitle-recovery-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    await user.click(recoveryButton);
    expect(recoverTimelineSubtitles).toHaveBeenCalledTimes(1);
    expect(recoverTimelineSubtitles).toHaveBeenCalledWith("p1", {
      timeline_id: "timeline-1",
      expected_revision: 4,
      idempotency_key: expect.stringMatching(uuidKey),
    });
    const firstKey = vi.mocked(recoverTimelineSubtitles).mock.calls[0][1].idempotency_key;
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true]);
    expect(recoveryButton).toBeDisabled();
    expect(screen.getByRole("button", { name: /导出当前 Timeline/ })).toBeDisabled();

    await act(async () => {
      recoveryDeferred.resolve(recoveryResponse(true));
      await Promise.resolve();
    });
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(2));
    expect(onBusyChange.mock.calls.map((call) => call[0])).toEqual([true]);
    expect(recoveryButton).toBeDisabled();
    expect(screen.getByText(/已排队/)).toBeVisible();
    await act(async () => {
      refreshDeferred.resolve(workspace);
      await Promise.resolve();
    });
    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false));
    expect(recoveryButton).toBeEnabled();
    expect(screen.getByText(/已排队/)).toBeVisible();

    vi.mocked(recoverTimelineSubtitles).mockResolvedValueOnce(recoveryResponse(false));
    onRefresh.mockResolvedValueOnce(workspace);
    await user.click(recoveryButton);
    await waitFor(() => expect(recoverTimelineSubtitles).toHaveBeenCalledTimes(2));
    const secondKey = vi.mocked(recoverTimelineSubtitles).mock.calls[1][1].idempotency_key;
    expect(secondKey).toMatch(uuidKey);
    expect(secondKey).not.toBe(firstKey);
    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false));
    expect(screen.getByText(/队列/)).toBeVisible();
  });

  it("releases busy, keeps the pending recovery entry and preserves the draft on 409", async () => {
    const user = userEvent.setup();
    const { onRefresh, onBusyChange } = setup(pendingTimeline(3));
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByRole("button", { name: "恢复旧计划字幕" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    const end = screen.getByLabelText("到（秒）");
    await user.clear(end);
    await user.type(end, "0.5");
    vi.mocked(recoverTimelineSubtitles).mockRejectedValueOnce(new ApiError("请先在素材准备确认开剪，再恢复旧计划字幕", {
      status: 409, code: "approval_required", retryable: false, traceId: "t", currentRevision: null,
    }));
    await user.click(screen.getByRole("button", { name: "恢复旧计划字幕" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("请先在素材准备确认开剪，再恢复旧计划字幕");
    expect(screen.getByRole("alert")).toHaveTextContent(/现有手改和草稿仍保留/);
    expect(screen.getByRole("alert")).toHaveTextContent(/载入最新版本后重试/);
    expect(end).toHaveValue(0.5);
    expect(screen.getByRole("region", { name: "旧计划字幕恢复" })).toBeVisible();
    expect(screen.getByRole("button", { name: "恢复旧计划字幕" })).toBeEnabled();
    expect(screen.getByRole("button", { name: /导出当前 Timeline/ })).toBeDisabled();
    expect(onBusyChange).toHaveBeenLastCalledWith(false);
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("explains a 404 recovery failure without losing the draft or hiding recovery", async () => {
    const user = userEvent.setup();
    const { onRefresh, onBusyChange } = setup(pendingTimeline(3));
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByRole("button", { name: "恢复旧计划字幕" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    const end = screen.getByLabelText("到（秒）");
    await user.clear(end);
    await user.type(end, "0.5");
    vi.mocked(recoverTimelineSubtitles).mockRejectedValueOnce(new ApiError("项目不存在或无权访问", {
      status: 404, code: "project_not_found", retryable: false, traceId: "t", currentRevision: null,
    }));
    await user.click(screen.getByRole("button", { name: "恢复旧计划字幕" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("项目不存在或无权访问");
    expect(screen.getByRole("alert")).toHaveTextContent(/现有手改和草稿仍保留/);
    expect(screen.getByRole("alert")).toHaveTextContent(/确认项目仍存在/);
    expect(end).toHaveValue(0.5);
    expect(screen.getByRole("button", { name: "恢复旧计划字幕" })).toBeEnabled();
    expect(onBusyChange).toHaveBeenLastCalledWith(false);
    expect(onRefresh).toHaveBeenCalledTimes(1);
  });

  it("keeps the queued notice and releases busy if the post-recovery workspace refresh fails", async () => {
    const user = userEvent.setup();
    const { onRefresh, onBusyChange } = setup(pendingTimeline(3));
    await waitFor(() => expect(onRefresh).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.getByRole("button", { name: "恢复旧计划字幕" })).toBeEnabled());
    vi.mocked(recoverTimelineSubtitles).mockResolvedValueOnce(recoveryResponse(true));
    onRefresh.mockRejectedValueOnce(new Error("刷新工作区失败"));
    await user.click(screen.getByRole("button", { name: "恢复旧计划字幕" }));
    await waitFor(() => expect(onBusyChange).toHaveBeenLastCalledWith(false));
    expect(screen.getByRole("status")).toHaveTextContent("已排队");
    expect(screen.getByRole("alert")).toHaveTextContent("旧计划字幕恢复任务已排队");
    expect(screen.getByRole("alert")).toHaveTextContent("刷新工作区失败");
    expect(screen.getByRole("button", { name: "恢复旧计划字幕" })).toBeEnabled();
  });

  it("DU08 adds a bounded video layer through the unified command contract", async () => {
    const user = userEvent.setup();
    const { timeline } = setup();
    vi.mocked(editTimeline).mockResolvedValue(response({ ...timeline, revision: 2 }));
    await user.click(await screen.findByRole("button", { name: "新增视频层" }));
    expect(editTimeline).toHaveBeenCalledWith("p1", expect.objectContaining({
      commands: [{ type: "add_video_track" }],
    }));
  });

  it("DU08 applies the explicit muted audio choice when adding video", async () => {
    const user = userEvent.setup();
    const { timeline } = setup();
    await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ });
    vi.mocked(editTimeline).mockResolvedValue(response({ ...timeline, revision: 2 }));
    await user.selectOptions(screen.getByLabelText("选择素材"), "a1");
    await user.selectOptions(screen.getByLabelText("新视频原声"), "muted");
    await user.click(screen.getByRole("button", { name: "加入时间轴" }));
    expect(editTimeline).toHaveBeenCalledWith("p1", expect.objectContaining({
      commands: [{ type: "add_clip", track_id: "video-v1", asset_id: "a1", loop: false, audio_mode: "muted" }],
    }));
  });

  it("DU08 saves speed and layer order as exact selected-clip commands", async () => {
    const user = userEvent.setup();
    const { timeline } = setup();
    await user.click(await screen.findByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }));
    vi.mocked(editTimeline).mockResolvedValue(response({ ...timeline, revision: 2 }));
    await user.selectOptions(screen.getByLabelText("播放速度"), "2");
    await user.click(screen.getByRole("button", { name: "保存变速" }));
    expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      commands: [{ type: "set_playback_rate", clip_id: "c1", playback_rate: { num: 2, den: 1 }, link_mode: "linked" }],
    }));
    const order = screen.getByLabelText("视频层序");
    await user.clear(order);
    await user.type(order, "3");
    await user.click(screen.getByRole("button", { name: "保存层序" }));
    expect(editTimeline).toHaveBeenLastCalledWith("p1", expect.objectContaining({
      commands: [{ type: "set_track_layer", clip_id: "c1", z_order: 3 }],
    }));
  });
});
