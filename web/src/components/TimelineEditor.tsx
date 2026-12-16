import { useEffect, useLayoutEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { AlertCircle, ArrowLeft, ArrowRight, Captions, Download, LoaderCircle, Music2, Plus, RefreshCw, RotateCcw, RotateCw, Scissors, Trash2, Video } from "lucide-react";
import {
  ApiError,
  createTimelineExport,
  editTimeline,
  getTimeline,
  getTimelineHistory,
  previewTimelineCommands,
  workspaceEffectRegistry,
  recoverTimelineSubtitles,
  type Asset,
  type Workspace,
} from "../api/client";
import type { Timeline, TimelineCommand, TimelineEnvelope, TimelineHistoryResponse } from "../api/contracts";
import { EffectsInspector } from "./EffectsInspector";
import { NormalizationConsent } from "./NormalizationConsent";

const MICROS = 1_000_000;
type Clip = Timeline["tracks"][number]["clips"][number];
type Track = Timeline["tracks"][number];
type LinkMode = "linked" | "current";
type InspectorDraft = {
  clipId: string;
  sourceIn: string;
  sourceOut: string;
  position: string;
  clipEnd: string;
  subtitleText: string;
  subtitleStart: string;
  subtitleEnd: string;
  volume: string;
  muted: boolean;
  fadeIn: string;
  fadeOut: string;
  crossfade: string;
  replaceAsset: string;
};

export type TimelineSelection = {
  clipId: string;
  trackId: string;
  trackName: string;
  clipLabel: string;
};

type Props = {
  workspace: Workspace;
  disabled: boolean;
  onRefresh: () => Promise<Workspace>;
  onBusyChange: (busy: boolean) => void;
  onPreview: () => void;
  onSelectionChange?: (selection: TimelineSelection | null) => void;
};

type DuckDraft = {
  enabled: boolean;
  thresholdDb: string;
  ratio: string;
  attackMs: string;
  releaseMs: string;
  amountDb: string;
};

const DUCK_DEFAULTS: DuckDraft = {
  enabled: true, thresholdDb: "-30", ratio: "4", attackMs: "20", releaseMs: "250", amountDb: "12",
};

function duckDraftFor(clip: Clip | undefined): DuckDraft {
  const effect = clip?.effects?.find((item) => item.registry_id === "ducking");
  if (!effect) return { ...DUCK_DEFAULTS };
  const p = (effect.params ?? {}) as Record<string, unknown>;
  return {
    enabled: p.enabled !== false,
    thresholdDb: String(p.threshold_db ?? -30),
    ratio: String(p.ratio ?? 4),
    attackMs: String(p.attack_ms ?? 20),
    releaseMs: String(p.release_ms ?? 250),
    amountDb: String(p.amount_db ?? 12),
  };
}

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

function microsFromInput(value: string, original: number): number {
  return value === seconds(original) ? original : micros(value);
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

function fadeParameters(clip: Clip, registryId: "fade_in" | "fade_out"): { startUs: number; durationUs: number } | null {
  const effect = clip.effects?.find((item) => item.registry_id === registryId);
  if (!effect) return null;
  const params = effect.params as Record<string, unknown> | undefined;
  const durationUs = Number(params?.duration_us ?? 1_000_000);
  const startUs = Number(params?.start_us ?? 0);
  return Number.isFinite(startUs) && Number.isFinite(durationUs) && durationUs >= 0
    ? { startUs, durationUs } : null;
}

function fadeSeconds(clip: Clip, registryId: "fade_in" | "fade_out"): string {
  const existing = fadeParameters(clip, registryId);
  return existing && existing.durationUs > 0 ? seconds(existing.durationUs) : "0.000";
}

function hasNonBoundaryFade(clip: Clip): boolean {
  return (["fade_in", "fade_out"] as const).some((registryId) => {
    const existing = fadeParameters(clip, registryId);
    if (!existing || existing.durationUs <= 0) return false;
    const boundaryStart = registryId === "fade_in" ? 0 : clip.duration_us - existing.durationUs;
    return existing.startUs !== boundaryStart;
  });
}

function audioFadeCommands(clip: Clip, fadeIn: string, fadeOut: string): { commands: TimelineCommand[]; error?: string } {
  const fadeInUs = micros(fadeIn);
  const fadeOutUs = micros(fadeOut);
  if (!Number.isSafeInteger(fadeInUs) || !Number.isSafeInteger(fadeOutUs) || fadeInUs < 0 || fadeOutUs < 0) {
    return { commands: [], error: "淡入淡出时长必须是非负有限秒数。" };
  }
  if (fadeInUs > clip.duration_us || fadeOutUs > clip.duration_us) {
    return { commands: [], error: "淡入或淡出时长不能超过片段时长。" };
  }
  const commands: TimelineCommand[] = [];
  for (const [registryId, duration] of [["fade_in", fadeInUs], ["fade_out", fadeOutUs]] as const) {
    const existing = fadeParameters(clip, registryId);
    if (duration === 0) {
      if (existing) commands.push({ type: "remove_effect", clip_id: clip.id, registry_id: registryId });
      continue;
    }
    const boundaryStart = registryId === "fade_in" ? 0 : clip.duration_us - duration;
    // Preserve an externally-authored non-boundary start when its duration is unchanged.
    const startUs = existing && existing.durationUs === duration ? existing.startUs : boundaryStart;
    if (existing && existing.startUs === startUs && existing.durationUs === duration) continue;
    commands.push({
      type: "set_effect", clip_id: clip.id,
      effect: { registry_id: registryId, version: 1, params: { start_us: startUs, duration_us: duration }, keyframes: [] },
    });
  }
  return { commands };
}

function sortedClips(track: Track): Clip[] {
  return [...track.clips].sort((a, b) => a.timeline_start - b.timeline_start || a.id.localeCompare(b.id));
}

function recoveryErrorMessage(cause: unknown): string {
  const base = cause instanceof Error ? cause.message : "恢复旧计划字幕失败，请重试。";
  const preserved = "当前旧计划字幕仍待恢复，现有手改和草稿仍保留。";
  if (cause instanceof ApiError) {
    if (cause.status === 404) return `${base} ${preserved}请确认项目仍存在且当前账号可访问后重试。`;
    if (cause.status === 409) return `${base} ${preserved}请按提示在“素材准备”确认开剪或载入最新版本后重试。`;
  }
  return `${base} ${preserved}`;
}

export function TimelineEditor({ workspace, disabled, onRefresh, onBusyChange, onPreview, onSelectionChange }: Props) {
  const [envelope, setEnvelope] = useState<TimelineEnvelope | null>(null);
  const [history, setHistory] = useState<TimelineHistoryResponse | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [assetId, setAssetId] = useState("");
  const [targetTrack, setTargetTrack] = useState("video-v1");
  const [audioMode, setAudioMode] = useState<"linked" | "muted" | "none">("linked");
  const [playbackRate, setPlaybackRate] = useState("1");
  const [layerOrder, setLayerOrder] = useState("0");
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
  const [fadeIn, setFadeIn] = useState("0.000");
  const [fadeOut, setFadeOut] = useState("0.000");
  const [crossfade, setCrossfade] = useState("");
  const [replaceAsset, setReplaceAsset] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [duckDraft, setDuckDraft] = useState<DuckDraft>({ ...DUCK_DEFAULTS });
  const [showExportConsent, setShowExportConsent] = useState(false);
  const [dragTime, setDragTime] = useState<number | null>(null);
  const [conflictDraft, setConflictDraft] = useState<InspectorDraft | null>(null);
  const conflictDraftRef = useRef<InspectorDraft | null>(null);
  const requestSequence = useRef(0);
  const initSequence = useRef(0);
  const busyRef = useRef(false);
  const inspectorDirtyRef = useRef(false);
  const loadedSelectionRef = useRef<string | null>(null);

  const projectId = workspace.project.project_id;
  useLayoutEffect(() => {
    conflictDraftRef.current = null;
    setConflictDraft(null);
  }, [projectId]);
  useLayoutEffect(() => {
    const controller = new AbortController();
    const initId = ++initSequence.current;
    let ownsInitialization = true;
    setEnvelope(null);
    setSelectedId(null);
    setLoadError(null);
    setError(null);
    setNotice(null);
    busyRef.current = true;
    setBusy(true);
    onBusyChange(true);
    void getTimeline(projectId, controller.signal).then(async (loaded) => {
      if (controller.signal.aborted) return;
      const draft = conflictDraftRef.current;
      if (draft) {
        const stillExists = loaded.timeline.tracks.some((track) => track.clips.some((item) => item.id === draft.clipId));
        if (stillExists) {
          setNotice(`已载入最新 Timeline revision ${loaded.timeline.revision}；已保留所选片段的冲突草稿，请重新选择该片段核对后提交。`);
        } else {
          conflictDraftRef.current = null;
          setConflictDraft(null);
          setNotice(`已载入最新 Timeline revision ${loaded.timeline.revision}；冲突草稿对应的片段已不存在。`);
        }
      }
      setEnvelope(loaded);
      setHistory(loaded.history ?? null);
      await onRefresh();
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setLoadError(cause instanceof Error ? cause.message : "无法读取Timeline。");
    }).finally(() => {
      if (controller.signal.aborted || initSequence.current !== initId || !ownsInitialization) return;
      ownsInitialization = false;
      busyRef.current = false;
      setBusy(false);
      onBusyChange(false);
    });
    return () => {
      controller.abort();
      if (ownsInitialization && initSequence.current === initId) {
        ownsInitialization = false;
        busyRef.current = false;
        onBusyChange(false);
      }
    };
  }, [projectId, attempt]);

  useEffect(() => {
    if (workspace.timeline && (!envelope || workspace.timeline.revision > envelope.timeline.revision)) {
      const nextRevision = workspace.timeline.revision;
      setEnvelope({
        timeline: workspace.timeline,
        project_revision: workspace.project.project_revision,
        migrated: false,
      });
      void getTimelineHistory(projectId).then((loaded) => {
        if (loaded.revision >= nextRevision) setHistory(loaded);
      }).catch(() => undefined);
    }
  }, [workspace.timeline, workspace.project.project_revision, projectId, envelope]);

  const timeline = useMemo(() => {
    if (workspace.timeline && (!envelope || workspace.timeline.revision > envelope.timeline.revision)) {
      return workspace.timeline;
    }
    return envelope?.timeline ?? null;
  }, [workspace.timeline, envelope]);
  const selected = useMemo(() => {
    if (!timeline || !selectedId) return null;
    for (const track of timeline.tracks) {
      const clip = track.clips.find((item) => item.id === selectedId);
      if (clip) return { track, clip };
    }
    return null;
  }, [timeline, selectedId]);

  useEffect(() => {
    if (!onSelectionChange) return;
    if (!selected) {
      onSelectionChange(null);
      return;
    }
    onSelectionChange({
      clipId: selected.clip.id,
      trackId: selected.track.id,
      trackName: selected.track.name,
      clipLabel: selected.clip.text ?? assetName(workspace.assets, selected.clip.asset_id),
    });
  }, [selected?.clip.id, selected?.track.id, selected?.clip.text, selected?.clip.asset_id, selected?.track.name, workspace.assets, onSelectionChange]);

  useEffect(() => () => {
    onSelectionChange?.(null);
  }, [projectId, onSelectionChange]);

  useEffect(() => {
    if (!selected) {
      loadedSelectionRef.current = null;
      inspectorDirtyRef.current = false;
      return;
    }
    const draft = conflictDraft && conflictDraft.clipId === selected.clip.id ? conflictDraft : null;
    const sameSelection = loadedSelectionRef.current === selected.clip.id;
    if (!draft && sameSelection && inspectorDirtyRef.current) return; // keep local draft across external revision refresh
    loadedSelectionRef.current = selected.clip.id;
    if (draft) {
      inspectorDirtyRef.current = true;
      setSourceIn(draft.sourceIn);
      setSourceOut(draft.sourceOut);
      setPosition(draft.position);
      setClipEnd(draft.clipEnd);
      setSubtitleText(draft.subtitleText);
      setSubtitleStart(draft.subtitleStart);
      setSubtitleEnd(draft.subtitleEnd);
      setVolume(draft.volume);
      setMuted(draft.muted);
      setFadeIn(draft.fadeIn);
      setFadeOut(draft.fadeOut);
      setCrossfade(draft.crossfade);
      setReplaceAsset(draft.replaceAsset);
      return;
    }
    setSourceIn(seconds(selected.clip.source_in));
    setSourceOut(seconds(selected.clip.source_out));
    setPosition(seconds(selected.clip.timeline_start));
    setClipEnd(seconds(selected.clip.timeline_start + selected.clip.duration_us));
    setSubtitleText(selected.clip.text ?? "");
    setSubtitleStart(seconds(selected.clip.timeline_start));
    setSubtitleEnd(seconds(selected.clip.timeline_start + selected.clip.duration_us));
    setVolume(String(selected.clip.volume));
    setPlaybackRate(String(selected.clip.playback_rate.num / selected.clip.playback_rate.den));
    setLayerOrder(String(selected.track.z_order));
    setMuted(selected.clip.muted);
    setFadeIn(fadeSeconds(selected.clip, "fade_in"));
    setFadeOut(fadeSeconds(selected.clip, "fade_out"));
    const orderedAudio = selected.track.kind === "audio" ? sortedClips(selected.track) : [];
    const nextAudio = orderedAudio[orderedAudio.findIndex((clip) => clip.id === selected.clip.id) + 1];
    const overlap = nextAudio ? selected.clip.timeline_start + selected.clip.duration_us - nextAudio.timeline_start : 0;
    setCrossfade(nextAudio && overlap > 0 && overlap < Math.min(selected.clip.duration_us, nextAudio.duration_us)
      ? seconds(overlap) : "");
    setReplaceAsset("");
    setDuckDraft(duckDraftFor(selected.clip));
    inspectorDirtyRef.current = false;
  }, [selectedId, timeline?.revision, conflictDraft]);

  async function run(commands: TimelineCommand[], label: string): Promise<boolean> {
    if (!timeline || busy || busyRef.current) return false;
    if (commands.some((command) => Object.values(command).some((value) => typeof value === "number" && !Number.isFinite(value)))) {
      setError("时间必须是有限、非负且可安全表示的数字。");
      return false;
    }
    const draft: InspectorDraft | null = selected ? {
      clipId: selected.clip.id,
      sourceIn, sourceOut, position, clipEnd, subtitleText, subtitleStart, subtitleEnd, volume, muted,
      fadeIn, fadeOut, crossfade, replaceAsset,
    } : null;
    const sequence = ++requestSequence.current;
    busyRef.current = true;
    setBusy(true);
    onBusyChange(true);
    setError(null);
    setNotice(null);
    try {
      if (commands.some((command) => ["trim_clip", "replace_clip"].includes(command.type)
        && "clip_id" in command && timeline.tracks.some((track) => track.clips.some((clip) => (
          clip.id === command.clip_id && Boolean(clip.effects?.length)
        ))))) {
        const preview = await previewTimelineCommands(projectId, {
          timeline_id: timeline.id, expected_revision: timeline.revision,
          idempotency_key: `trim-preflight-${crypto.randomUUID()}`, commands,
        });
        const effects = preview.changes.flatMap((change) => change.property_changes ?? []);
        if (!window.confirm(`裁切/替换将按片段局部播放时间重映射效果和关键帧。总长 ${(timeline.duration_us / MICROS).toFixed(3)}s → ${(preview.timeline.duration_us / MICROS).toFixed(3)}s。\n${JSON.stringify(effects, null, 2)}\n确认应用？`)) return false;
      }
      const result = await editTimeline(projectId, {
        timeline_id: timeline.id,
        expected_revision: timeline.revision,
        idempotency_key: `timeline-${crypto.randomUUID()}`,
        commands,
      });
      if (sequence !== requestSequence.current) return false;
      conflictDraftRef.current = null;
      inspectorDirtyRef.current = false;
      setConflictDraft(null);
      setEnvelope({
        timeline: result.timeline,
        project_revision: result.project_revision,
        migrated: false,
      });
      if (result.history) setHistory(result.history);
      setNotice(result.changes.map((change) => change.summary).join("；") || label);
      onPreview();
      try {
        await onRefresh();
      } catch (refreshCause) {
        const detail = refreshCause instanceof Error ? refreshCause.message : "未知错误";
        setError(`Timeline revision ${result.timeline.revision} 已保存，但刷新工作区失败：${detail}。请稍后点“载入最新”。`);
      }
      return true;
    } catch (cause) {
      const conflict = cause instanceof ApiError && cause.status === 409;
      if (conflict && draft) {
        conflictDraftRef.current = draft;
        setConflictDraft(draft);
      }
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
    const trackId = asset.media_type === "audio" ? "audio-music" : targetTrack;
    await run([{ type: "add_clip", track_id: trackId, asset_id: asset.asset_id, loop: false,
      audio_mode: asset.media_type === "video" ? audioMode : "linked",
    }], "已加入素材");
  }

  async function createExportJob(authorizationId: string | null) {
    if (!timeline || busy || busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    onBusyChange(true);
    setError(null);
    try {
      await createTimelineExport(projectId, {
        timeline_id: timeline.id,
        expected_revision: timeline.revision,
        idempotency_key: `export-${crypto.randomUUID()}`,
        ...(authorizationId ? { normalization_authorization_id: authorizationId } : {}),
      });
      setNotice(`已创建 revision ${timeline.revision} 的真实 FFmpeg 导出任务。`);
      setShowExportConsent(false);
      await onRefresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "导出失败，请重试。");
    } finally {
      busyRef.current = false;
      setBusy(false);
      onBusyChange(false);
    }
  }

  async function exportCurrent() {
    if (!timeline || busy || busyRef.current) return;
    if (timeline.audio_master?.normalization === "normalize") {
      setError(null);
      setShowExportConsent(true);
      return;
    }
    await createExportJob(null);
  }

  async function saveDucking() {
    if (!selected || selected.track.role !== "music") return;
    const values = [
      Number(duckDraft.thresholdDb), Number(duckDraft.ratio),
      Number(duckDraft.attackMs), Number(duckDraft.releaseMs), Number(duckDraft.amountDb),
    ];
    if (values.some((value) => !Number.isFinite(value))) {
      setError("自动避让参数必须是有限数值。");
      return;
    }
    await run([{
      type: "set_effect", clip_id: selected.clip.id,
      effect: {
        registry_id: "ducking", version: 1,
        params: {
          enabled: duckDraft.enabled,
          threshold_db: values[0], ratio: values[1], attack_ms: values[2],
          release_ms: values[3], amount_db: values[4],
        },
        keyframes: [],
      },
    }], "已保存音乐自动避让");
  }

  async function recoverSubtitles() {
    if (!timeline || busy || busyRef.current) return;
    const current = timeline;
    if (current.metadata?.legacy_subtitles_pending !== true) return;
    const sequence = ++requestSequence.current;
    busyRef.current = true;
    setBusy(true);
    onBusyChange(true);
    setError(null);
    setNotice(null);
    try {
      const result = await recoverTimelineSubtitles(projectId, {
        timeline_id: current.id,
        expected_revision: current.revision,
        idempotency_key: `subtitle-recovery-${crypto.randomUUID()}`,
      });
      if (sequence !== requestSequence.current) return;
      setNotice(result.created
        ? "已排队恢复旧计划字幕任务，完成后会自动刷新时间轴状态。"
        : "旧计划字幕恢复任务已在队列中，完成后会自动刷新时间轴状态。");
      try {
        await onRefresh();
      } catch (refreshCause) {
        const detail = refreshCause instanceof Error ? refreshCause.message : "未知错误";
        setError(`旧计划字幕恢复任务已排队，但刷新工作区失败：${detail}。请稍后点“载入最新”。`);
      }
    } catch (cause) {
      setError(recoveryErrorMessage(cause));
    } finally {
      if (sequence === requestSequence.current) {
        busyRef.current = false;
        setBusy(false);
        onBusyChange(false);
      }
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

  async function saveAudioFades() {
    if (!selected || selected.track.kind !== "audio") return;
    const result = audioFadeCommands(selected.clip, fadeIn, fadeOut);
    if (result.error) { setError(result.error); return; }
    if (!result.commands.length) { setNotice("音频淡入淡出没有变化。"); return; }
    await run(result.commands, "已保存音频淡入淡出");
  }

  async function applyCrossfade() {
    if (!selected || selected.track.kind !== "audio" || !timeline) return;
    const ordered = sortedClips(selected.track);
    const next = ordered[ordered.findIndex((clip) => clip.id === selected.clip.id) + 1];
    if (!next) { setError("当前音频轨没有下一段可用于交叉淡化。"); return; }
    const overlapUs = micros(crossfade);
    const minimumUs = Math.min(selected.clip.duration_us, next.duration_us);
    if (!Number.isSafeInteger(overlapUs) || overlapUs <= 0
      || overlapUs * timeline.audio_sample_rate < MICROS || overlapUs >= minimumUs) {
      setError("交叉淡化必须大于0、至少一个采样间隔且小于两段时长。");
      return;
    }
    const endUs = selected.clip.timeline_start + selected.clip.duration_us;
    const existingOverlap = endUs - next.timeline_start;
    const commands: TimelineCommand[] = [];
    if (existingOverlap > 0) {
      if (existingOverlap !== overlapUs) {
        setError("两段已有重叠，请填写实际重叠时长或先调整位置。");
        return;
      }
    } else if (next.timeline_start === endUs) {
      if (next.timeline_start - overlapUs < 0) { setError("交叉淡化不能让下一段移动到负时间。"); return; }
      commands.push({
        type: "move_clip", clip_id: next.id,
        timeline_start: next.timeline_start - overlapUs, link_mode: "current",
      });
    } else {
      setError("只能与紧邻的下一段同轨音频交叉淡化。");
      return;
    }
    commands.push({
      type: "set_effect", clip_id: selected.clip.id,
      effect: { registry_id: "fade_out", version: 1,
        params: { start_us: selected.clip.duration_us - overlapUs, duration_us: overlapUs }, keyframes: [] },
    });
    commands.push({
      type: "set_effect", clip_id: next.id,
      effect: { registry_id: "fade_in", version: 1,
        params: { start_us: 0, duration_us: overlapUs }, keyframes: [] },
    });
    if (!window.confirm("将用同一批次设置互补淡出/淡入；若两段首尾相接，仅把下一段音频提前形成重叠。画面与字幕时间不变，确认应用？")) return;
    await run(commands, "已应用相邻音频交叉淡化");
  }

  const controlsDisabled = disabled || busy || !timeline;
  const normalizationEnabled = timeline?.audio_master?.normalization === "normalize";
  const legacySubtitlesPending = timeline?.metadata?.legacy_subtitles_pending === true;
  const videoTrack = timeline?.tracks.find((track) => track.role === "video");
  const hasVideo = Boolean(videoTrack?.clips.length);
  const videoIndex = selected && videoTrack ? sortedClips(videoTrack).findIndex((clip) => clip.id === selected.clip.id) : -1;
  const selectedAudioOrder = selected?.track.kind === "audio" ? sortedClips(selected.track) : [];
  const nextAudioClip = selected ? selectedAudioOrder[selectedAudioOrder.findIndex((clip) => clip.id === selected.clip.id) + 1] : undefined;
  const selectedNonBoundaryFade = selected?.track.kind === "audio" && hasNonBoundaryFade(selected.clip);

  return (
    <section className="timeline-panel timeline-editor" aria-label="多轨时间轴">
      <div className="timeline-toolbar">
        <div><h2>多轨时间轴</h2><span>{timeline ? `${timeline.tracks.reduce((sum, track) => sum + track.clips.length, 0)} 个片段 · Timeline revision ${timeline.revision} · ${busy ? "保存中…" : error ? "保存失败，草稿保留" : "已保存"}` : "正在初始化"}</span></div>
        <div className="timeline-actions">
          <button className="button button-secondary" type="button" aria-label="撤销" disabled={controlsDisabled || !history?.can_undo} onClick={() => void run([{ type: "undo" }], "已撤销")}><RotateCcw size={14} />撤销</button>
          <button className="button button-secondary" type="button" aria-label="重做" disabled={controlsDisabled || !history?.can_redo} onClick={() => void run([{ type: "redo" }], "已重做")}><RotateCw size={14} />重做</button>
          <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => setAttempt((value) => value + 1)}><RefreshCw size={14} />载入最新</button>
          <button className="button button-primary" type="button" disabled={controlsDisabled || !hasVideo || legacySubtitlesPending} title={legacySubtitlesPending ? "旧计划字幕尚未恢复，请先恢复旧计划字幕后导出" : undefined} onClick={() => void exportCurrent()}><Download size={14} />导出当前 Timeline</button>
          <button className="button button-secondary" type="button" aria-label="响度归一化开关" disabled={controlsDisabled} onClick={() => void run([{
            type: "set_audio_master", normalization: normalizationEnabled ? "off" : "normalize",
          }], normalizationEnabled ? "已关闭响度归一化" : "已开启响度归一化（完整最终混音，线性优先；动态需单次许可）")}>响度归一化：{normalizationEnabled ? "开启" : "关闭"}</button>
          <span className="timeline-duration">总时长 {timeline ? timeLabel(timeline.duration_us) : "00:00.000"}</span>
        </div>
      </div>
      {loadError && <div className="timeline-message is-error" role="alert"><AlertCircle size={15} />{loadError}<button type="button" onClick={() => setAttempt((value) => value + 1)}>重试</button></div>}
      {error && <div className="timeline-message is-error" role="alert"><AlertCircle size={15} />{error}</div>}
      {notice && <div className="timeline-message" role="status">{notice}</div>}
      {normalizationEnabled && <p className="audio-cut-hint" role="status">响度归一化作用于完整最终混音：默认仅线性安全增益；线性不足时不会偷偷开启动态，必须在预览/导出时查看范围并单次确认；开启/关闭本身可被撤销，Agent 覆盖需授权。</p>}
      {showExportConsent && timeline && normalizationEnabled && <NormalizationConsent
        projectId={projectId} timeline={timeline} purpose="export" disabled={controlsDisabled}
        onCancel={() => setShowExportConsent(false)}
        onAuthorized={async (authorizationId) => { setShowExportConsent(false); await createExportJob(authorizationId); }} />}
      {timeline && legacySubtitlesPending && (
        <div className="timeline-message timeline-recovery" role="region" aria-label="旧计划字幕恢复">
          <AlertCircle size={15} />
          <span>旧计划字幕尚未恢复，恢复完成前暂不能导出当前 Timeline。请先在“素材准备”确认开剪；若恢复被取消或因编辑冲突失败，可点击右侧按钮基于当前 revision 重新排队，现有手改会保留。</span>
          <button type="button" disabled={controlsDisabled} onClick={() => void recoverSubtitles()}>恢复旧计划字幕</button>
        </div>
      )}
      {!timeline && !loadError && <div className="timeline-loading" role="status"><LoaderCircle className="spin" size={17} />正在读取或一次转换旧剪辑计划</div>}
      {timeline && (
        <>
          <div className="timeline-add-bar">
            <label>选择素材<select aria-label="选择素材" value={assetId} disabled={controlsDisabled} onChange={(event) => setAssetId(event.target.value)}>
              <option value="">请选择视频或音频</option>
              {workspace.assets.map((asset) => <option key={asset.asset_id} value={asset.asset_id}>{asset.display_name}（{asset.media_type === "audio" ? "音频" : "视频"}）</option>)}
            </select></label>
            <label>视频层<select aria-label="目标视频层" value={targetTrack} disabled={controlsDisabled} onChange={(event) => setTargetTrack(event.target.value)}>
              {timeline.tracks.filter((track) => track.kind === "video").map((track) => <option key={track.id} value={track.id}>{track.name} · 层{track.z_order}</option>)}
            </select></label>
            <label>视频原声<select aria-label="新视频原声" value={audioMode} disabled={controlsDisabled} onChange={(event) => setAudioMode(event.target.value as typeof audioMode)}>
              <option value="linked">开启</option><option value="muted">加入但静音</option><option value="none">不加入</option>
            </select></label>
            <button className="button button-quiet" type="button" disabled={controlsDisabled || timeline.tracks.filter((track) => track.kind === "video").length >= 4}
              onClick={() => void run([{ type: "add_video_track" }], "已新增视频层")}>新增视频层</button>
            <button className="button button-secondary" type="button" disabled={controlsDisabled || !assetId} onClick={() => void addAsset()}><Plus size={14} />加入时间轴</button>
            <label>联动规则<select aria-label="联动规则" value={linkMode} disabled={controlsDisabled} onChange={(event) => setLinkMode(event.target.value as LinkMode)}>
              <option value="linked">保持音画/源字幕联动</option><option value="current">仅编辑当前轨</option>
            </select></label>
            <span>删除保留空隙；排序紧密重排；独立音乐和改时字幕不被暗中推动。</span>
          </div>
          <div className="timeline-content timeline-real-content">
            <div className="track-labels" style={{ gridTemplateRows: `23px repeat(${timeline.tracks.length}, 53px)` }}>
              <div className="ruler-label">轨 / Clip</div>
              {timeline.tracks.map((track) => <div key={track.id}>{track.kind === "video" ? <Video size={15} /> : track.kind === "audio" ? <Music2 size={15} /> : <Captions size={15} />}<span>{track.name}{track.kind === "video" ? ` · 层${track.z_order}` : ""}</span></div>)}
            </div>
            <div className="tracks-area" style={{ gridTemplateRows: `23px repeat(${timeline.tracks.length}, 53px)` }}>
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
            <div className="clip-inspector" onChange={() => { inspectorDirtyRef.current = true; }}>
              <div className="inspector-heading"><Scissors size={16} /><strong>{selected.track.name} · {selected.clip.text ?? assetName(workspace.assets, selected.clip.asset_id)}</strong><code>{selected.clip.id}</code></div>
              {selected.track.kind !== "subtitle" && <EffectsInspector key={selected.clip.id}
                workspaceRegistry={workspaceEffectRegistry(workspace)}
                timeline={timeline} clip={selected.clip} kind={selected.track.kind} disabled={controlsDisabled} run={run} />}
              {selected.track.kind !== "subtitle" && (
                <div className="inspector-grid">
                  <label>保留原片从（秒）<input aria-label="保留原片从（秒）" type="number" min={0} step={0.001} value={sourceIn} disabled={controlsDisabled} onChange={(event) => setSourceIn(event.target.value)} /></label>
                  <label>到（秒）<input aria-label="到（秒）" type="number" min={0} step={0.001} value={sourceOut} disabled={controlsDisabled} onChange={(event) => setSourceOut(event.target.value)} /></label>
                  <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void run([{
                    type: "trim_clip",
                    clip_id: selected.clip.id,
                    source_in: microsFromInput(sourceIn, selected.clip.source_in),
                    source_out: microsFromInput(sourceOut, selected.clip.source_out),
                    link_mode: linkMode,
                  }], "已裁切")}>保存裁切</button>
                  <label>成片位置（秒）<input aria-label="成片位置（秒）" type="number" min={0} step={0.001} value={position} disabled={controlsDisabled} onChange={(event) => setPosition(event.target.value)} /></label>
                  <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void run([{
                    type: "move_clip",
                    clip_id: selected.clip.id,
                    timeline_start: microsFromInput(position, selected.clip.timeline_start),
                    link_mode: linkMode,
                  }], "已移动")}>保存位置</button>
                  {selected.clip.loop && <>
                    <label>循环片段结束（秒）<input aria-label="循环片段结束（秒）" type="number" min={0} step={0.001} value={clipEnd} disabled={controlsDisabled} onChange={(event) => setClipEnd(event.target.value)} /></label>
                    <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void run([{
                      type: "trim_clip",
                      clip_id: selected.clip.id,
                      timeline_end_us: microsFromInput(clipEnd, selected.clip.timeline_start + selected.clip.duration_us),
                      link_mode: "current",
                    }], "已调整音乐长度")}>保存音乐长度</button>
                  </>}
                </div>
              )}
              {selected.track.kind === "subtitle" && <div className="subtitle-editor">
                <label>字幕文字<textarea aria-label="字幕文字" rows={2} value={subtitleText} disabled={controlsDisabled} onChange={(event) => setSubtitleText(event.target.value)} /></label>
                <label>字幕开始（秒）<input aria-label="字幕开始（秒）" type="number" min={0} step={0.001} value={subtitleStart} disabled={controlsDisabled} onChange={(event) => setSubtitleStart(event.target.value)} /></label>
                <label>字幕结束（秒）<input aria-label="字幕结束（秒）" type="number" min={0} step={0.001} value={subtitleEnd} disabled={controlsDisabled} onChange={(event) => setSubtitleEnd(event.target.value)} /></label>
                <button className="button button-secondary" type="button" disabled={controlsDisabled || !subtitleText.trim()} onClick={() => {
                  const clip = selected.clip;
                  const start = microsFromInput(subtitleStart, clip.timeline_start);
                  const end = microsFromInput(subtitleEnd, clip.timeline_start + clip.duration_us);
                  const timingChanged = start !== clip.timeline_start || end !== clip.timeline_start + clip.duration_us;
                  void run([{
                    type: "subtitle",
                    clip_id: clip.id,
                    text: subtitleText,
                    ...(timingChanged ? { timeline_start: start, timeline_end: end } : {}),
                  }], "已修改字幕");
                }}>保存字幕（改时会解除联动）</button>
              </div>}
              {selected.track.kind === "audio" && <div className="audio-editor">
                <label>音量（0–4）<input aria-label="音量（0–4）" type="number" min={0} max={4} step={0.05} value={volume} disabled={controlsDisabled} onChange={(event) => setVolume(event.target.value)} /></label>
                <label className="mute-control"><input type="checkbox" checked={muted} disabled={controlsDisabled} onChange={(event) => setMuted(event.target.checked)} />静音此片段</label>
                <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void run([{ type: "set_audio", clip_id: selected.clip.id, volume: Number(volume), muted }], "已调整声音")}>保存声音</button>
                <label>音频淡入（秒）<input aria-label="音频淡入（秒）" type="number" min={0} step={0.05} value={fadeIn} disabled={controlsDisabled} onChange={(event) => setFadeIn(event.target.value)} /></label>
                <label>音频淡出（秒）<input aria-label="音频淡出（秒）" type="number" min={0} step={0.05} value={fadeOut} disabled={controlsDisabled} onChange={(event) => setFadeOut(event.target.value)} /></label>
                <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void saveAudioFades()}>保存音频淡入淡出</button>
                <label>交叉淡化（秒）<input aria-label="交叉淡化（秒）" type="number" min={0} step={0.05} value={crossfade} disabled={controlsDisabled} onChange={(event) => setCrossfade(event.target.value)} /></label>
                <button className="button button-secondary" type="button" disabled={controlsDisabled || !nextAudioClip} title={nextAudioClip ? "与同轨紧邻下一段形成等幅线性交叉淡化" : "当前音频轨没有下一段"} onClick={() => void applyCrossfade()}>与下一段交叉淡化</button>
                <p className="audio-cut-hint">J/L Cut：把“联动规则”设为“仅编辑当前轨”，再用上方成片位置/裁切提前或延后当前音频、延展音尾；画面与字幕不变，音频不得超过素材源区间。</p>
                {selectedNonBoundaryFade && <p className="audio-cut-hint" role="status">检测到已有非首尾淡变：不改该淡变时长保存会保留原起点；修改时长会按片段首尾重新锚定。</p>}
                {selected.track.role === "music" && <div className="ducking-editor">
                  <strong>音乐自动避让（仅影响音乐；检测处理后原声能量/间隙，不识别语义对白，纯静音原声不降低音乐）</strong>
                  <label className="mute-control"><input type="checkbox" aria-label="自动避让开关" checked={duckDraft.enabled} disabled={controlsDisabled} onChange={(event) => setDuckDraft({ ...duckDraft, enabled: event.target.checked })} />启用自动避让</label>
                  <label>阈值 dBFS<input aria-label="自动避让阈值" type="number" min={-60} max={-6} step={1} value={duckDraft.thresholdDb} disabled={controlsDisabled} onChange={(event) => setDuckDraft({ ...duckDraft, thresholdDb: event.target.value })} /></label>
                  <label>比率<input aria-label="自动避让比率" type="number" min={1.01} max={20} step={0.5} value={duckDraft.ratio} disabled={controlsDisabled} onChange={(event) => setDuckDraft({ ...duckDraft, ratio: event.target.value })} /></label>
                  <label>起音 ms<input aria-label="自动避让起音" type="number" min={1} max={500} step={1} value={duckDraft.attackMs} disabled={controlsDisabled} onChange={(event) => setDuckDraft({ ...duckDraft, attackMs: event.target.value })} /></label>
                  <label>释放 ms<input aria-label="自动避让释放" type="number" min={20} max={2000} step={10} value={duckDraft.releaseMs} disabled={controlsDisabled} onChange={(event) => setDuckDraft({ ...duckDraft, releaseMs: event.target.value })} /></label>
                  <label>最大衰减 dB<input aria-label="自动避让最大衰减" type="number" min={1} max={24} step={0.5} value={duckDraft.amountDb} disabled={controlsDisabled} onChange={(event) => setDuckDraft({ ...duckDraft, amountDb: event.target.value })} /></label>
                  <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void saveDucking()}>保存自动避让</button>
                  <p className="audio-cut-hint">关闭仍保留效果记录与保护；Agent 改参数/删除或改原声侧链需精确授权。</p>
                </div>}
              </div>}
              <div className="clip-command-row">
                {selected.track.role === "video" && <>
                  <label>播放速度<select aria-label="播放速度" value={playbackRate} disabled={controlsDisabled} onChange={(event) => setPlaybackRate(event.target.value)}>
                    {!["0.5", "1", "2"].includes(playbackRate) && <option value={playbackRate}>{playbackRate}x（当前）</option>}
                    <option value="0.5">0.5x</option><option value="1">1x</option><option value="2">2x</option>
                  </select></label>
                  <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => {
                    const rate = playbackRate === "0.5" ? { num: 1, den: 2 } : playbackRate === "2" ? { num: 2, den: 1 } : playbackRate === "1" ? { num: 1, den: 1 } : selected.clip.playback_rate;
                    void run([{ type: "set_playback_rate", clip_id: selected.clip.id, playback_rate: rate, link_mode: linkMode }], "已保存变速及音画/源字幕映射");
                  }}>保存变速</button>
                  <label>视频层序<input aria-label="视频层序" type="number" min={0} max={100} step={1} value={layerOrder} disabled={controlsDisabled}
                    onChange={(event) => setLayerOrder(event.target.value)} /></label>
                  <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void run([{
                    type: "set_track_layer", clip_id: selected.clip.id, z_order: Number(layerOrder),
                  }], "已保存视频层序")}>保存层序</button>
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
