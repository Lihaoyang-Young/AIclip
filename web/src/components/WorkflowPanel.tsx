import { useEffect, useState } from "react";
import { AlertCircle, CheckCircle2, Download, LoaderCircle, RefreshCw, Scissors, Sparkles } from "lucide-react";
import {
  approvePlan,
  cancelJob,
  createAssessmentJob,
  retryJob,
  type Job,
  type Project,
  type WorkflowMode,
  type Workspace,
  type StageId,
} from "../api/client";

type OptionsState = {
  subtitles: boolean;
  keep_original: boolean;
  fade: boolean;
  music_asset_id: string | null;
};

type AssetBinding = NonNullable<Workspace["creation_plan"]>["asset_bindings"][number];

function sourceLabel(sourceId: string, bindings: AssetBinding[], assets: Workspace["assets"]): string {
  const binding = bindings.find((item) => item.source_id === sourceId);
  const asset = assets.find((item) => item.asset_id === binding?.asset_id);
  if (!binding || !asset || asset.content_hash !== binding.content_hash) {
    return `${sourceId}（素材关联不可用）`;
  }
  return `${sourceId} · ${asset.display_name}`;
}

type Props = {
  workspace: Workspace;
  stage: StageId;
  disabled: boolean;
  onProjectChange: (project: Project) => void;
  onRefresh: () => Promise<Workspace>;
  onBusyChange?: (busy: boolean) => void;
};

const JOB_LABELS: Record<Job["status"], string> = {
  queued: "排队中",
  running: "执行中",
  waiting_approval: "等待确认",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消",
  interrupted: "中断，可重试",
};

const TYPE_LABELS: Record<string, string> = {
  assessment: "素材评估",
  selection: "选段方案",
  render: "Timeline 粗剪渲染",
  timeline_export: "Timeline 手动编辑导出",
  timeline_subtitles: "恢复旧计划字幕",
};

function jobWarnings(job: Job): string[] {
  if (typeof job.result !== "object" || job.result === null || Array.isArray(job.result)) return [];
  const warnings = (job.result as Record<string, unknown>).warnings;
  return Array.isArray(warnings)
    ? warnings.filter((warning): warning is string => typeof warning === "string")
    : [];
}

function optionsOf(workspace: Workspace): OptionsState {
  return {
    subtitles: workspace.render_options?.subtitles ?? false,
    keep_original: workspace.render_options?.keep_original ?? true,
    fade: workspace.render_options?.fade ?? false,
    music_asset_id: workspace.render_options?.music_asset_id ?? null,
  };
}

export function WorkflowPanel({ workspace, stage, disabled, onProjectChange, onRefresh, onBusyChange }: Props) {
  const [goal, setGoal] = useState(workspace.goal ?? "");
  const [prompt, setPrompt] = useState(workspace.prompt ?? "");
  const [targetSeconds, setTargetSeconds] = useState(workspace.target_duration_us ? workspace.target_duration_us / 1_000_000 : 30);
  const [mode, setMode] = useState<WorkflowMode>(workspace.workflow_mode);
  const [options, setOptions] = useState<OptionsState>(optionsOf(workspace));
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setGoal(workspace.goal ?? "");
    setPrompt(workspace.prompt ?? "");
    setTargetSeconds(workspace.target_duration_us ? workspace.target_duration_us / 1_000_000 : 30);
    setMode(workspace.workflow_mode);
    setOptions(optionsOf(workspace));
    setDirty(false);
    setError(null);
  }, [workspace.project.project_id]);

  useEffect(() => {
    if (!dirty) {
      setGoal(workspace.goal ?? "");
      setPrompt(workspace.prompt ?? "");
      setTargetSeconds(workspace.target_duration_us ? workspace.target_duration_us / 1_000_000 : 30);
      setMode(workspace.workflow_mode);
      setOptions(optionsOf(workspace));
    }
  }, [workspace.goal, workspace.prompt, workspace.target_duration_us, workspace.workflow_mode, workspace.render_options, dirty]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    onBusyChange?.(true);
    setError(null);
    try {
      await action();
      await onRefresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "操作失败，请重试。");
    } finally {
      setBusy(false);
      onBusyChange?.(false);
    }
  }

  async function createAssessment() {
    await run(async () => {
      const latest = await onRefresh();
      const result = await createAssessmentJob(latest.project.project_id, {
        asset_ids: latest.assets
          .filter((asset) => asset.media_type === "video")
          .map((asset) => asset.asset_id),
        goal,
        target_duration_us: Math.round(targetSeconds) * 1_000_000,
        prompt: prompt.trim() ? prompt : null,
        skill_id: "campus",
        mode,
        render_options: options,
        expected_revision: latest.project.project_revision,
        idempotency_key: `assessment-${crypto.randomUUID()}`,
      });
      onProjectChange(result.project);
      setDirty(false);
    });
  }

  async function approve() {
    await run(async () => {
      // Navigation or another tab may have advanced CAS while this card was visible.
      const latest = await onRefresh();
      const milestone = latest.pending_milestone;
      if (!milestone) return;
      const ref = milestone === "creation" ? latest.creation_plan_ref : latest.edit_plan_ref;
      if (!ref) return;
      const result = await approvePlan(latest.project.project_id, {
        milestone,
        plan_revision: ref.revision,
        plan_hash: ref.hash,
        expected_revision: latest.project.project_revision,
      });
      onProjectChange(result.project);
    });
  }

  const approvalLabel = workspace.pending_milestone === "creation"
    ? "确认创作计划"
    : workspace.pending_milestone === "preference"
      ? "同意采用调整后的策略"
      : "确认开剪";
  const currentArtifact = workspace.artifacts.find((artifact) => artifact.current)
    ?? workspace.artifacts.find((artifact) => artifact.artifact_id === workspace.last_success_artifact_id);
  const conversation = workspace.conversation ?? [];
  const audioAssets = workspace.assets.filter((asset) => asset.media_type === "audio");
  const creationBindings = workspace.creation_plan?.asset_bindings ?? [];
  const editBindings = workspace.edit_plan?.asset_bindings ?? [];
  const controlsDisabled = disabled || busy;

  return (
    <section className="workflow-panel" aria-label="真实粗剪工作流">
      {error && <div className="workflow-error" role="alert"><AlertCircle size={17} /><span>{error}</span></div>}

      {stage === "assets" && (
        <form className="assessment-form" data-disabled-reason={JSON.stringify({ parent: disabled, busy, videos: workspace.assets.filter((asset) => asset.media_type === 'video').length, goalLength: goal.trim().length })} onSubmit={(event) => { event.preventDefault(); void createAssessment(); }}>
          <div className="workflow-section-heading"><div><Sparkles size={17} /><h2>素材评估</h2></div><span>{workspace.assets.length} 个真实素材</span></div>
          <label htmlFor="workflow-goal">剪辑目标</label>
          <textarea id="workflow-goal" rows={3} value={goal} maxLength={2000} disabled={controlsDisabled} onChange={(event) => { setGoal(event.target.value); setDirty(true); }} placeholder="例如：38秒交代场地、比赛过程和最终结果" />
          <label htmlFor="workflow-prompt">自定义提示词（可选）</label>
          <textarea id="workflow-prompt" rows={2} value={prompt} maxLength={10000} disabled={controlsDisabled} onChange={(event) => { setPrompt(event.target.value); setDirty(true); }} placeholder="留空使用场景默认规则；自定义内容会进入分析版本与缓存校验" />
          <div className="workflow-form-grid">
            <label>目标时长（秒）<input type="number" min={1} max={600} step={1} value={targetSeconds} disabled={controlsDisabled} onChange={(event) => { setTargetSeconds(Number(event.target.value)); setDirty(true); }} /></label>
            <label>协作模式<select value={mode} disabled={controlsDisabled} onChange={(event) => { setMode(event.target.value as WorkflowMode); setDirty(true); }}>
              <option value="collaborative">协作：确认计划和开剪</option>
              <option value="fine">精细：额外确认策略偏差</option>
              <option value="auto">自动：由服务端推进</option>
            </select></label>
          </div>
          <div className="workflow-checks">
            <label><input type="checkbox" checked={options.subtitles} disabled={controlsDisabled} onChange={(event) => { setOptions({ ...options, subtitles: event.target.checked }); setDirty(true); }} />烧录字幕</label>
            <label><input type="checkbox" checked={options.keep_original} disabled={controlsDisabled} onChange={(event) => { setOptions({ ...options, keep_original: event.target.checked }); setDirty(true); }} />保留原声</label>
            <label><input type="checkbox" checked={options.fade} disabled={controlsDisabled} onChange={(event) => { setOptions({ ...options, fade: event.target.checked }); setDirty(true); }} />基础淡黑</label>
          </div>
          {audioAssets.length > 0 && (
            <label className="music-select">本地配乐
              <select value={options.music_asset_id ?? ""} disabled={controlsDisabled} onChange={(event) => {
                setOptions({ ...options, music_asset_id: event.target.value || null });
                setDirty(true);
              }}>
                <option value="">不使用配乐</option>
                {audioAssets.map((asset) => <option key={asset.asset_id} value={asset.asset_id}>{asset.display_name}</option>)}
              </select>
            </label>
          )}
          <button className="button button-primary" type="submit" disabled={controlsDisabled || workspace.assets.filter((asset) => asset.media_type === "video").length === 0 || !goal.trim()}>
            {busy ? <LoaderCircle className="spin" size={16} /> : <Sparkles size={16} />}
            {workspace.creation_plan ? "更新目标并重新评估" : "开始素材评估"}
          </button>
          {workspace.assets.filter((asset) => asset.media_type === "video").length === 0 && <p className="workflow-hint">请先上传至少一个真实视频；音频仅用作配乐。</p>}
        </form>
      )}

      {stage === "editing" && (
        <div className="plan-review">
          {!workspace.creation_plan && <div className="workflow-empty"><Scissors size={20} /><p>{workspace.timeline?.tracks.some((track) => track.kind === "video" && track.clips.length > 0)
            ? "已准备好手动剪辑。可在下方时间轴修改片段、字幕和配乐，完成后导出当前版本。"
            : "可在下方时间轴加入素材开始手动剪辑，或到素材准备阶段评估素材并生成剪辑计划。"}</p></div>}
          {workspace.creation_plan && (
            <div className="creation-plan">
              <div className="workflow-section-heading"><div><CheckCircle2 size={17} /><h2>创作计划</h2></div><span>revision {workspace.creation_plan_ref?.revision}</span></div>
              <p className="plan-summary">{workspace.creation_plan.summary}</p>
              <div className="creation-steps">
                {workspace.creation_plan.steps.map((step) => (
                  <article key={step.node} className="creation-step">
                    <strong>{step.node}</strong>
                    <span>{step.source_ids.length > 0
                      ? step.source_ids.map((id) => sourceLabel(id, creationBindings, workspace.assets)).join("、")
                      : "缺口"}</span>
                    {step.source_ids.length > 0 && step.evidence && <p>{step.evidence}</p>}
                    {step.action && <p>补拍：{step.action}；用途：{step.purpose}</p>}
                    {step.fallback && <p>降级：{step.fallback}</p>}
                  </article>
                ))}
              </div>
            </div>
          )}
          {workspace.edit_plan && (
            <div className="edit-plan">
              <div className="workflow-section-heading"><div><Scissors size={17} /><h2>选段方案</h2></div><span>revision {workspace.edit_plan_ref?.revision}</span></div>
              <div className="clip-list">
                {workspace.edit_plan.clips.map((clip, index) => (
                  <div className="clip-row" key={`${clip.source_id}-${clip.start_us}-${index}`}>
                    <strong>{index + 1}. {sourceLabel(clip.source_id, editBindings, workspace.assets)}</strong>
                    <span>{(clip.start_us / 1_000_000).toFixed(3)}–{(clip.end_us / 1_000_000).toFixed(3)} 秒</span>
                    <p>{clip.reason}</p>
                  </div>
                ))}
              </div>
              {workspace.edit_plan.preferences.length > 0 && <ul className="preference-list">{workspace.edit_plan.preferences.map((issue, index) => <li key={`${issue.code}-${index}`}>{issue.message}</li>)}</ul>}
            </div>
          )}
          {conversation.length > 0 && (
            <div className="conversation-history"><h3>目标修改记录</h3>{conversation.slice(-4).map((message, index) => <p key={`${message.created_at}-${index}`}><strong>{message.role === "user" ? "你" : "系统"}：</strong>{message.text}</p>)}</div>
          )}
        </div>
      )}

      {stage === "delivery" && (
        <div className="delivery-workflow">
          <div className="workflow-section-heading"><div><Download size={17} /><h2>正式粗剪成片</h2></div><span>仅显示完整校验成功的版本</span></div>
          {currentArtifact ? (
            <>
              <video className="artifact-preview" controls preload="metadata" src={`${currentArtifact.download_url}?inline=1`} aria-label="当前成功成片" />
              <div className="artifact-actions">
                <a className="button button-primary" href={currentArtifact.download_url} download><Download size={16} />下载 MP4</a>
                <span>revision {currentArtifact.revision} · {(currentArtifact.size_bytes / (1024 * 1024)).toFixed(1)} MB</span>
              </div>
            </>
          ) : <div className="workflow-empty"><Download size={20} /><p>还没有成功成片。完成评估、选段确认和渲染后即可下载。</p></div>}
        </div>
      )}

      {workspace.pending_milestone && stage !== "planning" && (
        <div className="approval-action">
          <div><strong>需要你的确认</strong><p>批准绑定当前计划 revision 和hash；新计划会使旧批准失效。</p></div>
          <button className="button button-primary" type="button" disabled={controlsDisabled} onClick={() => void approve()}><CheckCircle2 size={16} />{approvalLabel}</button>
        </div>
      )}

      {workspace.jobs.length > 0 && stage !== "planning" && (
        <div className="job-list" aria-label="任务状态">
          {workspace.jobs.slice().reverse().slice(0, 4).map((job) => (
            <div className={`job-row is-${job.status}`} key={job.job_id}>
              <div><strong>{TYPE_LABELS[job.type] ?? job.type}</strong><span>{JOB_LABELS[job.status]} · attempt {job.attempt}</span></div>
              <progress max={1} value={job.progress} aria-label={`${TYPE_LABELS[job.type] ?? job.type}进度`} />
              {job.error_message && <p role="alert">{job.error_message}</p>}
              {jobWarnings(job).length > 0 && (
                <ul className="job-warnings">{jobWarnings(job).map((warning, index) => <li key={`${warning}-${index}`}>{warning}</li>)}</ul>
              )}
              {["queued", "running", "waiting_approval"].includes(job.status) && <button className="button button-quiet" type="button" disabled={controlsDisabled} onClick={() => void run(async () => { await cancelJob(workspace.project.project_id, job.job_id); })}>取消任务</button>}
              {["failed", "interrupted"].includes(job.status) && <button className="button button-secondary" type="button" disabled={controlsDisabled} onClick={() => void run(async () => {
                const latest = await onRefresh();
                await retryJob(latest.project.project_id, job.job_id, {
                  expected_revision: latest.project.project_revision,
                  idempotency_key: `retry-${crypto.randomUUID()}`,
                });
              })}><RefreshCw size={13} />重试任务</button>}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
