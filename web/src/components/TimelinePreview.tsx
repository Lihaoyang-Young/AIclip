import { useEffect, useMemo, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";
import type { Asset, Timeline } from "../api/client";
import { effectValues, parameter } from "../effects";
import { RenderedPreview } from "./RenderedPreview";

const MICROS = 1_000_000;
type Clip = Timeline["tracks"][number]["clips"][number];
type AudioGraph = {
  context: AudioContext;
  source: MediaElementAudioSourceNode;
  gain: GainNode;
  connected: boolean;
};

function audioContextAvailable(): boolean {
  if (typeof window === "undefined") return false;
  return Boolean(window.AudioContext ?? (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext);
}

function clock(value: number): string {
  const total = Math.max(0, value / MICROS);
  const minutes = Math.floor(total / 60);
  return `${String(minutes).padStart(2, "0")}:${(total - minutes * 60).toFixed(3).padStart(6, "0")}`;
}

function activeAt(clips: Clip[], time: number): Clip | undefined {
  return clips.find((clip) => clip.timeline_start <= time && time < clip.timeline_start + clip.duration_us);
}

function expectedSourceTime(clip: Clip, playhead: number): number {
  const local = Math.max(0, playhead - clip.timeline_start);
  let source = clip.source_in + Math.round(local * clip.playback_rate.num / clip.playback_rate.den);
  if (clip.loop) source = clip.source_in + ((source - clip.source_in) % (clip.source_out - clip.source_in));
  return Math.min(clip.source_out - 1, source);
}

export function TimelinePreview({ timeline, assets, onPlayheadChange }: { timeline: Timeline; assets: Asset[]; onPlayheadChange?: (playheadUs: number) => void }) {
  const [playhead, setPlayhead] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [proxyAssets, setProxyAssets] = useState<Set<string>>(new Set());
  const videoRef = useRef<HTMLVideoElement>(null);
  const surfaceRef = useRef<HTMLDivElement>(null);
  const [surfaceSize, setSurfaceSize] = useState<{ width: number; height: number } | null>(null);
  const audioRefs = useRef(new Map<string, HTMLAudioElement>());
  const audioRefCallbacks = useRef(new Map<string, (element: HTMLAudioElement | null) => void>());
  const routedAudio = useRef(new Map<string, HTMLAudioElement>());
  const audioGraphs = useRef(new WeakMap<HTMLAudioElement, AudioGraph | null>());
  const audioContextRef = useRef<AudioContext | null>(null);
  const closeTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const gainFallbackRef = useRef(!audioContextAvailable());
  const [gainFallback, setGainFallback] = useState(gainFallbackRef.current);
  const previousTimelineId = useRef(timeline.id);
  const videoClips = useMemo(() => timeline.tracks.filter((track) => track.kind === "video").flatMap((track) => track.clips).sort((a, b) => a.timeline_start - b.timeline_start), [timeline]);
  const audioClips = useMemo(() => timeline.tracks.filter((track) => track.kind === "audio").flatMap((track) => track.clips).filter((clip) => !clip.muted && clip.volume > 0), [timeline]);
  const subtitles = useMemo(() => timeline.tracks.filter((track) => track.kind === "subtitle").flatMap((track) => track.clips), [timeline]);
  const currentVideo = activeAt(videoClips, playhead);
  const currentAudio = audioClips.filter((clip) => clip.timeline_start <= playhead && playhead < clip.timeline_start + clip.duration_us);
  const currentSubtitles = subtitles.filter((clip) => clip.timeline_start <= playhead && playhead < clip.timeline_start + clip.duration_us);
  const currentAsset = assets.find((asset) => asset.asset_id === currentVideo?.asset_id);
  const currentProxy = currentAsset ? proxyAssets.has(currentAsset.asset_id) : false;
  const values = effectValues(currentVideo?.effects, playhead - (currentVideo?.timeline_start ?? 0));
  const visualApproximate = videoClips.some((clip) => (clip.effects ?? []).some((e) => ["transform", "fade_in", "fade_out"].includes(e.registry_id)));
  const audioApproximate = audioClips.some((clip) => (clip.effects ?? []).some((e) => ["volume", "fade_in", "fade_out"].includes(e.registry_id)));
  const hasAudioProcessing = timeline.audio_master?.normalization === "normalize"
    || audioClips.some((clip) => (clip.effects ?? []).some((e) => e.registry_id === "ducking"
      && (e.params as Record<string, unknown> | undefined)?.enabled !== false));
  const du08Rendered = timeline.tracks.filter((track) => track.kind === "video" && track.clips.length > 0).length > 1
    || (timeline.transitions ?? []).some((transition) => ["fade_white", "slide_left", "wipe_left", "zoom_in", "blur"].includes(transition.type))
    || videoClips.some((clip) => (clip.effects ?? []).some((effect) => ["rotate", "color", "blur"].includes(effect.registry_id)));
  const complex = du08Rendered
    || (timeline.transitions ?? []).some((t) => t.type === "cross_dissolve" || t.type === "fade_black")
    || hasAudioProcessing
    || timeline.tracks.some((track) => track.kind === "audio"
      && track.clips.some((clip) => (clip.effects ?? []).some((e) => e.registry_id === "fade_in" || e.registry_id === "fade_out")));
  useEffect(() => {
    const surface = surfaceRef.current;
    if (!surface || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      const aspect = (timeline.canvas?.width ?? 1280) / (timeline.canvas?.height ?? 720);
      const w = Math.min(width, height * aspect);
      setSurfaceSize({ width: w, height: w / aspect });
    });
    observer.observe(surface);
    return () => observer.disconnect();
  }, [timeline.canvas?.width, timeline.canvas?.height]);
  const gainLimitedVolume = gainFallback && timeline.tracks.some((track) => (
    track.kind === "audio" && track.clips.some((clip) => !clip.muted && (
      clip.volume > 1 || (clip.effects ?? []).some((e) => e.registry_id === "volume"
        && (parameter(e, "gain", 1) * clip.volume > 1 || (e.keyframes ?? []).some((p) => p.value * clip.volume > 1)))
    ))
  ));

  function ensureAudioContext(): AudioContext | null {
    if (closeTimerRef.current !== null) {
      clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
    if (audioContextRef.current) return audioContextRef.current;
    if (typeof window === "undefined") return null;
    const AudioContextCtor = window.AudioContext
      ?? (window as typeof window & { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AudioContextCtor) return null;
    try {
      audioContextRef.current = new AudioContextCtor();
      return audioContextRef.current;
    } catch {
      return null;
    }
  }

  function disconnectGraph(media: HTMLAudioElement): void {
    const graph = audioGraphs.current.get(media);
    if (!graph || !graph.connected) return;
    try {
      graph.source.disconnect();
    } catch {
      // Already disconnected.
    }
    try {
      graph.gain.disconnect();
    } catch {
      // Already disconnected.
    }
    graph.connected = false;
  }

  function audioRefFor(key: string, clipId: string): (element: HTMLAudioElement | null) => void {
    let callback = audioRefCallbacks.current.get(key);
    if (!callback) {
      let attached: HTMLAudioElement | null = null;
      callback = (element) => {
        if (element) {
          attached = element;
          audioRefs.current.set(clipId, element);
          return;
        }
        if (attached && audioRefs.current.get(clipId) === attached) {
          audioRefs.current.delete(clipId);
        }
        attached = null;
      };
      audioRefCallbacks.current.set(key, callback);
    }
    return callback;
  }

  function applyClipGain(media: HTMLAudioElement, volume: number): boolean {
    let graph = audioGraphs.current.get(media);
    if (graph === undefined) {
      const context = ensureAudioContext();
      if (context) {
        try {
          const gain = context.createGain();
          const source = context.createMediaElementSource(media);
          graph = { context, source, gain, connected: false };
        } catch {
          graph = null;
        }
      } else {
        graph = null;
      }
      audioGraphs.current.set(media, graph);
    }
    if (graph && graph.context.state !== "closed" && !graph.connected) {
      try {
        graph.source.connect(graph.gain);
        graph.gain.connect(graph.context.destination);
        graph.connected = true;
      } catch {
        graph.connected = false;
      }
    }
    if (graph && graph.connected) {
      // HTMLMediaElement.volume cannot exceed 1; IR volume is 0..4, so route through real WebAudio gain.
      graph.gain.gain.value = Math.max(0, Math.min(16, volume)); // Clip 0..4 × Registry gain 0..4
      media.volume = 1;
      return true;
    }
    media.volume = Math.min(1, Math.max(0, volume));
    if (!gainFallbackRef.current) {
      gainFallbackRef.current = true;
      setGainFallback(true);
    }
    return false;
  }

  useEffect(() => {
    if (closeTimerRef.current !== null) {
      clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
    return () => {
      if (closeTimerRef.current !== null) clearTimeout(closeTimerRef.current);
      // Defer closing so React StrictMode's setup-cleanup-setup replay cancels it; a real unmount
      // closes the context after DOM refs have disconnected their graphs.
      closeTimerRef.current = setTimeout(() => {
        closeTimerRef.current = null;
        for (const media of routedAudio.current.values()) disconnectGraph(media);
        routedAudio.current.clear();
        audioRefs.current.clear();
        const context = audioContextRef.current;
        audioContextRef.current = null;
        if (context && context.state !== "closed") void context.close().catch(() => undefined);
      }, 0);
    };
  }, []);

  useEffect(() => {
    onPlayheadChange?.(playhead);
  }, [playhead, onPlayheadChange]);

  useEffect(() => {
    setPlaying(false);
    if (previousTimelineId.current !== timeline.id) {
      previousTimelineId.current = timeline.id;
      setPlayhead(0);
    } else {
      setPlayhead((value) => Math.min(value, timeline.duration_us));
    }
  }, [timeline.id, timeline.revision, timeline.duration_us]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || !currentVideo) return;
    const expected = expectedSourceTime(currentVideo, playhead) / MICROS;
    if (Math.abs(video.currentTime - expected) > 0.08) video.currentTime = expected;
    video.muted = true; // All IR audio, including linked original sound, is mixed by audio elements.
    video.playbackRate = currentVideo.playback_rate.num / currentVideo.playback_rate.den;
    if (playing) {
      if (video.paused) void video.play().catch(() => setPlaying(false));
    } else if (!video.paused) {
      video.pause();
    }
  }, [currentVideo, currentProxy, playhead, playing, timeline.revision]);

  useEffect(() => {
    const routed = routedAudio.current;
    const activeIds = new Set<string>();
    for (const [id, media] of audioRefs.current) {
      const clip = currentAudio.find((item) => item.id === id);
      if (!clip) continue;
      activeIds.add(id);
      const previousMedia = routed.get(id);
      if (previousMedia && previousMedia !== media) {
        disconnectGraph(previousMedia);
        routed.delete(id);
      }
      const expected = expectedSourceTime(clip, playhead) / MICROS;
      if (Math.abs(media.currentTime - expected) > 0.08) media.currentTime = expected;
      media.playbackRate = clip.playback_rate.num / clip.playback_rate.den;
      media.muted = clip.muted;
      const effect = effectValues(clip.effects, playhead - clip.timeline_start);
      const gain = clip.volume * effect.gain * effect.opacity;
      if (applyClipGain(media, gain)) {
        routed.set(id, media);
      } else if (routed.get(id) === media) {
        disconnectGraph(media);
        routed.delete(id);
      }
      if (playing) {
        if (media.paused) void media.play().catch(() => setPlaying(false));
      } else if (!media.paused) {
        media.pause();
      }
    }
    for (const [id, media] of Array.from(routed)) {
      if (!activeIds.has(id) || audioRefs.current.get(id) !== media) {
        disconnectGraph(media);
        routed.delete(id);
      }
    }
  }, [playhead, playing, currentAudio, proxyAssets]);

  // When a video is active it is the playback clock; otherwise the timeline advances by wall clock.
  // Audio elements are always slaved to that clock, so a looping/selected-range audio timeupdate can
  // never rewind the playhead or skip a video gap.
  useEffect(() => {
    if (!playing) return;
    if (currentVideo) {
      const activeClip = currentVideo;
      let frame = 0;
      const tick = () => {
        const video = videoRef.current;
        if (video && !video.paused && !video.ended) updateFromMedia(activeClip, video.currentTime);
        frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
      return () => cancelAnimationFrame(frame);
    }
    const origin = playhead;
    const started = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      // rAF timestamps can be slightly earlier than the effect's performance.now() reading when the
      // frame already started; never let that produce a negative playhead (which unmounts active audio).
      const elapsed = Math.max(0, now - started);
      const next = Math.min(timeline.duration_us, origin + Math.round(elapsed * 1000));
      // Land exactly on an upcoming video's start instead of overshooting by a frame; otherwise the
      // video clock starts slightly behind the gap clock and the displayed playhead jumps backward.
      const upcomingVideo = videoClips.find((clip) => clip.timeline_start > origin && clip.timeline_start <= next);
      setPlayhead(upcomingVideo ? upcomingVideo.timeline_start : next);
      if (!upcomingVideo && next >= timeline.duration_us) {
        setPlaying(false);
        return;
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, currentVideo, timeline.id, timeline.revision, timeline.duration_us]);

  function updateFromMedia(clip: Clip, sourceSeconds: number) {
    const sourceUs = Math.round(sourceSeconds * MICROS);
    let local = Math.round((sourceUs - clip.source_in) * clip.playback_rate.den / clip.playback_rate.num);
    const clipEnd = clip.timeline_start + clip.duration_us;
    if (clip.loop) {
      const sourceDuration = Math.round((clip.source_out - clip.source_in) * clip.playback_rate.den / clip.playback_rate.num);
      if (sourceDuration > 0) local = ((local % sourceDuration) + sourceDuration) % sourceDuration;
    } else {
      local = Math.max(0, Math.min(clip.duration_us, local));
    }
    const next = clip.timeline_start + local;
    const boundedNext = Math.max(0, Math.min(timeline.duration_us, next));
    setPlayhead((current) => playing ? Math.max(current, boundedNext) : boundedNext);
    if (!clip.loop && next >= clipEnd && clipEnd >= timeline.duration_us) setPlaying(false);
  }

  function togglePlayback() {
    if (timeline.duration_us <= 0) return;
    if (playing) {
      setPlaying(false);
      return;
    }
    if (playhead >= timeline.duration_us) setPlayhead(0);
    if (audioClips.length > 0) {
      const context = ensureAudioContext();
      if (context && context.state === "suspended") void context.resume().catch(() => undefined);
    }
    setPlaying(true);
  }

  return (
    <div ref={surfaceRef} className="timeline-preview" aria-label="Timeline即时预览区域">
      {complex && <RenderedPreview key={`${timeline.id}:${timeline.revision}`} timeline={timeline} />}
      {currentVideo && currentAsset ? (
        <div className="preview-picture" style={{ width: surfaceSize?.width ?? "100%", height: surfaceSize?.height ?? "100%" }}>
        <video
          key={`${currentVideo.id}-${currentProxy ? "proxy" : "original"}`}
          ref={videoRef} className="asset-preview" playsInline preload="metadata" muted
          style={{ opacity: values.opacity,
            transform: `translate(${values.position_x * 100}%, ${values.position_y * 100}%) scale(${values.scale})`,
            clipPath: `inset(${values.crop_top * 100}% ${values.crop_right * 100}% ${values.crop_bottom * 100}% ${values.crop_left * 100}%)` }}
          src={`${currentAsset.media_url}${currentProxy ? "?proxy=1" : ""}`}
          aria-label="Timeline即时预览"
          onLoadedMetadata={(event) => {
            event.currentTarget.currentTime = expectedSourceTime(currentVideo, playhead) / MICROS;
            event.currentTarget.playbackRate = currentVideo.playback_rate.num / currentVideo.playback_rate.den;
            if (playing) void event.currentTarget.play().catch(() => setPlaying(false));
          }}
          onTimeUpdate={(event) => updateFromMedia(currentVideo, event.currentTarget.currentTime)}
          onEnded={() => updateFromMedia(currentVideo, currentVideo.source_out / MICROS)}
          onError={() => {
            if (!currentProxy) setProxyAssets((current) => new Set(current).add(currentAsset.asset_id));
            else setPlaying(false);
          }}
        /></div>
      ) : <div className="preview-gap"><span>{videoClips.length ? "无视频区间 · 黑色背景" : "先把视频加入时间轴"}</span></div>}
      <div className="subtitle-overlay" aria-live="off">{currentSubtitles.map((clip) => <p key={clip.id}>{clip.text}</p>)}</div>
      {currentAudio.map((clip) => {
        const asset = assets.find((item) => item.asset_id === clip.asset_id);
        if (!asset) return null;
        const useProxy = proxyAssets.has(asset.asset_id);
        const audioKey = `${clip.id}-${useProxy ? "proxy" : "original"}`;
        return <audio
          key={audioKey}
          data-clip-id={clip.id}
          ref={audioRefFor(audioKey, clip.id)}
          src={`${asset.media_url}${useProxy ? "?proxy=1" : ""}`} preload="auto" loop={clip.loop}
          onError={() => {
            if (asset.media_type === "video" && !useProxy) setProxyAssets((current) => new Set(current).add(asset.asset_id));
          }}
        />;
      })}
      <div className="preview-transport">
        <button type="button" className="icon-button" onClick={togglePlayback} aria-label={playing ? "暂停时间轴" : "播放时间轴"}>{playing ? <Pause size={18} /> : <Play size={18} />}</button>
        <input
          aria-label="时间轴播放位置" type="range" min={0} max={Math.max(1, timeline.duration_us)} step={1000}
          value={playhead} onChange={(event) => { setPlaying(false); setPlayhead(Number(event.target.value)); }}
        />
        <span>{clock(playhead)} / {clock(timeline.duration_us)}</span>
      </div>
      {gainLimitedVolume && <span className="preview-warning" role="status" style={{ position: "absolute", left: 12, bottom: 5, color: "#f0b95c", fontSize: 10 }}>近似预览：当前浏览器无 WebAudio 增益，超过 1 的音量按 1 近似预览</span>}
      <span className="preview-revision">{hasAudioProcessing ? "渲染预览（避让/归一化以FFmpeg为准）" : du08Rendered ? "渲染预览（扩展画面以FFmpeg为准）" : gainLimitedVolume ? "近似预览（音量受限）" : audioApproximate ? "近似预览（关键帧/音频淡化）" : visualApproximate ? "近似预览（关键帧）" : currentProxy ? "代理即时预览" : "即时预览"} · Timeline revision {timeline.revision} · {complex ? (du08Rendered ? "扩展效果、多层画面与精确音画请用上方低清渲染预览核对" : hasAudioProcessing ? "精确音画请用上方低清渲染预览核对（避让/归一化以FFmpeg为准）" : "渲染预览/精确音画请用上方低清渲染预览核对（避让/归一化以FFmpeg为准）") : "不触发全片渲染"}</span>
    </div>
  );
}
