import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AgentAssistant } from "./AgentAssistant";
import {
  ApiError,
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
  project_id: "p1", name: "R1复核项目", start_mode: "assets", status: "active",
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

function clip(id: string, trackId: string): TimelineClip {
  return {
    id, asset_id: "a1", track_id: trackId, source_in: 0, source_out: 2_000_000,
    timeline_start: 0, duration_us: 2_000_000, playback_rate: { num: 1, den: 1 },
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

function timelineFixture(): Timeline {
  return {
    schema_version: 1, id: "timeline-1", project_id: "p1", revision: 3, timebase: 1_000_000,
    fps: { num: 30, den: 1 }, canvas: { width: 1280, height: 720 }, audio_sample_rate: 48000,
    tracks: [
      track("video-v1", "video", [clip("clip-video", "video-v1")]),
      track("audio-original", "original"), track("audio-music", "music"), track("subtitle-s1", "subtitle"),
    ],
    transitions: [], duration_us: 2_000_000, metadata: {},
  };
}

function agentJob(overrides: Partial<Job> = {}): Job {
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

describe("DU-05 R1 review fixes: project revision and large conflict grants", () => {
  it("E1 sends the latest parent project revision and refreshes after a 409 project conflict", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture();
    const workspace = workspaceFixture(timeline);
    vi.mocked(createAgentTask).mockRejectedValueOnce(new ApiError("项目版本已变化", {
      status: 409, code: "revision_conflict", retryable: false, traceId: "t", currentRevision: 7,
    }));
    const onRefresh = vi.fn().mockResolvedValue({ ...workspace, project: { ...project, project_revision: 7 } });
    const props = {
      workspace, stageLabel: "智能剪辑", timeline, selection, playheadUs: 0,
      disabled: false, onRefresh, projectRevision: 7,
    };
    render(<AgentAssistant {...(props as any)} />);
    await user.type(screen.getByLabelText("告诉 AI 想怎么改"), "用最新项目版本提交");
    await user.click(screen.getByRole("button", { name: "发送给 AI" }));
    await waitFor(() => expect(createAgentTask).toHaveBeenCalledTimes(1));
    const payload = vi.mocked(createAgentTask).mock.calls[0][1];
    expect(payload.expected_revision).toBe(7);
    expect(await screen.findByRole("alert")).toHaveTextContent("项目版本已变化");
    await waitFor(() => expect(onRefresh).toHaveBeenCalled());
  });

  it("E8 renders and submits all 21 protected grants without a frontend cap", async () => {
    const user = userEvent.setup();
    const timeline = timelineFixture();
    const conflicts = Array.from({ length: 21 }, (_, index) => ({
      clip_id: `clip-${index}`, property: "source_out",
      old_value: 1_500_000, new_value: 1_200_000,
      old_digest: "a".repeat(64), new_digest: "b".repeat(64),
    }));
    const workspace = workspaceFixture(timeline, [agentJob({
      status: "waiting_approval", progress: 0.8,
      result: {
        status: "approval_required", job_id: "job-agent", timeline_id: "timeline-1",
        base_revision: 3, candidate_fingerprint: "f".repeat(64), conflicts,
      },
    })]);
    vi.mocked(createAuthorization).mockResolvedValue({
      project: { ...project, project_revision: 5 }, timeline: { ...timeline, revision: 4 },
      timeline_ref: { kind: "timeline", revision: 4, hash: "e".repeat(64) },
      transaction_id: "tx-1", new_revision: 4, authorizations: [],
      job: agentJob({ status: "succeeded" }), created: true,
    });
    const onRefresh = vi.fn().mockResolvedValue(workspace);
    render(
      <AgentAssistant
        workspace={workspace} stageLabel="智能剪辑" timeline={timeline}
        selection={selection} playheadUs={0} disabled={false} onRefresh={onRefresh}
      />,
    );
    const checkboxes = screen.getAllByRole("checkbox");
    expect(checkboxes).toHaveLength(21);
    expect(checkboxes.every((box) => (box as HTMLInputElement).checked)).toBe(true);
    await user.click(screen.getByRole("button", { name: "允许本次覆盖" }));
    await waitFor(() => expect(createAuthorization).toHaveBeenCalledTimes(1));
    const payload = vi.mocked(createAuthorization).mock.calls[0][1];
    expect(payload.grants).toHaveLength(21);
    expect(payload.grants).toEqual(conflicts.map((conflict) => ({
      clip_id: conflict.clip_id, property: conflict.property,
    })));
    expect(payload.expected_revision).toBe(3);
  });
});
