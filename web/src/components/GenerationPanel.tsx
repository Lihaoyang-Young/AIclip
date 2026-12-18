import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, LoaderCircle, Sparkles, Trash2, Video } from "lucide-react";
import {
  adoptGeneration,
  authorizeGeneration,
  cancelGeneration,
  createGenerationRequest,
  createGenerationSuggestions,
  discardGeneration,
  getGeneration,
  getGenerationProviders,
  getProject,
  getTimeline,
  reconcileGeneration,
  updateGenerationPolicy,
} from "../api/client";
import type {
  GenerationMode,
  GenerationPurpose,
  GenerationRequest,
  GenerationSnapshot,
  Job,
  Project,
  Timeline,
} from "../api/contracts";

const PURPOSES: { id: GenerationPurpose; label: string }[] = [
  { id: "broll", label: "补充空镜" },
  { id: "transition", label: "转场素材" },
  { id: "intro_outro", label: "片头片尾" },
  { id: "explainer", label: "解释性画面" },
  { id: "image_to_video", label: "图转视频" },
];

const STATUS_LABELS: Record<string, string> = {
  awaiting_approval: "等待本次确认",
  queued: "已授权，等待Worker",
  submitted: "Provider处理中",
  ready_for_review: "候选待评估",
  adopting: "正在插入",
  adopted: "已采用",
  discarded: "已舍弃",
  failed: "失败",
  reconcile_required: "需要对账",
  cancelling: "正在取消（远端待对账）",
  cancelled: "已取消",
};

type Props = {
  project: Project;
  timeline: Timeline | null;
  jobs: Job[];
  disabled?: boolean;
  onRefresh: () => Promise<unknown>;
};

function seconds(value: number): string {
  return `${(value / 1_000_000).toFixed(value % 1_000_000 ? 1 : 0)}秒`;
}

function idempotency(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function GenerationPanel({ project, timeline, jobs, disabled = false, onRefresh }: Props) {
  const [snapshot, setSnapshot] = useState<GenerationSnapshot | null>(null);
  const [providerNotes, setProviderNotes] = useState<string[]>([]);
  const [model, setModel] = useState("未读取");
  const [supportedModes, setSupportedModes] = useState<GenerationMode[]>([]);
  const [providerConfigured, setProviderConfigured] = useState(false);
  const [enabled, setEnabled] = useState(false);
  const [purposes, setPurposes] = useState<GenerationPurpose[]>([]);
  const [purpose, setPurpose] = useState<GenerationPurpose>("broll");
  const [mode, setMode] = useState<GenerationMode>("text_to_video");
  const [prompt, setPrompt] = useState("");
  const [duration, setDuration] = useState(2);
  const [suggestionInstruction, setSuggestionInstruction] = useState("");
  const [pending, setPending] = useState<GenerationRequest | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const candidateRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(async () => {
    try {
      const [current, capabilities] = await Promise.all([
        getGeneration(project.project_id), getGenerationProviders(),
      ]);
      setSnapshot(current);
      setEnabled(current.policy.enabled);
      setPurposes(current.policy.allowed_purposes ?? []);
      const provider = capabilities.providers[0];
      setSupportedModes(provider?.modes ?? []);
      if (provider) {
        setModel(provider.model);
        setProviderConfigured(provider.configured);
        setProviderNotes(provider.notes ?? []);
      }
      setError("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "无法读取辅助生成状态");
    }
  }, [project.project_id]);

  useEffect(() => { void load(); }, [load]);

  const newestReadyId = snapshot?.requests.filter((request) => request.status === "ready_for_review").at(-1)?.request_id ?? null;
  useEffect(() => {
    if (newestReadyId && candidateRef.current) {
      candidateRef.current.scrollIntoView?.({ block: "start", behavior: "smooth" });
    }
  }, [newestReadyId]);

  const active = useMemo(() => (
    jobs.some((job) => job.type.startsWith("generation") && ["queued", "running"].includes(job.status))
    || snapshot?.requests.some((request) => ["queued", "submitted", "adopting", "cancelling"].includes(request.status))
  ), [jobs, snapshot]);
  useEffect(() => {
    if (!active) return;
    const timer = window.setTimeout(() => {
      void load().then(onRefresh);
    }, 1000);
    return () => window.clearTimeout(timer);
  }, [active, load, onRefresh, snapshot, jobs]);

  // Workspace jobs are ordered oldest first. A new failure supersedes earlier results.
  const latestSuggestion = jobs.filter((job) => job.type === "generation_suggestion").at(-1);
  const suggesting = latestSuggestion?.status === "queued" || latestSuggestion?.status === "running";
  const suggestions = useMemo(() => {
    const latest = latestSuggestion;
    if (latest?.status !== "succeeded" || typeof latest.result !== "object" || latest.result === null) return [];
    const value = (latest.result as { suggestions?: unknown }).suggestions;
    return Array.isArray(value) ? value as {
      suggestion_id: string; purpose: GenerationPurpose; prompt: string; rationale: string;
      duration_us: number; reference_asset_ids: string[];
    }[] : [];
  }, [latestSuggestion]);

  async function run(action: () => Promise<void>) {
    if (busy) return false;
    setBusy(true); setError(""); setNotice("");
    try { await action(); return true; }
    catch (cause) { setError(cause instanceof Error ? cause.message : "操作失败，请重试"); return false; }
    finally { setBusy(false); }
  }

  async function savePolicy() {
    await run(async () => {
      const latest = await getProject(project.project_id);
      const result = await updateGenerationPolicy(project.project_id, {
        enabled, allowed_purposes: purposes, expected_revision: latest.project_revision,
        idempotency_key: idempotency("generation-policy"),
      });
      setSnapshot((current) => current ? { ...current, policy: result.policy } : current);
      setNotice(result.policy.enabled ? "生成设置已保存；每次视频仍需单独确认。" : "已关闭新生成；已有素材和普通剪辑保留。");
      await onRefresh();
    });
  }

  function unavailableReason(use: GenerationPurpose, method: GenerationMode, references = 0) {
    if (use === "image_to_video" || method !== "text_to_video" || references > 0) {
      return "当前尚未启用参考图传输，无法生成图转视频或首尾帧视频。不会自动改用文生视频。";
    }
    if (!supportedModes.includes(method)) return "当前模型不支持文生视频，请检查生成模型设置。";
    return "";
  }

  const manualReason = unavailableReason(purpose, mode);

  async function prepare(overrides?: {
    request?: Partial<GenerationRequest>; regenerationOf?: string | null; suggestionId?: string | null;
  }) {
    await run(async () => {
      const source = overrides?.request;
      const reason = unavailableReason(source?.purpose ?? purpose, source?.mode ?? mode, source?.reference_asset_ids?.length);
      if (reason) throw new Error(reason);
      const nextPrompt = source?.prompt ?? prompt;
      if (!nextPrompt.trim()) throw new Error("请先填写或选择一条补充素材建议。");
      const currentTimeline = timeline ?? (await getTimeline(project.project_id)).timeline;
      const latest = await getProject(project.project_id);
      const result = await createGenerationRequest(project.project_id, {
        purpose: source?.purpose ?? purpose,
        mode: source?.mode ?? mode,
        prompt: nextPrompt,
        negative_prompt: source?.negative_prompt ?? "",
        duration_us: source?.duration_us ?? duration * 1_000_000,
        size: (source?.size as "1280*720" | "720*1280" | "960*960" | undefined) ?? "1280*720",
        reference_asset_ids: source?.reference_asset_ids ?? [],
        source_suggestion_id: overrides?.suggestionId === undefined ? source?.source_suggestion_id ?? null : overrides.suggestionId,
        regeneration_of: overrides?.regenerationOf === undefined ? source?.regeneration_of ?? null : overrides.regenerationOf,
        target_track_id: source?.target_track_id ?? "video-v1",
        target_timeline_start: source?.target_timeline_start ?? null,
        expected_revision: latest.project_revision,
        expected_timeline_revision: currentTimeline.revision,
        idempotency_key: idempotency("generation-request"),
      });
      setPending(result.request);
      setNotice("请求已冻结，尚未提交Provider。请核对后只授权这一次。 ");
    });
  }

  async function authorize() {
    if (!pending) return;
    await run(async () => {
      const latest = await getProject(project.project_id);
      await authorizeGeneration(project.project_id, pending.request_id, {
        request_fingerprint: pending.request_fingerprint,
        expected_revision: latest.project_revision,
        expected_timeline_revision: pending.timeline_revision,
        idempotency_key: idempotency("generation-authorize"),
      });
      setPending(null);
      setNotice("已授权这一次并创建持久任务；重放不会再次提交。");
      await load(); await onRefresh();
    });
  }

  async function discard(request: GenerationRequest) {
    return run(async () => {
      await discardGeneration(project.project_id, request.request_id, { idempotency_key: idempotency("generation-discard") });
      if (pending?.request_id === request.request_id) setPending(null);
      setNotice("候选已舍弃，没有插入Timeline。 ");
      await load(); await onRefresh();
    });
  }

  async function regenerate(request: GenerationRequest) {
    if (!(await discard(request))) return;
    await prepare({ request, regenerationOf: request.request_id, suggestionId: request.source_suggestion_id });
  }

  async function adopt(request: GenerationRequest) {
    await run(async () => {
      const [latestProject, current] = await Promise.all([
        getProject(project.project_id), getTimeline(project.project_id),
      ]);
      await adoptGeneration(project.project_id, request.request_id, {
        timeline_id: current.timeline.id, expected_revision: current.timeline.revision,
        expected_project_revision: latestProject.project_revision,
        idempotency_key: idempotency("generation-adopt"),
      });
      setNotice("候选已采用并插入当前Timeline；可使用普通编辑、撤销和正式导出。 ");
      await load(); await onRefresh();
    });
  }

  async function suggest() {
    await run(async () => {
      const latest = await getProject(project.project_id);
      await createGenerationSuggestions(project.project_id, {
        instruction: suggestionInstruction, expected_revision: latest.project_revision,
        idempotency_key: idempotency("generation-suggestion"),
      });
      await onRefresh();
    });
  }

  const visibleRequests = useMemo(() => {
    const rows = [...(snapshot?.requests ?? [])];
    if (pending && !rows.some((item) => item.request_id === pending.request_id)) rows.push(pending);
    return rows.reverse();
  }, [snapshot, pending]);

  return (
    <section className="generation-panel" aria-labelledby="generation-title">
      <div className="panel-heading">
        <div><Sparkles size={18} /><h2 id="generation-title">受控辅助生成</h2></div>
        <span className="assistant-status">逐次授权</span>
      </div>
      <div className="generation-policy">
        <label className="generation-master-switch">
          <input type="checkbox" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />
          允许本项目使用AI补充素材
        </label>
        <fieldset disabled={!enabled || busy || disabled}>
          <legend>允许的用途</legend>
          <div className="generation-purpose-list">
            {PURPOSES.map((item) => <label key={item.id}>
              <input type="checkbox" checked={purposes.includes(item.id)} onChange={(event) => {
                setPurposes((current) => event.target.checked
                  ? [...current, item.id] : current.filter((value) => value !== item.id));
              }} />{item.label}
            </label>)}
          </div>
        </fieldset>
        <button className="button button-secondary" type="button" disabled={busy || disabled} onClick={() => void savePolicy()}>保存生成设置</button>
        <p className="generation-policy-note">关闭只阻止新请求，不删除已有素材；auto模式也不会自动批准视频生成。</p>
      </div>

      <div className="generation-suggestion-box">
        <label htmlFor="generation-suggestion-input">让AI根据当前项目提出补充建议</label>
        <textarea id="generation-suggestion-input" value={suggestionInstruction} onChange={(event) => setSuggestionInstruction(event.target.value)} placeholder="例如：为一个缺少场景衔接的分镜建议空镜" />
        <button className="button button-secondary" type="button" disabled={!enabled || !purposes.length || suggesting || busy || disabled} onClick={() => void suggest()}>
          获取AI建议（不生成视频）
        </button>
        {suggesting && <p role="status">正在获取 AI 建议，请稍候。尚未提交视频生成。</p>}
        {latestSuggestion && !suggesting && !suggestions.length && (
          <p className="generation-error" role="alert">
            {latestSuggestion.error_message || "本次未获得可用的 AI 建议。"}
            {" "}请重新获取建议，或在下方手动准备补充素材。
          </p>
        )}
        {suggestions.map((suggestion) => <article className="generation-suggestion" key={suggestion.suggestion_id}>
          <strong>{PURPOSES.find((item) => item.id === suggestion.purpose)?.label ?? suggestion.purpose} · {seconds(suggestion.duration_us)}</strong>
          <p>{suggestion.prompt}</p><small>{suggestion.rationale}</small>
          <button className="button button-quiet" type="button" disabled={busy || disabled} onClick={() => {
            setPurpose(suggestion.purpose); setPrompt(suggestion.prompt); setDuration(suggestion.duration_us / 1_000_000);
            void prepare({ request: { purpose: suggestion.purpose, prompt: suggestion.prompt, duration_us: suggestion.duration_us, reference_asset_ids: suggestion.reference_asset_ids }, suggestionId: suggestion.suggestion_id });
          }}>采用这条建议，准备确认</button>
        </article>)}
      </div>

      <details className="generation-manual" open={!suggestions.length}>
        <summary>手动准备补充素材</summary>
        <div className="generation-form-grid">
          <label>用途<select value={purpose} onChange={(event) => setPurpose(event.target.value as GenerationPurpose)}>
            {PURPOSES.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select></label>
          <label>生成方式<select value={mode} onChange={(event) => setMode(event.target.value as GenerationMode)}>
            <option value="text_to_video">文生视频</option>
            <option value="image_to_video">图生视频（需受控参考传输）</option>
            <option value="first_last_frame">首尾帧（需受控参考传输）</option>
          </select></label>
          <label>时长（2～15整秒）<input type="number" min={2} max={15} step={1} value={duration} onChange={(event) => setDuration(Number(event.target.value))} /></label>
        </div>
        <label htmlFor="generation-prompt">补充素材描述</label>
        <textarea id="generation-prompt" value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="描述画面、镜头和用途；不要虚构真实拍摄事实" />
        {manualReason && <p role="status">{manualReason}</p>}
        <button className="button button-primary" type="button" disabled={!!manualReason || !enabled || !purposes.includes(purpose) || busy || disabled} onClick={() => void prepare()}>
          准备生成请求（尚未提交）
        </button>
      </details>

      {pending && <div className="generation-consent" role="region" aria-label="本次生成确认">
        <strong>只授权这一次生成</strong>
        <dl>
          <div><dt>用途</dt><dd>{PURPOSES.find((item) => item.id === pending.purpose)?.label}</dd></div>
          <div><dt>方式 / 时长</dt><dd>{pending.mode} · {seconds(pending.duration_us)}</dd></div>
          <div><dt>Provider / 模型</dt><dd>{pending.provider} / {pending.model}</dd></div>
          <div><dt>参考素材</dt><dd>{pending.reference_asset_ids.length ? pending.reference_asset_ids.join("、") : "无"}</dd></div>
          <div><dt>费用</dt><dd>费用未知；提交后记录usage，未知不会写成0</dd></div>
        </dl>
        <p className="generation-consent-prompt">{pending.prompt}</p>
        <code>指纹 {pending.request_fingerprint.slice(0, 16)}… · Timeline r{pending.timeline_revision}</code>
        <div className="generation-actions">
          <button className="button button-primary" type="button" disabled={busy || disabled || !enabled || !purposes.includes(pending.purpose)} onClick={() => void authorize()}>确认并生成这一次</button>
          <button className="button button-secondary" type="button" disabled={busy || disabled} onClick={() => void discard(pending)}>取消这次请求</button>
        </div>
      </div>}

      <div className="generation-provider-note">
        <span>当前模型：<code>{model}</code> · {providerConfigured ? "已检测配置（未代表真实调用成功）" : "未配置真实Provider"}</span>
        {providerNotes.map((note) => <small key={note}>{note}</small>)}
      </div>
      {error && <p className="generation-error" role="alert"><AlertCircle size={16} />{error}</p>}
      {notice && <p className="generation-notice" role="status">{notice}</p>}
      {busy && <p role="status"><LoaderCircle className="spin" size={15} />正在处理，请勿重复点击</p>}

      {snapshot && <div className="generation-usage" aria-label="生成素材用量">
        实拍摄视频 {seconds(snapshot.usage.uploaded_duration_us)} · AI候选 {seconds(snapshot.usage.generated_duration_us)} ·
        已采用AI画面 {seconds(snapshot.usage.adopted_generated_duration_us)} / Timeline {seconds(snapshot.usage.timeline_duration_us)}
      </div>}

      <div className="generation-request-list">
        {visibleRequests.map((request) => <article className={`generation-request is-${request.status}`} key={request.request_id}>
          <div><strong>{STATUS_LABELS[request.status] ?? request.status}</strong><span>{PURPOSES.find((item) => item.id === request.purpose)?.label} · {seconds(request.duration_us)}</span></div>
          <p>{request.prompt}</p>
          {request.provider_task_id && <code>Provider任务 {request.provider_task_id}</code>}
          {request.error_message && <p role="alert">{request.error_message}</p>}
          {request.status === "awaiting_approval" && !pending && (
            <button className="button button-secondary" type="button" disabled={busy || disabled}
              onClick={() => setPending(request)}>继续核对这次请求</button>
          )}
          {request.status === "ready_for_review" && request.candidate_asset_id && <div className="generation-candidate">
            <p><Video size={14} />AI生成候选，非实拍。请先播放预览再判断；媒体校验不等于内容质量通过。</p>
            <div className="generation-actions" ref={request.request_id === newestReadyId ? candidateRef : undefined}>
              <button className="button button-primary" type="button" disabled={busy || disabled} onClick={() => void adopt(request)}>采用并插入当前Timeline</button>
              <button className="button button-secondary" type="button" disabled={busy || disabled} onClick={() => void regenerate(request)}>重新生成（需新授权）</button>
              <button className="button button-quiet" type="button" disabled={busy || disabled} onClick={() => void discard(request)}><Trash2 size={13} />舍弃</button>
            </div>
            <video controls preload="metadata" src={`/api/projects/${project.project_id}/assets/${request.candidate_asset_id}/media`} aria-label={`AI生成候选 ${request.request_id}`} />
          </div>}
          {request.status === "adopting" && <button className="button button-secondary" type="button" disabled={busy || disabled} onClick={() => void adopt(request)}>重试采用（不会重复插入）</button>}
          {request.status === "reconcile_required" && request.provider_task_id && <button className="button button-secondary" type="button" disabled={busy || disabled} onClick={() => void run(async () => {
            await reconcileGeneration(project.project_id, request.request_id, { idempotency_key: idempotency("generation-reconcile") });
            setNotice("已创建只对账、不重新生成的任务。 "); await load(); await onRefresh();
          })}>查询原Provider任务（不重新生成）</button>}
          {["queued", "submitted"].includes(request.status) && <button className="button button-quiet" type="button" disabled={busy || disabled} onClick={() => void run(async () => {
            await cancelGeneration(project.project_id, request.request_id, { idempotency_key: idempotency("generation-cancel") });
            setNotice("已请求本地取消；不支持远端取消时仍需对账。 "); await load(); await onRefresh();
          })}>取消任务</button>}
        </article>)}
      </div>
    </section>
  );
}
