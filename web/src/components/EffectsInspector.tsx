import { useEffect, useRef, useState } from "react";
import { getEffectRegistry, previewTimelineCommands, type EffectRegistry } from "../api/client";
import type { CommandPreview, Timeline, TimelineCommand, TimelineClip } from "../api/contracts";
import { parameter } from "../effects";

const LABELS: Record<string, string> = {
  scale: "缩放", position_x: "水平位置", position_y: "垂直位置", opacity: "透明度",
  crop_left: "左裁切", crop_right: "右裁切", crop_top: "上裁切", crop_bottom: "下裁切", gain: "音量倍率",
};
type Props = {
  timeline: Timeline; clip: TimelineClip; kind: string; disabled: boolean;
  workspaceRegistry?: EffectRegistry | null;
  run: (commands: TimelineCommand[], label: string) => Promise<boolean>;
};
export function EffectsInspector({ timeline, clip, kind, disabled, run, workspaceRegistry }: Props) {
  const [fetchedRegistry, setRegistry] = useState<EffectRegistry | null>(null);
  const registry = workspaceRegistry ?? fetchedRegistry;
  const [error, setError] = useState("");
  const [errorOrigin, setErrorOrigin] = useState<"general" | "transition">("general");
  const pendingRef = useRef<HTMLDivElement>(null);
  const errorRef = useRef<HTMLParagraphElement>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [duration, setDuration] = useState("1");
  const [start, setStart] = useState("");
  const [transition, setTransition] = useState<"hard_cut" | "fade_in" | "fade_out" | "fade_black" | "cross_dissolve" | "fade_white" | "slide_left" | "wipe_left" | "zoom_in" | "blur">("cross_dissolve");
  const [angle, setAngle] = useState("45");
  const [sigma, setSigma] = useState("4");
  const [look, setLook] = useState<"custom" | "vivid" | "mono" | "soft">("vivid");
  const [ripple, setRipple] = useState<"linked" | "all_downstream">("linked");
  const [pending, setPending] = useState<{ commands: TimelineCommand[]; preview: CommandPreview } | null>(null);
  const [property, setProperty] = useState(kind === "audio" ? "gain" : "scale");
  const [points, setPoints] = useState("");
  const id = kind === "audio" ? "volume" : "transform";
  const definition = registry?.effects.find((e) => e.id === id);
  useEffect(() => {
    if (pending) pendingRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [pending]);
  useEffect(() => {
    if (error) errorRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [error, errorOrigin]);
  async function load() {
    if (registry) return;
    try { setRegistry(await getEffectRegistry()); } catch (cause) { setErrorOrigin("general"); setError(String(cause)); }
  }
  async function preflight(commands: TimelineCommand[], origin: "general" | "transition" = "general") {
    setError(""); setErrorOrigin(origin); setPending(null);
    try {
      const preview = await previewTimelineCommands(timeline.project_id, {
        timeline_id: timeline.id, expected_revision: timeline.revision,
        idempotency_key: `preflight-${crypto.randomUUID()}`, commands,
      });
      setPending({ commands, preview });
    } catch (cause) { setError(cause instanceof Error ? cause.message : "参数无效"); }
  }
  function preset(type: "zoom" | "opacity") {
    const prop = type === "zoom" ? "scale" : "opacity";
    setProperty(prop);
    const knots = [0, Math.floor(clip.duration_us / 2), clip.duration_us];
    const vals = type === "zoom" ? [1, 1.1, 1.2] : [0, 0.5, 1];
    const frames = knots.map((time_us, i) => ({ time_us, value: vals[i], interpolation: "smoothstep" as const, curve_start: 0, curve_end: 1 }));
    setPoints(JSON.stringify(frames, null, 2));
    void preflight([{ type: "set_keyframes", clip_id: clip.id, registry_id: id, property: prop, keyframes: frames }]);
  }
  return <details className="effects-inspector" onToggle={(event) => { if (event.currentTarget.open) void load(); }}>
    <summary>画面效果与关键帧{kind === "audio" ? "（音量）" : ""}</summary>
    <p>Registry {registry?.version ?? "载入中"} · 关键帧为片段局部微秒；预览近似，FFmpeg 为准。</p>
    {error && errorOrigin === "general" && <p ref={errorRef} role="alert">{error}</p>}
    {definition && <div className="inspector-grid">
      {Object.entries(definition.parameters.properties).map(([prop, rule]) => <label key={prop}>
        {LABELS[prop] ?? prop}<input aria-label={`效果${LABELS[prop] ?? prop}`} type="number"
          min={rule.minimum} max={rule.maximum} step={0.05} disabled={disabled}
          value={values[prop] ?? String(parameter(clip.effects?.find((e) => e.registry_id === id), prop, Number(rule.default)))}
          onChange={(event) => { setValues({ ...values, [prop]: event.target.value }); setPending(null); }} />
      </label>)}
      <button disabled={disabled} type="button" onClick={() => void preflight([{
        type: "set_effect", clip_id: clip.id, effect: { registry_id: id, version: 1,
          params: Object.fromEntries(Object.entries(values).map(([k, v]) => [k, Number(v)])), keyframes: [] },
      }])}>预检静态效果</button>
      <button disabled={disabled} type="button" onClick={() => void preflight([{ type: "remove_effect", clip_id: clip.id, registry_id: id }])}>移除效果</button>
      <label>动态属性<select aria-label="动态属性" value={property} onChange={(event) => { setProperty(event.target.value); setPending(null); }}>
        {definition.dynamic_properties.map((p) => <option key={p} value={p}>{LABELS[p] ?? p}</option>)}
      </select></label>
      <label>关键帧 JSON<textarea aria-label="关键帧 JSON" value={points} rows={4} placeholder='[{"time_us":0,"value":1,"interpolation":"linear"}]'
        onChange={(event) => { setPoints(event.target.value); setPending(null); }} /></label>
      <button disabled={disabled} type="button" onClick={() => {
        try { void preflight([{ type: "set_keyframes", clip_id: clip.id, registry_id: id, property, keyframes: JSON.parse(points) }]); }
        catch { setErrorOrigin("general"); setError("关键帧 JSON 无效，草稿保留"); }
      }}>预检关键帧</button>
      {kind === "video" && <>
        <button disabled={disabled} type="button" onClick={() => preset("zoom")}>三点缓慢推近</button>
        <button disabled={disabled} type="button" onClick={() => preset("opacity")}>透明度淡入预设</button>
      </>}
    </div>}
    {kind === "video" && <div className="inspector-grid">
      <label>转场<select aria-label="转场" value={transition} onChange={(e) => { setTransition(e.target.value as typeof transition); setPending(null); }}>
        <option value="hard_cut">硬切</option><option value="fade_in">渐明</option><option value="fade_out">渐暗</option>
        <option value="fade_black">淡黑</option><option value="cross_dissolve">交叉溶解</option>
        <option value="fade_white">淡白</option><option value="slide_left">向左滑动</option>
        <option value="wipe_left">向左擦除</option><option value="zoom_in">缩放转场</option>
        <option value="blur">模糊转场</option>
      </select></label>
      <label>转场时长秒<input aria-label="转场时长秒" type="number" min={0} step={0.1} value={duration} onChange={(e) => { setDuration(e.target.value); setPending(null); }} /></label>
      <label>转场局部位置秒（空为接缝）<input aria-label="转场局部位置秒" type="number" min={0} step={0.1} value={start} onChange={(e) => { setStart(e.target.value); setPending(null); }} /></label>
      <label>下游移动规则<select aria-label="下游移动规则" value={ripple} onChange={(e) => { setRipple(e.target.value as typeof ripple); setPending(null); }}>
        <option value="linked">视频及联动原声/源字幕；独立轨不动</option>
        <option value="all_downstream">包括下游独立音频/字幕</option>
      </select></label>
      <button type="button" disabled={disabled} onClick={() => {
        const videos = timeline.tracks.filter((t) => t.kind === "video").flatMap((t) => t.clips).sort((a, b) => a.timeline_start - b.timeline_start);
        const next = videos[videos.findIndex((c) => c.id === clip.id) + 1];
        void preflight([{ type: "set_transition", clip_id: clip.id,
          ...(["fade_in", "fade_out"].includes(transition) ? {} : { to_clip_id: next?.id }),
          transition_type: transition, duration_us: transition === "hard_cut" ? 0 : Math.round(Number(duration) * 1e6),
          ...(start ? { start_us: Math.round(Number(start) * 1e6) } : {}), ripple_mode: ripple }], "transition");
      }}>预检转场与时间变化</button>
      {error && errorOrigin === "transition" && <p ref={errorRef} className="effects-preflight-error" role="alert">{error}</p>}
      {["fade_in", "fade_out"].map((registry_id) => <button key={registry_id} type="button" disabled={disabled}
        onClick={() => void preflight([{ type: "remove_effect", clip_id: clip.id, registry_id: registry_id as "fade_in" | "fade_out" }])}>
        移除{registry_id === "fade_in" ? "渐明" : "渐暗"}</button>)}
    </div>}
    {kind === "video" && <div className="inspector-grid du08-effects" aria-label="扩展画面预设">
      <strong>扩展画面预设 · Registry {registry?.version ?? "du08"}</strong>
      <label>旋转角度<input aria-label="旋转角度" type="number" min={-180} max={180} step={5} value={angle}
        onChange={(event) => { setAngle(event.target.value); setPending(null); }} /></label>
      <label>调色预设<select aria-label="调色预设" value={look} onChange={(event) => { setLook(event.target.value as typeof look); setPending(null); }}>
        <option value="custom">原色</option><option value="vivid">鲜明</option>
        <option value="mono">黑白</option><option value="soft">柔和</option>
      </select></label>
      <label>模糊强度<input aria-label="模糊强度" type="number" min={0} max={40} step={1} value={sigma}
        onChange={(event) => { setSigma(event.target.value); setPending(null); }} /></label>
      <button type="button" disabled={disabled} onClick={() => {
        const knots = [0, Math.floor(clip.duration_us / 2), clip.duration_us];
        void preflight([
          { type: "set_effect", clip_id: clip.id, effect: { registry_id: "rotate", version: 1, params: {}, keyframes: [] } },
          { type: "set_keyframes", clip_id: clip.id, registry_id: "rotate", property: "angle_deg", keyframes: knots.map((time_us, index) => ({
            time_us, value: [0, Number(angle), 0][index], interpolation: "smoothstep", curve_start: 0, curve_end: 1,
          })) },
          { type: "set_effect", clip_id: clip.id, effect: { registry_id: "color", version: 1, params: { preset: look }, keyframes: [] } },
          { type: "set_effect", clip_id: clip.id, effect: { registry_id: "blur", version: 1, params: { sigma: Number(sigma) }, keyframes: [] } },
        ]);
      }}>预检旋转＋调色＋模糊组合</button>
      <button type="button" disabled={disabled} onClick={() => void preflight([{
        type: "set_effect", clip_id: clip.id, effect: { registry_id: "transform", version: 1,
          params: { scale: 0.25, position_x: 0.25, position_y: 0.25, opacity: 1 }, keyframes: [] },
      }])}>预检右下画中画预设</button>
      <p>扩展效果和多层画面以低清FFmpeg渲染预览为准；每片段最多4种效果。</p>
    </div>}
    {pending && <div ref={pendingRef} role="region" aria-label="提交前效果变化">
      <strong>提交前确认：{(timeline.duration_us / 1e6).toFixed(3)}s → {(pending.preview.timeline.duration_us / 1e6).toFixed(3)}s</strong>
      {pending.preview.changes.map((c, i) => <div key={i}><p>{c.summary}</p>
        <pre>{JSON.stringify({ time_changes: c.time_changes ?? [], property_changes: c.property_changes ?? [] }, null, 2)}</pre></div>)}
      <button type="button" disabled={disabled || pending.preview.base_revision !== timeline.revision}
        onClick={() => void run(pending.commands, "效果已保存").then((saved) => { if (saved) { setPending(null); setValues({}); } })}>应用已预检效果</button>
      {pending.preview.base_revision !== timeline.revision && <p>预检已陈旧，请重新预检；草稿保留。</p>}
    </div>}
  </details>;
}
