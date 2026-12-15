import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TimelinePreview } from "./TimelinePreview";
import type { Asset, Timeline } from "../api/client";

const asset: Asset = {
  asset_id: "a1", project_id: "p1", media_type: "video", origin: "upload", display_name: "source.mp4",
  content_hash: "a".repeat(64), size_bytes: 1, mime_type: "video/mp4",
  probe: {
    video_start_us: 0, video_end_us: 2_000_000, container_duration_us: 2_000_000, has_audio: false,
    video_stream_index: 0, audio_stream_index: null, video_codec: "h264", audio_codec: null,
    width: 320, height: 180, pix_fmt: "yuv420p", frame_rate: "30/1", audio_sample_rate: null, audio_channels: null,
  },
  source_range: { start_us: 0, end_us: 2_000_000 }, media_url: "/media/a1", created_at: "2026-12-15T00:00:00Z",
};

const timeline = {
  schema_version: 1, id: "timeline-1", project_id: "p1", revision: 3, timebase: 1_000_000,
  fps: { num: 30, den: 1 }, canvas: { width: 1280, height: 720 }, audio_sample_rate: 48_000,
  duration_us: 2_000_000, transitions: [], metadata: {},
  tracks: [
    { id: "video-v1", kind: "video", role: "video", name: "视频 V1", z_order: 0, clips: [{
      id: "v1", asset_id: "a1", track_id: "video-v1", source_in: 500_000, source_out: 2_500_000,
      timeline_start: 0, duration_us: 2_000_000, playback_rate: { num: 1, den: 1 },
      locked: false, muted: false, loop: false, volume: 1, linked_group_id: null, text: null,
    }] },
    { id: "audio-original", kind: "audio", role: "original", name: "原声 A1", z_order: 0, clips: [] },
    { id: "audio-music", kind: "audio", role: "music", name: "音乐 M1", z_order: 1, clips: [] },
    { id: "subtitle-s1", kind: "subtitle", role: "subtitle", name: "字幕 S1", z_order: 0, clips: [
      { id: "s1", asset_id: null, track_id: "subtitle-s1", source_in: 0, source_out: 500_000, timeline_start: 0, duration_us: 500_000, playback_rate: { num: 1, den: 1 }, locked: false, muted: false, loop: false, volume: 1, linked_group_id: null, text: "Early" },
      { id: "s2", asset_id: null, track_id: "subtitle-s1", source_in: 0, source_out: 500_000, timeline_start: 1_000_000, duration_us: 500_000, playback_rate: { num: 1, den: 1 }, locked: false, muted: false, loop: false, volume: 1, linked_group_id: null, text: "Later" },
    ] },
  ],
} as Timeline;

describe("DU-04 immediate Timeline preview", () => {
  it("uses source offsets, half-open subtitle ranges and a real proxy URL after error", () => {
    render(<TimelinePreview timeline={timeline} assets={[asset]} />);
    const video = screen.getByLabelText("Timeline即时预览", { exact: true });
    expect(video).toHaveAttribute("src", "/media/a1");
    fireEvent.loadedMetadata(video);
    expect((video as HTMLVideoElement).currentTime).toBe(0.5);
    expect(screen.getByText("Early")).toBeVisible();
    expect(screen.queryByText("Later")).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("时间轴播放位置"), { target: { value: "1000000" } });
    expect(screen.queryByText("Early")).not.toBeInTheDocument();
    expect(screen.getByText("Later")).toBeVisible();
    expect(screen.getByText(/Timeline revision 3/)).toBeVisible();
    fireEvent.error(video);
    expect(screen.getByLabelText("Timeline即时预览", { exact: true })).toHaveAttribute("src", "/media/a1?proxy=1");
  });
});
