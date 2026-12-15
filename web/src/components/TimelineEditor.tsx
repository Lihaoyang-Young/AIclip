import { useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { AlertCircle, ArrowLeft, ArrowRight, Captions, Download, LoaderCircle, Music2, Plus, RefreshCw, Scissors, Trash2, Video } from "lucide-react";
import {
  ApiError,
  createTimelineExport,
  editTimeline,
  getTimeline,
  type Asset,
  type Workspace,
} from "../api/client";
import type { Timeline, TimelineCommand, TimelineEnvelope } from "../api/contracts";

const MICROS = 1_000_000;
type Clip = Timeline["tracks"][number]["clips"][number];
type Track = Timeline["tracks"][number];
type LinkMode = "linked" | "current";

type Props = {
  workspace: Workspace;
  disabled: boolean;
  onRefresh: () => Promise<Workspace>;
  onBusyChange: (busy: boolean) => void;
  onPreview: () => void;
};

function seconds(value: number): string {
  return (value / MICROS).toFixed(3);
}

function micros(value: string): number {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return Number.NaN;
  const result = Math.round(parsed * MICROS);
  if (!Number.isSafeInteger(result) || result < 0) return Number.NaN;
  return result;
}

function timeLabel(value: number): string {
  const total = value / MICROS;
  const minutes = Math.floor(total / 60);
  const rest = total - minutes * 60;
  return `${String(minutes).padStart(2, "0")}:${rest.toFixed(3).padStart(6, "0")}`;
}

function assetName(assets: Asset[], id: string | null): string {
  return assets.find((asset) => asset.asset_id === id)?.display_name ?? "独立字幕";
}

function sortedClips(track: Track): Clip[] {
  return [...track.clips].sort((a, b) => a.timeline_start - b.timeline_start || a.id.localeCompare(b.id));
}

export function TimelineEditor({ workspace, disabled, onRefresh, onBusyChange, onPreview }: Props) {
  const [envelope, setEnvelope] = useState<TimelineEnvelope | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [assetId, setAssetId] = useState("");
  const [linkMode, setLinkMode] = useState<LinkMode>("linked");
  const [sourceIn, setSourceIn] = useState("0.000");
  const [sourceOut, setSourceOut] = useState("0.000");
  const [position, setPosition] = useState("0.000");
  const [clipEnd, setClipEnd] = useState("0.000");
  const [subtitleText, setSubtitleText] = useState("");
  const [subtitleStart, setSubtitleStart] = useState("0.000");
  const [subtitleEnd, setSubtitleEnd] = useState("1.000");
  const [newSubtitle, setNewSubtitle] = useState("");
  const [newSubtitleStart, setNewSubtitleStart] = useState("0.000");
  const [newSubtitleEnd, setNewSubtitleEnd] = useState("1.000");
  const [volume, setVolume] = useState("1");
  const [muted, setMuted] = useState(false);
  const [replaceAsset, setReplaceAsset] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [dragTime, setDragTime] = useState<number | null>(null);
  const requestSequence = useRef(0);
  const busyRef = useRef(false);

  const projectId = workspace.project.project_id;
  useEffect(() => {
    const controller = new AbortController();
    setEnvelope(null);
    setSelectedId(null);
    setLoadError(null);
    void getTimeline(projectId, controller.signal).then(async (loaded) => {
      if (controller.signal.aborted) return;
      setEnvelope(loaded);
      await onRefresh();
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setLoadError(cause instanceof Error ? cause.message : "无法读取Timeline。");
    });
    return () => controller.abort();
  }, [projectId, attempt]);

  useEffect(() => {
    if (workspace.timeline && (!envelope || workspace.timeline.revision > envelope.timeline.revision)) {
      setEnvelope({
        timeline: workspace.timeline,
        project_revision: workspace.project.project_revision,
        migrated: false,
      });
    }
  }, [workspace.timeline, workspace.project.project_revision]);

  const timeline = envelope?.timeline ?? null;
  const selected = useMemo(() => {
    if (!timeline || !selectedId) return null;
    for (const track of timeline.tracks) {
      const clip = track.clips.find((item) => item.id === selectedId);
      if (clip) return { track, clip };
    }
    return null;
  }, [timeline, selectedId]);

  useEffect(() => {
    if (!selected) return;
    setSourceIn(seconds(selected.clip.source_in));
    setSourceOut(seconds(selected.clip.source_out));
    setPosition(seconds(selected.clip.timeline_start));
    setClipEnd(seconds(selected.clip.timeline_start + selected.clip.duration_us));
    setSubtitleText(selected.clip.text ?? "");
    setSubtitleStart(seconds(selected.clip.timeline_start));
    setSubtitleEnd(seconds(selected.clip.timeline_start + selected.clip.duration_us));
    setVolume(String(selected.clip.volume));
    setMuted(selected.clip.muted);
    setReplaceAsset("");
  }, [selectedId, timeline?.revision]);

  async function run(commands: TimelineCommand[], label: string): Promise<boolean> {
    if (!envelope || busy || busyRef.current) return false;
    if (commands.some((command) => Object.values(command).some((value) => typeof value === "number" && !Number.isFinite(value)))) {
      setError("时间必须是有限、非负且可安全表示的数字。");
      return false;
    }
    const sequence = ++requestSequence.current;
    busyRef.current = true;
    setBusy(true);
    onBusyChange(true);
    setError(null);
    setNotice(null);
    try {
      const result = await editTimeline(projectId, {
        timeline_id: envelope.timeline.id,
        expected_revision: envelope.timeline.revision,
        idempotency_key: `timeline-${crypto.randomUUID()}`,
        commands,
      });
      if (sequence !== requestSequence.current) return false;
      setEnvelope({
        timeline: result.timeline,
        project_revision: result.project_revision,
        migrated: false,
      });
      setNotice(result.changes.map((change) => change.summary).join("；") || label);
      onPreview();
      await onRefresh();
      return true;
    } catch (cause) {
      const conflict = cause instanceof ApiError && cause.status === 409;
      setError(`${cause instanceof Error ? cause.message : "编辑失败，请重试。"}${conflict ? " 草稿仍保留；请载入最新版本后重新提交。" : ""}`);
      return false;
    } finally {
      if (sequence === requestSequence.current) {
        busyRef.current = false;
        setBusy(false);
        onBusyChange(false);
      }
    }
  }

  async function addAsset() {
    const asset = workspace.assets.find((item) => item.asset_id === assetId);
    if (!asset) return;
    const trackId = asset.media_type === "audio" ? "audio-music" : "video-v1";
    await run([{ type: "add_clip", track_id: trackId, asset_id: asset.asset_id, loop: false }], "已加入素材");
  }

  async function exportCurrent() {
    if (!envelope || busy || busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    onBusyChange(true);
    setError(null);
    try {
      await createTimelineExport(projectId, {
        timeline_id: envelope.timeline.id,
        expected_revision: envelope.timeline.revision,
        idempotency_key: `export-${crypto.randomUUID()}`,
      });
      setNotice(`已创建 revision ${envelope.timeline.revision} 的真实 FFmpeg 导出任务。`);
      await onRefresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "导出失败，请重试。");
    } finally {
      busyRef.current = false;
      setBusy(false);
      onBusyChange(false);
    }
  }

  function dropClip(event: DragEvent<HTMLDivElement>, track: Track) {
    event.preventDefault();
    setDragTime(null);
    if (!timeline || timeline.duration_us <= 0) return;
    const id = event.dataTransfer.getData("application/x-aiclip-clip");
    const clip = track.clips.find((item) => item.id === id);
    if (!clip) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const ratio = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
    const raw = Math.round(ratio * timeline.duration_us);
    const frame = Math.round(raw * timeline.fps.num / (MICROS * timeline.fps.den));
    const start = Math.round(frame * MICROS * timeline.fps.den / timeline.fps.num);
    void run([{ type: "move_clip", clip_id: id, timeline_start: start, link_mode: track.role === "video" || track.role === "original" ? linkMode : "current" }], "已拖动片段");
  }

  const controlsDisabled = disabled || busy || !envelope;
  const videoTrack = timeline?.tracks.find((track) => track.role === "video");
  const hasVideo = Boolean(videoTrack?.clips.length);
  const videoIndex = selected && videoTrack ? sortedClips(videoTrack).findIndex((clip) => clip.id === selected.clip.id) : -1;

  return (
    <section className="timeline-panel timeline-editor" aria-label="多轨时间轴">
      <div className="timeline-toolbar">
        <div><h2>多轨时间轴</h2><span>{timeline ? `${timeline.tracks.reduce((sum, track) => sum + track.clips.length, 0)} 个片段 · Timeline revision ${timeline.revision}` : "正在初始化"}</span></div>
        <div className="timeline-actions">
          <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => setAttempt((value) => value + 1)}><RefreshCw size={14} />载入最新</button>
          <button className="button button-primary" type="button" disabled={controlsDisabled || !hasVideo} onClick={() => void exportCurrent()}><Download size={14} />导出当前 Timeline</button>
          <span className="timeline-duration">总时长 {timeline ? timeLabel(timeline.duration_us) : "00:00.000"}</span>
        </div>
      </div>
      {loadError && <div className="timeline-message is-error" role="alert"><AlertCircle size={15} />{loadError}<button type="button" onClick={() => setAttempt((value) => value + 1)}>重试</button></div>}
      {error && <div className="timeline-message is-error" role="alert"><AlertCircle size={15} />{error}</div>}
      {notice && <div className="timeline-message" role="status">{notice}</div>}
      {!timeline && !loadError && <div className="timeline-loading" role="status"><LoaderCircle className="spin" size={17} />正在读取或一次转换旧剪辑计划</div>}
      {timeline && (
        <>
          <div className="timeline-add-bar">
            <label>选择素材<select aria-label="选择素材" value={assetId} disabled={controlsDisabled} onChange={(event) => setAssetId(event.target.value)}>
              <option value="">请选择视频或音频</option>
              {workspace.assets.map((asset) => <option key={asset.asset_id} value={asset.asset_id}>{asset.display_name}（{asset.media_type === "audio" ? "音频" : "视频"}）</option>)}
            </select></label>
            <button className="button button-secondary" type="button" disabled={controlsDisabled || !assetId} onClick={() => void addAsset()}><Plus size={14} />加入时间轴</button>
            <label>联动规则<select aria-label="联动规则" value={linkMode} disabled={controlsDisabled} onChange={(event) => setLinkMode(event.target.value as LinkMode)}>
              <option value="linked">保持音画/源字幕联动</option><option value="current">仅编辑当前轨</option>
            </select></label>
            <span>删除保留空隙；排序紧密重排；独立音乐和改时字幕不被暗中推动。</span>
          </div>
          <div className="timeline-content timeline-real-content">
            <div className="track-labels">
              <div className="ruler-label">轨 / Clip</div>
              {timeline.tracks.map((track) => <div key={track.id}>{track.kind === "video" ? <Video size={15} /> : track.kind === "audio" ? <Music2 size={15} /> : <Captions size={15} />}<span>{track.name}</span></div>)}
            </div>
            <div className="tracks-area">
              <div className="time-ruler">{[0, 0.25, 0.5, 0.75, 1].map((ratio) => <span key={ratio}>{timeLabel(Math.round(timeline.duration_us * ratio))}</span>)}</div>
              {timeline.tracks.map((track) => (
                <div
                  className={`track track-${track.kind}`} key={track.id} data-track-id={track.id}
                  onDragOver={(event) => {
                    event.preventDefault();
                    const rect = event.currentTarget.getBoundingClientRect();
                    setDragTime(Math.round(Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width)) * timeline.duration_us));
                  }}
                  onDragLeave={() => setDragTime(null)} onDrop={(event) => dropClip(event, track)}
                >
                  {sortedClips(track).map((clip) => {
                    const left = timeline.duration_us ? clip.timeline_start / timeline.duration_us * 100 : 0;
                    const width = timeline.duration_us ? clip.duration_us / timeline.duration_us * 100 : 100;
                    const label = `${track.name} ${clip.text ?? assetName(workspace.assets, clip.asset_id)} ${seconds(clip.timeline_start)}秒`;
                    return <button
                      type="button" className={`timeline-clip ${selectedId === clip.id ? "is-selected" : ""}`}
                      key={clip.id} draggable={!controlsDisabled && !clip.locked} aria-label={label} aria-pressed={selectedId === clip.id}
                      style={{ left: `${left}%`, width: `${Math.max(3, width)}%` }}
                      onClick={() => { setSelectedId(clip.id); onPreview(); }}
                      onDragStart={(event) => { event.dataTransfer.setData("application/x-aiclip-clip", clip.id); event.dataTransfer.effectAllowed = "move"; setSelectedId(clip.id); }}
                    ><span>{clip.text ?? assetName(workspace.assets, clip.asset_id)}</span><small>{timeLabel(clip.timeline_start)} · {seconds(clip.duration_us)}s</small></button>;
                  })}
                  {dragTime !== null && <span className="drag-time">移动到 {timeLabel(dragTime)}</span>}
                </div>
              ))}
            </div>
          </div>
          {selected && (
            <div className="clip-inspector">
              <div className="inspector-heading"><Scissors size={16} /><strong>{selected.track.name} · {selected.clip.text ?? assetName(workspace.assets, selected.clip.asset_id)}</strong><code>{selected.clip.id}</code></div>
              {selected.track.kind !== "subtitle" && (
                <div className="inspector-grid">
                  <label>保留原片从（秒）<input aria-label="保留原片从（秒）" type="number" min={0} step={0.001} value={sourceIn} disabled={controlsDisabled} onChange={(event) => setSourceIn(event.target.value)} /></label>
                  <label>到（秒）<input aria-label="到（秒）" type="number" min={0} step={0.001} value={sourceOut} disabled={controlsDisabled} onChange={(event) => setSourceOut(event.target.value)} /></label>
                  <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void run([{ type: "trim_clip", clip_id: selected.clip.id, source_in: micros(sourceIn), source_out: micros(sourceOut), link_mode: linkMode }], "已裁切")}>保存裁切</button>
                  <label>成片位置（秒）<input aria-label="成片位置（秒）" type="number" min={0} step={0.001} value={position} disabled={controlsDisabled} onChange={(event) => setPosition(event.target.value)} /></label>
                  <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void run([{ type: "move_clip", clip_id: selected.clip.id, timeline_start: micros(position), link_mode: linkMode }], "已移动")}>保存位置</button>
                  {selected.clip.loop && <>
                    <label>循环片段结束（秒）<input aria-label="循环片段结束（秒）" type="number" min={0} step={0.001} value={clipEnd} disabled={controlsDisabled} onChange={(event) => setClipEnd(event.target.value)} /></label>
                    <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void run([{ type: "trim_clip", clip_id: selected.clip.id, timeline_end_us: micros(clipEnd), link_mode: "current" }], "已调整音乐长度")}>保存音乐长度</button>
                  </>}
                </div>
              )}
              {selected.track.kind === "subtitle" && <div className="subtitle-editor">
                <label>字幕文字<textarea aria-label="字幕文字" rows={2} value={subtitleText} disabled={controlsDisabled} onChange={(event) => setSubtitleText(event.target.value)} /></label>
                <label>字幕开始（秒）<input aria-label="字幕开始（秒）" type="number" min={0} step={0.001} value={subtitleStart} disabled={controlsDisabled} onChange={(event) => setSubtitleStart(event.target.value)} /></label>
                <label>字幕结束（秒）<input aria-label="字幕结束（秒）" type="number" min={0} step={0.001} value={subtitleEnd} disabled={controlsDisabled} onChange={(event) => setSubtitleEnd(event.target.value)} /></label>
                <button className="button button-secondary" type="button" disabled={controlsDisabled || !subtitleText.trim()} onClick={() => void run([{ type: "subtitle", clip_id: selected.clip.id, text: subtitleText, timeline_start: micros(subtitleStart), timeline_end: micros(subtitleEnd) }], "已修改字幕")}>保存字幕（改时会解除联动）</button>
              </div>}
              {selected.track.kind === "audio" && <div className="audio-editor">
                <label>音量（0–2）<input aria-label="音量（0–2）" type="number" min={0} max={2} step={0.05} value={volume} disabled={controlsDisabled} onChange={(event) => setVolume(event.target.value)} /></label>
                <label className="mute-control"><input type="checkbox" checked={muted} disabled={controlsDisabled} onChange={(event) => setMuted(event.target.checked)} />静音此片段</label>
                <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void run([{ type: "set_audio", clip_id: selected.clip.id, volume: Number(volume), muted }], "已调整声音")}>保存声音</button>
              </div>}
              <div className="clip-command-row">
                {selected.track.role === "video" && <>
                  <button className="button button-quiet" type="button" aria-label="前移片段" disabled={controlsDisabled || videoIndex <= 0} onClick={() => void run([{ type: "reorder_clip", clip_id: selected.clip.id, target_index: videoIndex - 1 }], "已前移")}><ArrowLeft size={14} />前移</button>
                  <button className="button button-quiet" type="button" aria-label="后移片段" disabled={controlsDisabled || videoIndex < 0 || videoIndex >= (videoTrack?.clips.length ?? 0) - 1} onClick={() => void run([{ type: "reorder_clip", clip_id: selected.clip.id, target_index: videoIndex + 1 }], "已后移")}><ArrowRight size={14} />后移</button>
                </>}
                {(selected.track.role === "video" || selected.track.role === "music") && <>
                  <label>替换为<select aria-label="替换为" value={replaceAsset} disabled={controlsDisabled} onChange={(event) => setReplaceAsset(event.target.value)}><option value="">选择同类素材</option>{workspace.assets.filter((asset) => selected.track.role === "video" ? asset.media_type === "video" : asset.media_type === "audio").map((asset) => <option key={asset.asset_id} value={asset.asset_id}>{asset.display_name}</option>)}</select></label>
                  <button className="button button-secondary" type="button" disabled={controlsDisabled || !replaceAsset} onClick={() => void run([{ type: "replace_clip", clip_id: selected.clip.id, asset_id: replaceAsset, link_mode: linkMode }], "已替换")}>替换片段</button>
                </>}
                <button className="button button-danger-quiet" type="button" disabled={controlsDisabled} onClick={() => {
                  if (window.confirm(`删除“${selected.clip.text ?? assetName(workspace.assets, selected.clip.asset_id)}”？${linkMode === "linked" && selected.clip.linked_group_id ? "其联动原声和源字幕也会删除；" : "仅删除当前轨；"}不会删除原片。`)) {
                    void run([{ type: "delete_clip", clip_id: selected.clip.id, link_mode: linkMode }], "已删除");
                  }
                }}><Trash2 size={14} />删除片段</button>
              </div>
            </div>
          )}
          <form className="new-subtitle-form" onSubmit={(event) => {
            event.preventDefault();
            void run([{ type: "subtitle", text: newSubtitle, timeline_start: micros(newSubtitleStart), timeline_end: micros(newSubtitleEnd) }], "已添加字幕").then((saved) => { if (saved) setNewSubtitle(""); });
          }}>
            <Captions size={15} /><label>新字幕<textarea aria-label="新字幕" rows={1} value={newSubtitle} disabled={controlsDisabled} onChange={(event) => setNewSubtitle(event.target.value)} placeholder="输入一句要显示的文字" /></label>
            <label>开始秒<input aria-label="新字幕开始秒" type="number" min={0} step={0.001} value={newSubtitleStart} disabled={controlsDisabled} onChange={(event) => setNewSubtitleStart(event.target.value)} /></label>
            <label>结束秒<input aria-label="新字幕结束秒" type="number" min={0} step={0.001} value={newSubtitleEnd} disabled={controlsDisabled} onChange={(event) => setNewSubtitleEnd(event.target.value)} /></label>
            <button className="button button-secondary" type="submit" disabled={controlsDisabled || !newSubtitle.trim()}>添加字幕</button>
          </form>
        </>
      )}
    </section>
  );
}
