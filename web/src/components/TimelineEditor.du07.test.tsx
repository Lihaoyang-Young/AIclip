import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { TimelineEditor } from "./TimelineEditor";
import {
  editTimeline, getTimeline, getTimelineHistory, type Asset, type Project, type Workspace,
} from "../api/client";
import type {
  Timeline, TimelineClip, TimelineCommandResponse, TimelineEnvelope,
  TimelineHistoryResponse, TimelineTrack,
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
  project_id: "p1", name: "Audio transitions", start_mode: "assets", status: "active",
  active_stage: "editing", project_revision: 2, schema_version: 1, created_at: NOW, updated_at: NOW,
};
const videoAsset: Asset = {
  asset_id: "a1", project_id: "p1", media_type: "video", origin: "upload", display_name: "source.mp4",
  content_hash: "a".repeat(64), size_bytes: 1000, mime_type: "video/mp4",
  probe: {
    video_start_us: 0, video_end_us: 4_000_000, container_duration_us: 4_000_000, has_audio: true,
    video_stream_index: 0, audio_stream_index: 1, video_codec: "h264", audio_codec: "aac",
    width: 320, height: 180, pix_fmt: "yuv420p", frame_rate: "30/1", audio_sample_rate: 48000, audio_channels: 2,
  },
  source_range: { start_us: 0, end_us: 4_000_000 }, media_url: "/media/a1", created_at: NOW,
};

function audioClip(id: string, start: number, duration: number, effects: TimelineClip["effects"] = []): TimelineClip {
  return {
    id, asset_id: "a1", track_id: "audio-original", source_in: 0, source_out: duration,
    timeline_start: start, duration_us: duration, playback_rate: { num: 1, den: 1 },
    linked_group_id: `link-${id}`, text: null, locked: false, muted: false, loop: false, volume: 1,
    protected_properties: [], effects, reason: "", source: null, provenance: "user",
  };
}

function timelineFixture(revision = 1, includeNext = true, effects: TimelineClip["effects"] = []): Timeline {
  const original = [audioClip("c1", 0, 2_000_000, effects)];
  if (includeNext) original.push(audioClip("c2", 2_000_000, 2_000_000));
  const tracks: TimelineTrack[] = [
    { id: "video-v1", role: "video", kind: "video", name: "视频 V1", z_order: 0, clips: [] },
    { id: "audio-original", role: "original", kind: "audio", name: "原声 A1", z_order: 0, clips: original },
    { id: "audio-music", role: "music", kind: "audio", name: "音乐 M1", z_order: 1, clips: [] },
    { id: "subtitle-s1", role: "subtitle", kind: "subtitle", name: "字幕 S1", z_order: 0, clips: [] },
  ];
  return {
    schema_version: 1, id: "timeline-1", project_id: "p1", revision, timebase: 1_000_000,
    fps: { num: 30, den: 1 }, canvas: { width: 1280, height: 720 }, audio_sample_rate: 48000,
    tracks, transitions: [], duration_us: includeNext ? 4_000_000 : 2_000_000, metadata: {},
  };
}

function historyFixture(revision = 1): TimelineHistoryResponse {
  return {
    timeline_id: "timeline-1", revision, can_undo: revision > 1, can_redo: false,
    undo_stack: [], redo_stack: [], transactions: [],
  };
}

function workspaceFixture(timeline: Timeline): Workspace {
  return {
    project, assets: [videoAsset], jobs: [], artifacts: [], workflow_mode: "collaborative",
    workflow_stage: "assess", pending_milestone: null, goal: "", target_duration_us: null,
    prompt: null, render_options: { subtitles: false, keep_original: true, fade: false },
    conversation: [], creation_plan: null, edit_plan: null, creation_plan_ref: null, edit_plan_ref: null,
    timeline, timeline_ref: null, last_success_artifact_id: null,
  };
}

function responseFor(timeline: Timeline, summary = "已保存"): TimelineCommandResponse {
  return {
    transaction_id: "tx", timeline_id: timeline.id, new_revision: timeline.revision,
    project_revision: timeline.revision + 1,
    changes: [{ command: "set_effect", clip_ids: [], summary }], notices: [], timeline, history: historyFixture(timeline.revision),
  };
}

async function setup(timeline: Timeline, user: ReturnType<typeof userEvent.setup>) {
  cleanup();
  const workspace = workspaceFixture(timeline);
  vi.mocked(getTimeline).mockResolvedValue({
    timeline, project_revision: 2, migrated: false, history: historyFixture(timeline.revision),
  } as TimelineEnvelope);
  render(
    <TimelineEditor workspace={workspace} disabled={false} onRefresh={vi.fn().mockResolvedValue(workspace)}
      onBusyChange={vi.fn()} onPreview={vi.fn()} onSelectionChange={vi.fn()} />,
  );
  await screen.findByRole("button", { name: /原声 A1 source\.mp4 0\.000秒/ });
  await user.click(screen.getByRole("button", { name: /原声 A1 source\.mp4 0\.000秒/ }));
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getTimelineHistory).mockResolvedValue(historyFixture());
  vi.spyOn(window, "confirm").mockReturnValue(true);
});

describe("DU-07 audio fade and crossfade GUI commands", () => {
  it("saves boundary fades as one batch and removes a zero fade explicitly", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture(1);
    await setup(timeline, user);
    const fadeIn = screen.getByLabelText("音频淡入（秒）");
    const fadeOut = screen.getByLabelText("音频淡出（秒）");
    await user.clear(fadeIn); await user.type(fadeIn, "0.5");
    await user.clear(fadeOut); await user.type(fadeOut, "0.25");
    vi.mocked(editTimeline).mockResolvedValueOnce(responseFor(timelineFixture(2)));
    await user.click(screen.getByRole("button", { name: "保存音频淡入淡出" }));
    await waitFor(() => expect(editTimeline).toHaveBeenCalledTimes(1));
    expect(vi.mocked(editTimeline).mock.calls[0][1].commands).toEqual([
      { type: "set_effect", clip_id: "c1", effect: { registry_id: "fade_in", version: 1,
        params: { start_us: 0, duration_us: 500_000 }, keyframes: [] } },
      { type: "set_effect", clip_id: "c1", effect: { registry_id: "fade_out", version: 1,
        params: { start_us: 1_750_000, duration_us: 250_000 }, keyframes: [] } },
    ]);
    expect(editTimeline).toHaveBeenCalledWith("p1", expect.objectContaining({ expected_revision: 1 }));

    const withFade = timelineFixture(2, true, [{ registry_id: "fade_in", version: 1,
      params: { start_us: 0, duration_us: 500_000 }, keyframes: [] }]);
    const secondUser = userEvent.setup();
    await setup(withFade, secondUser);
    const existing = screen.getByLabelText("音频淡入（秒）");
    expect(existing).toHaveValue(0.5);
    await secondUser.clear(existing); await secondUser.type(existing, "0");
    vi.mocked(editTimeline).mockResolvedValueOnce(responseFor(timelineFixture(3)));
    await secondUser.click(screen.getByRole("button", { name: "保存音频淡入淡出" }));
    await waitFor(() => expect(editTimeline).toHaveBeenCalledTimes(2));
    expect(vi.mocked(editTimeline).mock.calls[1][1].commands).toContainEqual(
      { type: "remove_effect", clip_id: "c1", registry_id: "fade_in" });
  });

  it("builds atomic adjacent crossfade with current move and complementary fades", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture(1);
    await setup(timeline, user);
    const overlap = screen.getByLabelText("交叉淡化（秒）");
    await user.clear(overlap); await user.type(overlap, "0.5");
    vi.mocked(editTimeline).mockResolvedValueOnce(responseFor(timelineFixture(2)));
    await user.click(screen.getByRole("button", { name: "与下一段交叉淡化" }));
    await waitFor(() => expect(editTimeline).toHaveBeenCalledTimes(1));
    expect(vi.mocked(editTimeline).mock.calls[0][1].commands).toEqual([
      { type: "move_clip", clip_id: "c2", timeline_start: 1_500_000, link_mode: "current" },
      { type: "set_effect", clip_id: "c1", effect: { registry_id: "fade_out", version: 1,
        params: { start_us: 1_500_000, duration_us: 500_000 }, keyframes: [] } },
      { type: "set_effect", clip_id: "c2", effect: { registry_id: "fade_in", version: 1,
        params: { start_us: 0, duration_us: 500_000 }, keyframes: [] } },
    ]);
  });

  it("preserves external non-boundary fade start when its duration is unchanged", async () => {
    const user = userEvent.setup();
    const nonBoundary = [{ registry_id: "fade_in" as const, version: 1 as const,
      params: { start_us: 300_000, duration_us: 200_000 }, keyframes: [] }];
    await setup(timelineFixture(1, true, nonBoundary), user);
    expect(screen.getByLabelText("音频淡入（秒）")).toHaveValue(0.2);
    expect(screen.getByRole("status")).toHaveTextContent("非首尾淡变");
    // Unchanged save is a no-op; it must not silently move start 300000 -> 0.
    await user.click(screen.getByRole("button", { name: "保存音频淡入淡出" }));
    expect(editTimeline).not.toHaveBeenCalled();
    // Saving another fade only must not re-emit/move the existing non-boundary fade_in.
    await user.clear(screen.getByLabelText("音频淡出（秒）"));
    await user.type(screen.getByLabelText("音频淡出（秒）"), "0.25");
    vi.mocked(editTimeline).mockResolvedValueOnce(responseFor(timelineFixture(2, true, nonBoundary)));
    await user.click(screen.getByRole("button", { name: "保存音频淡入淡出" }));
    await waitFor(() => expect(editTimeline).toHaveBeenCalledTimes(1));
    expect(vi.mocked(editTimeline).mock.calls[0][1].commands).toEqual([
      { type: "set_effect", clip_id: "c1", effect: { registry_id: "fade_out", version: 1,
        params: { start_us: 1_750_000, duration_us: 250_000 }, keyframes: [] } },
    ]);
  });

  it("reanchors only when the non-boundary fade duration is explicitly changed", async () => {
    const user = userEvent.setup();
    const nonBoundary = [{ registry_id: "fade_in" as const, version: 1 as const,
      params: { start_us: 300_000, duration_us: 200_000 }, keyframes: [] }];
    await setup(timelineFixture(1, true, nonBoundary), user);
    await user.clear(screen.getByLabelText("音频淡入（秒）"));
    await user.type(screen.getByLabelText("音频淡入（秒）"), "0.3");
    vi.mocked(editTimeline).mockResolvedValueOnce(responseFor(timelineFixture(2, true, nonBoundary)));
    await user.click(screen.getByRole("button", { name: "保存音频淡入淡出" }));
    await waitFor(() => expect(editTimeline).toHaveBeenCalledTimes(1));
    expect(vi.mocked(editTimeline).mock.calls[0][1].commands).toEqual([
      { type: "set_effect", clip_id: "c1", effect: { registry_id: "fade_in", version: 1,
        params: { start_us: 0, duration_us: 300_000 }, keyframes: [] } },
    ]);
  });

  it("disables crossfade with no adjacent audio and validates overlap bounds", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture(1, false);
    await setup(timeline, user);
    expect(screen.getByRole("button", { name: "与下一段交叉淡化" })).toBeDisabled();
    expect(screen.getByText(/J\/L Cut/)).toBeVisible();
    const noNext = timelineFixture(2, true);
    await setup(noNext, userEvent.setup());
    const overlap = screen.getByLabelText("交叉淡化（秒）");
    await user.clear(overlap); await user.type(overlap, "2");
    const second = userEvent.setup();
    await second.click(screen.getByRole("button", { name: "与下一段交叉淡化" }));
    expect(screen.getByRole("alert")).toHaveTextContent("小于两段时长");
    expect(editTimeline).not.toHaveBeenCalled();
  });
});
