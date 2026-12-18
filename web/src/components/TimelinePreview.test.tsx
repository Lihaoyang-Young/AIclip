import { StrictMode } from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { TimelinePreview } from "./TimelinePreview";
import type { Asset, Timeline } from "../api/client";
import type { Effect, TimelineClip } from "../api/contracts";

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

const music: Asset = {
  ...asset,
  asset_id: "m1", media_type: "audio", display_name: "music.wav", mime_type: "audio/wav", media_url: "/media/m1",
  source_range: { start_us: 0, end_us: 3_000_000 },
  probe: {
    ...asset.probe,
    video_start_us: null, video_end_us: null, container_duration_us: 3_000_000,
    has_audio: true, video_stream_index: null, audio_stream_index: 0, video_codec: null, audio_codec: "pcm_s16le",
    width: null, height: null, pix_fmt: null, frame_rate: null, audio_sample_rate: 44_100, audio_channels: 2,
  },
};

function previewTimeline(): Timeline {
  return JSON.parse(JSON.stringify(timeline)) as Timeline;
}

function audioClip(overrides: Partial<TimelineClip> = {}): TimelineClip {
  return {
    id: "m1", asset_id: "m1", track_id: "audio-music", source_in: 0, source_out: 1_000_000,
    timeline_start: 0, duration_us: 1_000_000, playback_rate: { num: 1, den: 1 },
    locked: false, muted: false, loop: false, volume: 1, linked_group_id: null, text: null,
    protected_properties: [], effects: [], reason: "", source: null, provenance: "user",
    ...overrides,
  };
}

beforeEach(() => {
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());
});

afterEach(() => vi.unstubAllGlobals());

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

  it("does not rewind video playback when a delayed media event reports an earlier frame", () => {
    vi.stubGlobal("requestAnimationFrame", vi.fn(() => 1));
    vi.stubGlobal("cancelAnimationFrame", vi.fn());
    render(<TimelinePreview timeline={timeline} assets={[asset]} />);
    const video = screen.getByLabelText("Timeline即时预览", { exact: true }) as HTMLVideoElement;
    const slider = screen.getByLabelText("时间轴播放位置") as HTMLInputElement;

    fireEvent.click(screen.getByRole("button", { name: "播放时间轴" }));
    video.currentTime = 1.2;
    fireEvent.timeUpdate(video);
    expect(slider.value).toBe("700000");

    video.currentTime = 1.1;
    fireEvent.timeUpdate(video);
    expect(slider.value).toBe("700000");
  });

  it("re-seeks the same video clip and applies trim/rate changes after a new timeline revision", () => {
    const first = previewTimeline();
    const { rerender } = render(<TimelinePreview timeline={first} assets={[asset]} />);
    const video = screen.getByLabelText("Timeline即时预览", { exact: true }) as HTMLVideoElement;
    fireEvent.loadedMetadata(video);
    expect(video.currentTime).toBe(0.5);
    const trimmedClip = {
      ...first.tracks[0].clips[0],
      source_in: 1_000_000, source_out: 2_000_000, duration_us: 500_000,
      playback_rate: { num: 2, den: 1 },
    };
    const second: Timeline = {
      ...first, revision: 4,
      tracks: first.tracks.map((track, index) => index === 0 ? { ...track, clips: [trimmedClip] } : track),
    };
    rerender(<TimelinePreview timeline={second} assets={[asset]} />);
    expect(video.currentTime).toBe(1);
    expect(video.playbackRate).toBe(2);
    expect(screen.getByText(/Timeline revision 4/)).toBeVisible();
  });

  it("updates active audio volume and source offset when the same clip changes between revisions", () => {
    const first = previewTimeline();
    first.tracks[2].clips = [audioClip({
      id: "m1", timeline_start: 0, source_in: 200_000, source_out: 1_200_000, duration_us: 1_000_000, volume: 0.5,
    })];
    const { rerender } = render(<TimelinePreview timeline={first} assets={[asset, music]} />);
    const audio = document.querySelector("audio") as HTMLAudioElement;
    expect(audio).toHaveAttribute("src", "/media/m1");
    expect(audio.volume).toBeCloseTo(0.5);
    expect(audio.currentTime).toBeCloseTo(0.2, 3);
    const second: Timeline = {
      ...first, revision: 4,
      tracks: first.tracks.map((track) => track.id === "audio-music" ? {
        ...track,
        clips: [audioClip({
          id: "m1", timeline_start: 0, source_in: 800_000, source_out: 1_800_000, duration_us: 1_000_000, volume: 0.25,
        })],
      } : track),
    };
    rerender(<TimelinePreview timeline={second} assets={[asset, music]} />);
    expect(audio.volume).toBeCloseTo(0.25);
    expect(audio.currentTime).toBeCloseTo(0.8, 3);
  });

  it("uses real WebAudio gain for IR volume above 1 instead of clamping the media element to 1", () => {
    const gains: Array<{ gain: { value: number }; connect: ReturnType<typeof vi.fn> }> = [];
    class FakeAudioContext {
      state = "running";
      destination = {};
      resume = vi.fn().mockResolvedValue(undefined);
      close = vi.fn().mockResolvedValue(undefined);
      createMediaElementSource() { return { connect: vi.fn(), disconnect: vi.fn() }; }
      createGain() {
        const node = { gain: { value: 1 }, connect: vi.fn(), disconnect: vi.fn() };
        gains.push(node);
        return node;
      }
    }
    vi.stubGlobal("AudioContext", FakeAudioContext);
    const first = previewTimeline();
    first.tracks[2].clips = [audioClip({ id: "m1", volume: 1.5 })];
    const { rerender } = render(<TimelinePreview timeline={first} assets={[asset, music]} />);
    const audio = document.querySelector("audio") as HTMLAudioElement;
    expect(audio.volume).toBe(1);
    expect(gains).toHaveLength(1);
    expect(gains[0].gain.value).toBe(1.5);
    const second: Timeline = {
      ...first, revision: 4,
      tracks: first.tracks.map((track) => track.id === "audio-music" ? {
        ...track, clips: [audioClip({ id: "m1", volume: 0.25 })],
      } : track),
    };
    rerender(<TimelinePreview timeline={second} assets={[asset, music]} />);
    expect(audio.volume).toBe(1);
    expect(gains).toHaveLength(1);
    expect(gains[0].gain.value).toBe(0.25);
  });

  it("does not let audio timeupdate rewind the playhead for looped music in a video gap", () => {
    const onlyMusic = previewTimeline();
    onlyMusic.tracks[0].clips = [{
      ...onlyMusic.tracks[0].clips[0],
      source_in: 0, source_out: 500_000, timeline_start: 1_500_000, duration_us: 500_000,
      playback_rate: { num: 1, den: 1 }, loop: false,
    }];
    onlyMusic.tracks[1].clips = [];
    onlyMusic.tracks[2].clips = [audioClip({
      id: "loop-m", loop: true, source_in: 0, source_out: 500_000, timeline_start: 0, duration_us: 2_000_000,
    })];
    onlyMusic.tracks[3].clips = [];
    onlyMusic.duration_us = 2_000_000;
    render(<TimelinePreview timeline={onlyMusic} assets={[asset, music]} />);
    const slider = screen.getByLabelText("时间轴播放位置") as HTMLInputElement;
    expect(screen.getByText("无视频区间 · 黑色背景")).toBeVisible();
    fireEvent.change(slider, { target: { value: "600000" } });
    const audio = document.querySelector("audio") as HTMLAudioElement;
    audio.currentTime = 0.1;
    fireEvent.timeUpdate(audio);
    expect(slider.value).toBe("600000");
  });

  it("wraps a looped audio clip inside its selected source range at the playhead", () => {
    const looped = previewTimeline();
    looped.tracks[0].clips = [];
    looped.tracks[3].clips = [];
    looped.tracks[2].clips = [audioClip({
      id: "loop-m", loop: true, source_in: 200_000, source_out: 700_000, timeline_start: 0,
      duration_us: 1_500_000, volume: 0.5,
    })];
    looped.duration_us = 1_500_000;
    render(<TimelinePreview timeline={looped} assets={[asset, music]} />);
    const slider = screen.getByLabelText("时间轴播放位置") as HTMLInputElement;
    const audio = document.querySelector("audio") as HTMLAudioElement;
    fireEvent.change(slider, { target: { value: "600000" } });
    expect(audio.currentTime).toBeCloseTo(0.3, 3);
    fireEvent.change(slider, { target: { value: "1000000" } });
    expect(audio.currentTime).toBeCloseTo(0.2, 3);
  });

  it("keeps linked original audio and independent music synced to their own source offsets", () => {
    const mixed = previewTimeline();
    mixed.tracks[1].clips = [audioClip({
      id: "orig", track_id: "audio-original", asset_id: "a1",
      source_in: 500_000, source_out: 1_500_000, timeline_start: 0, duration_us: 1_000_000, volume: 0.25,
    })];
    mixed.tracks[2].clips = [audioClip({
      id: "music", source_in: 200_000, source_out: 1_200_000, timeline_start: 0, duration_us: 1_000_000, volume: 0.8,
    })];
    render(<TimelinePreview timeline={mixed} assets={[asset, music]} />);
    const audio = Array.from(document.querySelectorAll("audio"));
    expect(audio).toHaveLength(2);
    expect(audio[0]).toHaveAttribute("src", "/media/a1");
    expect(audio[0].currentTime).toBeCloseTo(0.5, 3);
    expect(audio[0].volume).toBeCloseTo(0.25);
    expect(audio[1]).toHaveAttribute("src", "/media/m1");
    expect(audio[1].currentTime).toBeCloseTo(0.2, 3);
    expect(audio[1].volume).toBeCloseTo(0.8);
  });

  it("clamps a trimmed video at its clip end before a trailing audio gap continues", () => {
    const trailingMusic = previewTimeline();
    trailingMusic.tracks[0].clips = [{
      ...trailingMusic.tracks[0].clips[0],
      source_in: 0, source_out: 1_000_000, duration_us: 1_000_000, timeline_start: 0,
      playback_rate: { num: 1, den: 1 }, loop: false,
    }];
    trailingMusic.tracks[2].clips = [audioClip({
      id: "m1", loop: true, source_in: 0, source_out: 1_000_000, timeline_start: 0, duration_us: 3_000_000,
    })];
    trailingMusic.tracks[3].clips = [];
    trailingMusic.duration_us = 3_000_000;
    render(<TimelinePreview timeline={trailingMusic} assets={[asset, music]} />);
    const video = screen.getByLabelText("Timeline即时预览", { exact: true }) as HTMLVideoElement;
    fireEvent.loadedMetadata(video);
    video.currentTime = 1.2;
    fireEvent.timeUpdate(video);
    expect((screen.getByLabelText("时间轴播放位置") as HTMLInputElement).value).toBe("1000000");
    expect(screen.getByText("无视频区间 · 黑色背景")).toBeVisible();
  });

  it("resets the playhead when a different timeline is opened", () => {
    const first = previewTimeline();
    const { rerender } = render(<TimelinePreview timeline={first} assets={[asset]} />);
    const slider = screen.getByLabelText("时间轴播放位置") as HTMLInputElement;
    fireEvent.change(slider, { target: { value: "1000000" } });
    expect(slider.value).toBe("1000000");
    const other: Timeline = { ...first, id: "timeline-2", revision: 1 };
    rerender(<TimelinePreview timeline={other} assets={[asset]} />);
    expect(slider.value).toBe("0");
  });

  it("keeps the real WebAudio graph across StrictMode replay and cleans up on unmount", async () => {
    const events: string[] = [];
    const contexts: Array<{ state: string; close: ReturnType<typeof vi.fn> }> = [];
    const bound = new WeakSet<HTMLMediaElement>();
    class FakeAudioContext {
      state = "running";
      destination = {};
      resume = vi.fn().mockResolvedValue(undefined);
      close = vi.fn().mockImplementation(async () => {
        this.state = "closed";
        events.push("context-close");
      });
      constructor() { contexts.push(this); }
      createGain() {
        return {
          gain: { value: 1 },
          connect: vi.fn(() => { events.push("gain-connect"); }),
          disconnect: vi.fn(() => { events.push("gain-disconnect"); }),
        };
      }
      createMediaElementSource(media: HTMLMediaElement) {
        if (bound.has(media)) throw new Error("media already bound to a MediaElementSource");
        bound.add(media);
        return {
          connect: vi.fn(() => { events.push("source-connect"); }),
          disconnect: vi.fn(() => { events.push("source-disconnect"); }),
        };
      }
    }
    vi.stubGlobal("AudioContext", FakeAudioContext);
    const t = previewTimeline();
    t.tracks[2].clips = [audioClip({ id: "m1", volume: 1.5 })];
    const { unmount } = render(<StrictMode><TimelinePreview timeline={t} assets={[asset, music]} /></StrictMode>);
    await waitFor(() => expect(events[events.length - 1]).toBe("gain-connect"));
    expect(contexts).toHaveLength(1);
    expect(contexts[0].close).not.toHaveBeenCalled();
    const slider = screen.getByLabelText("时间轴播放位置") as HTMLInputElement;
    fireEvent.change(slider, { target: { value: "1500000" } });
    await waitFor(() => expect(events).toContain("gain-disconnect"));
    expect(events[events.length - 1]).toBe("gain-disconnect");
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(contexts[0].close).not.toHaveBeenCalled();
    fireEvent.change(slider, { target: { value: "0" } });
    await waitFor(() => expect(events[events.length - 1]).toBe("gain-connect"));
    expect(contexts).toHaveLength(1);
    unmount();
    await waitFor(() => expect(contexts[0].close).toHaveBeenCalledTimes(1));
    expect(events.filter((event) => event === "gain-disconnect").length).toBeGreaterThanOrEqual(2);
    expect(events[events.length - 1]).toBe("context-close");
  });

  it("never turns an early requestAnimationFrame timestamp into a negative playhead during gap playback", () => {
    const frames: FrameRequestCallback[] = [];
    vi.stubGlobal("requestAnimationFrame", vi.fn((callback: FrameRequestCallback) => {
      frames.push(callback);
      return frames.length;
    }));
    vi.stubGlobal("cancelAnimationFrame", vi.fn());
    vi.spyOn(performance, "now").mockReturnValue(5000);
    const t = previewTimeline();
    t.tracks[0].clips = [];
    t.tracks[3].clips = [];
    t.tracks[2].clips = [audioClip({ id: "m1", volume: 0.5, duration_us: 1_000_000 })];
    t.duration_us = 1_000_000;
    render(<TimelinePreview timeline={t} assets={[asset, music]} />);
    const audio = document.querySelector("audio");
    expect(audio).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "播放时间轴" }));
    expect(frames.length).toBeGreaterThan(0);
    act(() => frames[0](4999));
    expect(document.querySelector("audio")).toBe(audio);
    expect((screen.getByLabelText("时间轴播放位置") as HTMLInputElement).value).toBe("0");
  });

  it("snaps a gap playback tick to an upcoming video start instead of overshooting and rewinding", () => {
    const frames: FrameRequestCallback[] = [];
    vi.stubGlobal("requestAnimationFrame", vi.fn((callback: FrameRequestCallback) => {
      frames.push(callback);
      return frames.length;
    }));
    vi.stubGlobal("cancelAnimationFrame", vi.fn());
    vi.spyOn(performance, "now").mockReturnValue(1000);
    const t = previewTimeline();
    t.tracks[0].clips = [{
      ...t.tracks[0].clips[0],
      source_in: 0, source_out: 1_000_000, timeline_start: 2_000_000, duration_us: 1_000_000,
      playback_rate: { num: 1, den: 1 }, loop: false,
    }];
    t.tracks[2].clips = [];
    t.tracks[3].clips = [];
    t.duration_us = 3_000_000;
    render(<TimelinePreview timeline={t} assets={[asset]} />);
    fireEvent.click(screen.getByRole("button", { name: "播放时间轴" }));
    expect(frames.length).toBeGreaterThan(0);
    act(() => frames[0](3015));
    expect((screen.getByLabelText("时间轴播放位置") as HTMLInputElement).value).toBe("2000000");
    expect(screen.getByLabelText("Timeline即时预览", { exact: true })).toHaveAttribute("src", "/media/a1");
  });

  it("shows an explicit approximate-preview notice when WebAudio gain is unavailable", () => {
    const loud = previewTimeline();
    loud.tracks[2].clips = [audioClip({ id: "m1", volume: 1.5 })];
    const { rerender } = render(<TimelinePreview timeline={loud} assets={[asset, music]} />);
    expect(screen.getByRole("status")).toHaveTextContent("近似预览");
    expect(screen.getByRole("status")).toHaveTextContent("WebAudio");
    expect(screen.getByText(/近似预览（音量受限）/)).toBeVisible();
    const audio = document.querySelector("audio") as HTMLAudioElement;
    expect(audio.volume).toBe(1);
    const quiet: Timeline = {
      ...loud, revision: 4,
      tracks: loud.tracks.map((track) => track.id === "audio-music" ? {
        ...track, clips: [audioClip({ id: "m1", volume: 0.5 })],
      } : track),
    };
    rerender(<TimelinePreview timeline={quiet} assets={[asset, music]} />);
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(audio.volume).toBeCloseTo(0.5);
  });
});

describe("R031 ducking and normalization preview labeling", () => {
  it("labels a ducking-only timeline as rendered preview with low-res FFmpeg check, never immediate preview", () => {
    const ducked = previewTimeline();
    const effect = {
      registry_id: "ducking", version: 1,
      params: {
        enabled: true, threshold_db: -45, ratio: 8, attack_ms: 20,
        release_ms: 250, amount_db: 12,
      },
      keyframes: [],
    } as unknown as Effect;
    ducked.tracks[2].clips = [audioClip({ id: "m1", volume: 0.5, effects: [effect] })];
    render(<TimelinePreview timeline={ducked} assets={[asset, music]} />);
    const status = document.querySelector(".preview-revision");
    expect(status).not.toBeNull();
    expect(status).toHaveTextContent("渲染预览");
    expect(status).not.toHaveTextContent("即时预览");
    expect(status).toHaveTextContent(/低清.*核对/);
    expect(status).toHaveTextContent(/FFmpeg/);
  });

  it("labels a normalization-only timeline as rendered preview with low-res FFmpeg check, never immediate preview", () => {
    const normalized = previewTimeline() as Timeline & { audio_master: { normalization: string } };
    normalized.audio_master = { normalization: "normalize" };
    render(<TimelinePreview timeline={normalized} assets={[asset, music]} />);
    const status = document.querySelector(".preview-revision");
    expect(status).not.toBeNull();
    expect(status).toHaveTextContent("渲染预览");
    expect(status).not.toHaveTextContent("即时预览");
    expect(status).toHaveTextContent(/低清.*核对/);
    expect(status).toHaveTextContent(/FFmpeg/);
  });
});

describe("DU08 preview labels preserve visual-only and extended-render semantics", () => {
  it("keeps the DU06 visual-keyframe label without claiming audio fades", () => {
    const visual = previewTimeline();
    const transform = {
      registry_id: "transform", version: 1, params: { scale: 1 }, keyframes: [
        { property: "scale", time_us: 0, value: 1, interpolation: "linear", curve_start: 0, curve_end: 1 },
      ],
    } as unknown as Effect;
    visual.tracks[0].clips[0].effects = [transform];
    render(<TimelinePreview timeline={visual} assets={[asset]} />);
    const status = document.querySelector(".preview-revision");
    expect(status).toHaveTextContent("近似预览（关键帧）");
    expect(status).not.toHaveTextContent("音频淡化");
  });
});
