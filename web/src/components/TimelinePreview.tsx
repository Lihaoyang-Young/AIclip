import { useEffect, useMemo, useRef, useState } from "react";
import { Pause, Play } from "lucide-react";
import type { Asset, Timeline } from "../api/client";

const MICROS = 1_000_000;
type Clip = Timeline["tracks"][number]["clips"][number];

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

export function TimelinePreview({ timeline, assets }: { timeline: Timeline; assets: Asset[] }) {
  const [playhead, setPlayhead] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [proxyAssets, setProxyAssets] = useState<Set<string>>(new Set());
  const videoRef = useRef<HTMLVideoElement>(null);
  const audioRefs = useRef(new Map<string, HTMLAudioElement>());
  const videoClips = useMemo(() => timeline.tracks.filter((track) => track.kind === "video").flatMap((track) => track.clips).sort((a, b) => a.timeline_start - b.timeline_start), [timeline]);
  const audioClips = useMemo(() => timeline.tracks.filter((track) => track.kind === "audio").flatMap((track) => track.clips).filter((clip) => !clip.muted && clip.volume > 0), [timeline]);
  const subtitles = useMemo(() => timeline.tracks.filter((track) => track.kind === "subtitle").flatMap((track) => track.clips), [timeline]);
  const currentVideo = activeAt(videoClips, playhead);
  const currentAudio = audioClips.filter((clip) => clip.timeline_start <= playhead && playhead < clip.timeline_start + clip.duration_us);
  const currentSubtitles = subtitles.filter((clip) => clip.timeline_start <= playhead && playhead < clip.timeline_start + clip.duration_us);
  const currentAsset = assets.find((asset) => asset.asset_id === currentVideo?.asset_id);
  const currentProxy = currentAsset ? proxyAssets.has(currentAsset.asset_id) : false;

  useEffect(() => {
    setPlaying(false);
    setPlayhead((value) => Math.min(value, timeline.duration_us));
  }, [timeline.id, timeline.revision]);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || !currentVideo) return;
    const expected = expectedSourceTime(currentVideo, playhead) / MICROS;
    if (Math.abs(video.currentTime - expected) > 0.08) video.currentTime = expected;
    video.muted = true; // All IR audio, including linked original sound, is mixed by audio elements.
    video.playbackRate = currentVideo.playback_rate.num / currentVideo.playback_rate.den;
    if (playing) void video.play().catch(() => setPlaying(false));
    else video.pause();
  }, [currentVideo?.id, currentProxy, playhead, playing]);

  useEffect(() => {
    for (const [id, media] of audioRefs.current) {
      const clip = currentAudio.find((item) => item.id === id);
      if (!clip) {
        media.pause();
        continue;
      }
      const expected = expectedSourceTime(clip, playhead) / MICROS;
      if (Math.abs(media.currentTime - expected) > 0.08) media.currentTime = expected;
      media.volume = Math.min(1, clip.volume);
      media.playbackRate = clip.playback_rate.num / clip.playback_rate.den;
      media.muted = clip.muted;
      if (playing) void media.play().catch(() => setPlaying(false));
      else media.pause();
    }
  }, [playhead, playing, currentAudio.map((clip) => clip.id).join(":"), proxyAssets]);

  useEffect(() => {
    if (!playing || currentVideo) return;
    const origin = playhead;
    const started = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      const next = Math.min(timeline.duration_us, origin + Math.round((now - started) * 1000));
      setPlayhead(next);
      if (next >= timeline.duration_us) {
        setPlaying(false);
        return;
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, currentVideo?.id, timeline.id, timeline.revision]);

  function updateFromMedia(clip: Clip, sourceSeconds: number) {
    const sourceUs = Math.round(sourceSeconds * MICROS);
    let local = Math.round((sourceUs - clip.source_in) * clip.playback_rate.den / clip.playback_rate.num);
    if (clip.loop) {
      const sourceDuration = Math.round((clip.source_out - clip.source_in) * clip.playback_rate.den / clip.playback_rate.num);
      local = ((local % sourceDuration) + sourceDuration) % sourceDuration;
    }
    const next = clip.timeline_start + local;
    setPlayhead(Math.max(0, Math.min(timeline.duration_us, next)));
    if (next >= clip.timeline_start + clip.duration_us - 2_000) {
      const nextVideo = videoClips.find((item) => item.timeline_start >= clip.timeline_start + clip.duration_us);
      if (nextVideo) {
        const clipEnd = clip.timeline_start + clip.duration_us;
        setPlayhead(nextVideo.timeline_start === clipEnd ? nextVideo.timeline_start : clipEnd);
      } else if (!audioClips.some((item) => item.timeline_start + item.duration_us > next)) setPlaying(false);
    }
  }

  function togglePlayback() {
    if (timeline.duration_us <= 0) return;
    if (playhead >= timeline.duration_us) setPlayhead(0);
    setPlaying((value) => !value);
  }

  return (
    <div className="timeline-preview" aria-label="Timeline即时预览区域">
      {currentVideo && currentAsset ? (
        <video
          key={`${currentVideo.id}-${currentProxy ? "proxy" : "original"}`}
          ref={videoRef} className="asset-preview" playsInline preload="metadata" muted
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
        />
      ) : <div className="preview-gap"><span>{videoClips.length ? "无视频区间 · 黑色背景" : "先把视频加入时间轴"}</span></div>}
      <div className="subtitle-overlay" aria-live="off">{currentSubtitles.map((clip) => <p key={clip.id}>{clip.text}</p>)}</div>
      {currentAudio.map((clip) => {
        const asset = assets.find((item) => item.asset_id === clip.asset_id);
        if (!asset) return null;
        const useProxy = proxyAssets.has(asset.asset_id);
        return <audio
          key={`${clip.id}-${useProxy ? "proxy" : "original"}`}
          ref={(element) => { if (element) audioRefs.current.set(clip.id, element); else audioRefs.current.delete(clip.id); }}
          src={`${asset.media_url}${useProxy ? "?proxy=1" : ""}`} preload="auto" loop={clip.loop}
          onTimeUpdate={(event) => { if (!currentVideo) updateFromMedia(clip, event.currentTarget.currentTime); }}
          onEnded={() => { if (!currentVideo) updateFromMedia(clip, clip.source_out / MICROS); }}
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
      <span className="preview-revision">{currentProxy ? "代理即时预览" : "即时预览"} · Timeline revision {timeline.revision} · 不触发全片渲染</span>
    </div>
  );
}
