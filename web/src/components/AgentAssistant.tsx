import { useEffect, useMemo, useState } from "react";
import { AlertCircle, CheckCircle2, LoaderCircle, Send, Sparkles, X } from "lucide-react";
import {
  ApiError,
  cancelJob,
  createAgentTask,
  createAuthorization,
  retryJob,
  type AgentContext,
  type AuthorizationCreateRequest,
  type Job,
  type Workspace,
} from "../api/client";
import type { Timeline } from "../api/contracts";
import type { TimelineSelection } from "./TimelineEditor";

type ProtectedProperty = AuthorizationCreateRequest["grants"][number]["property"];

type ProposalConflict = {
  clip_id: string;
  property: ProtectedProperty;
  old_value: unknown;
  new_value: unknown;
  old_digest: string;
  new_digest: string;
};

type AgentJobResult = {
  status?: string;
  proposal_id?: string;
  job_id?: string;
  timeline_id?: string;
  base_revision?: number;
  candidate_fingerprint?: string;
  summary?: string;
  conflicts?: ProposalConflict[];
  new_revision?: number;
  transaction_id?: string;
  authorized_properties?: { clip_id: string; property: string }[];
  model?: string;
  provider_calls?: number;
};

type Props = {
  workspace: Workspace;
  stageLabel: string;
  timeline: Timeline | null;
  selection: TimelineSelection | null;
  playheadUs: number;
  disabled: boolean;
  projectRevision?: number;
  onRefresh: () => Promise<Workspace>;
};

const PROPERTY_LABELS: Record<string, string> = {
  asset_id: "素材",
  source_in: "源入点",
  source_out: "源出点",
  timeline_start: "成片位置",
  duration_us: "片段时长",
  volume: "音量",
  muted: "静音",
  text: "文字",
  transition: "镜头转场",
  audio_gain_policy: "实际音量策略（含音量曲线、淡入淡出与关联转场）",
  visual_opacity_policy: "实际透明度策略（含曲线、渐变与转场）",
};

function clock(value: number): string {
  const total = Math.max(0, value / 1_000_000);
  const minutes = Math.floor(total / 60);
  return `${String(minutes).padStart(2, "0")}:${(total - minutes * 60).toFixed(3).padStart(6, "0")}`;
}

function formatValue(property: string, value: unknown): string {
  if (value && typeof value === "object" && (value as { removed?: boolean }).removed) return "删除";
  if (typeof value === "number" && ["source_in", "source_out", "timeline_start", "duration_us"].includes(property)) {
    return `${(value / 1_000_000).toFixed(3)}s`;
  }
  if (typeof value === "boolean") return value ? "是" : "否";
  if (value === null || value === undefined) return "无";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function agentResult(job: Job | null): AgentJobResult | null {
  if (!job || !job.result || typeof job.result !== "object") return null;
  return job.result as AgentJobResult;
}

function latestAgentJob(workspace: Workspace): Job | null {
  for (let index = workspace.jobs.length - 1; index >= 0; index -= 1) {
    if (workspace.jobs[index].type === "agent_edit") return workspace.jobs[index];
  }
  return null;
}

export function AgentAssistant({
  workspace, stageLabel, timeline, selection, playheadUs, disabled, onRefresh, projectRevision,
}: Props) {
  const [instruction, setInstruction] = useState("");
  const [removedChips, setRemovedChips] = useState<Set<string>>(new Set());
  const [sending, setSending] = useState(false);
  const [actionBusy, setActionBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [selectedGrants, setSelectedGrants] = useState<Set<string>>(new Set());
  const [adjacentFor, setAdjacentFor] = useState<string | null>(null);

  const projectId = workspace.project.project_id;
  const expectedProjectRevision = projectRevision ?? workspace.project.project_revision;
  useEffect(() => {
    setInstruction("");
    setRemovedChips(new Set());
    setError(null);
    setNotice(null);
  }, [projectId]);

  const job = useMemo(() => latestAgentJob(workspace), [workspace]);
  const result = useMemo(() => agentResult(job), [job]);
  const conflicts = Array.isArray(result?.conflicts) ? result!.conflicts! : [];
  const proposalKey = job?.status === "waiting_approval" && result?.status === "approval_required"
    ? `${job.job_id}:${result.base_revision}:${result.candidate_fingerprint}`
    : "";
  useEffect(() => {
    if (!proposalKey) return;
    setSelectedGrants(new Set(conflicts.map((conflict) => `${conflict.clip_id}:${conflict.property}`)));
  }, [proposalKey]);

  function removeChip(key: string) {
    setRemovedChips((current) => new Set(current).add(key));
  }

  const clipKey = selection ? `clip:${selection.clipId}` : "";
  const trackKey = selection ? `track:${selection.trackId}` : "";
  const clipIncluded = Boolean(selection && !removedChips.has(clipKey));
  const trackIncluded = Boolean(selection && !removedChips.has(trackKey));
  const playheadIncluded = !removedChips.has("playhead");
  const nextClip = useMemo(() => {
    if (!timeline || !selection) return null;
    const track = timeline.tracks.find((t) => t.id === selection.trackId && t.kind === "video");
    const ordered = [...(track?.clips ?? [])].sort((a, b) => a.timeline_start - b.timeline_start);
    return ordered[ordered.findIndex((c) => c.id === selection.clipId) + 1] ?? null;
  }, [timeline, selection, adjacentFor]);
  const nextIncluded = Boolean(nextClip && adjacentFor === selection?.clipId && !removedChips.has(`clip:${nextClip.id}`));

  const context: AgentContext | null = useMemo(() => {
    if (!timeline) return null;
    return {
      project_id: projectId,
      active_stage: workspace.project.active_stage,
      timeline_revision: timeline.revision,
      playhead_us: playheadIncluded ? playheadUs : 0,
      selected_clip_ids: [...(clipIncluded && selection ? [selection.clipId] : []),
        ...(nextIncluded && nextClip ? [nextClip.id] : [])],
      selected_track_id: trackIncluded && selection ? selection.trackId : null,
    };
  }, [
    timeline, projectId, workspace.project.active_stage, playheadIncluded, playheadUs,
    clipIncluded, selection, trackIncluded, nextIncluded, nextClip,
  ]);

  async function submitTask() {
    if (!context || !instruction.trim() || sending || disabled) return;
    setSending(true);
    setError(null);
    setNotice(null);
    try {
      const created = await createAgentTask(projectId, {
        instruction: instruction.trim(),
        context,
        expected_revision: expectedProjectRevision,
        idempotency_key: `agent-${crypto.randomUUID()}`,
      });
      setNotice(created.created
        ? "已提交给 AI。规划期间仍可手动编辑时间轴；若时间轴变化，旧结果会冲突而不会覆盖。"
        : "该 AI 请求已存在，返回原任务。");
      setInstruction("");
      await onRefresh().catch(() => undefined);
    } catch (cause) {
      const conflict = cause instanceof ApiError && cause.status === 409;
      setError(`${cause instanceof Error ? cause.message : "提交 AI 请求失败。"}${conflict ? " 请确认上下文与最新 revision 后重试。" : ""}`);
      if (conflict) await onRefresh().catch(() => undefined);
    } finally {
      setSending(false);
    }
  }

  async function approveProposal() {
    if (!result || !result.timeline_id || typeof result.base_revision !== "number" || actionBusy) return;
    const grants = conflicts
      .map((conflict) => ({ clip_id: conflict.clip_id, property: conflict.property }))
      .filter((grant) => selectedGrants.has(`${grant.clip_id}:${grant.property}`));
    if (grants.length === 0) {
      setError("请至少勾选一个要授权的具体属性。");
      return;
    }
    setActionBusy(true);
    setError(null);
    setNotice(null);
    try {
      const approved = await createAuthorization(projectId, {
        timeline_id: result.timeline_id,
        expected_revision: result.base_revision,
        job_id: result.job_id ?? job!.job_id,
        grants,
        idempotency_key: `approve-${crypto.randomUUID()}`,
      });
      setNotice(`已逐字段授权并应用整批编辑（revision ${approved.new_revision}），可在时间轴一次撤销。`);
      await onRefresh().catch(() => undefined);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "授权失败，请重新提出 AI 修改。");
      await onRefresh().catch(() => undefined);
    } finally {
      setActionBusy(false);
    }
  }

  async function cancelCurrent() {
    if (!job || actionBusy) return;
    setActionBusy(true);
    setError(null);
    try {
      await cancelJob(projectId, job.job_id);
      setNotice("已请求取消 AI 任务；取消后的结果不会修改时间轴。");
      await onRefresh().catch(() => undefined);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "取消 AI 任务失败。");
    } finally {
      setActionBusy(false);
    }
  }

  async function retryCurrent() {
    if (!job || actionBusy) return;
    setActionBusy(true);
    setError(null);
    try {
      await retryJob(projectId, job.job_id, {
        expected_revision: expectedProjectRevision,
        idempotency_key: `agent-retry-${crypto.randomUUID()}`,
      });
      setNotice("已重试 AI 任务，将按当前时间轴重新校验。");
      await onRefresh().catch(() => undefined);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "重试 AI 任务失败。");
    } finally {
      setActionBusy(false);
    }
  }

  const jobRunning = job !== null && (job.status === "queued" || job.status === "running");
  const waitingApproval = job?.status === "waiting_approval" && result?.status === "approval_required";
  const applied = job?.status === "succeeded" && result?.status === "applied";
  const clipName = selection ? selection.clipLabel : "";
  const hasRemoved = removedChips.size > 0;

  return (
    <div className="agent-assistant">
      <div className="panel-heading">
        <div><Sparkles size={18} /><h2>AI 剪辑助手</h2></div>
        <span className="assistant-status">{jobRunning ? "规划中" : waitingApproval ? "待批准" : "DU-06"}</span>
      </div>
      <div className="assistant-context" aria-label="AI 上下文芯片">
        <span>当前上下文</span>
        <div className="assistant-chips">
          <span className="context-chip" data-chip="project">项目 {workspace.project.name}</span>
          <span className="context-chip" data-chip="stage">阶段 {stageLabel}</span>
          <span className="context-chip" data-chip="revision">
            {timeline ? `Timeline revision ${timeline.revision}` : "Timeline 未初始化"}
          </span>
          {selection && clipIncluded && (
            <span className="context-chip" data-chip="clip">
              片段 {clipName}
              <button type="button" className="chip-remove" aria-label={`移除上下文：片段 ${clipName}`} onClick={() => removeChip(clipKey)}><X size={12} /></button>
            </span>
          )}
          {nextClip && nextIncluded && <span className="context-chip" data-chip="next-clip">
            下一镜 {workspace.assets.find((asset) => asset.asset_id === nextClip.asset_id)?.display_name ?? nextClip.id}
            <button type="button" className="chip-remove" aria-label="移除上下文：下一镜"
              onClick={() => removeChip(`clip:${nextClip.id}`)}><X size={12} /></button>
          </span>}
          {selection && nextClip
            && adjacentFor !== selection.clipId && <button type="button" className="button button-quiet"
              onClick={() => setAdjacentFor(selection.clipId)}>附加下一镜上下文（两镜头转场）</button>}
          {selection && trackIncluded && (
            <span className="context-chip" data-chip="track">
              轨道 {selection.trackName}
              <button type="button" className="chip-remove" aria-label={`移除上下文：轨道 ${selection.trackName}`} onClick={() => removeChip(trackKey)}><X size={12} /></button>
            </span>
          )}
          {playheadIncluded && (
            <span className="context-chip" data-chip="playhead">
              播放位置 {clock(playheadUs)}
              <button type="button" className="chip-remove" aria-label="移除上下文：播放位置" onClick={() => removeChip("playhead")}><X size={12} /></button>
            </span>
          )}
        </div>
        {hasRemoved && (
          <button type="button" className="button button-quiet agent-restore-context" onClick={() => setRemovedChips(new Set())}>恢复已移除的上下文</button>
        )}
        {selection && !clipIncluded && <p className="agent-context-note">片段引用已移除：本次请求不会附带该片段 ID。</p>}
      </div>
      {error && <div className="assistant-error" role="alert"><AlertCircle size={15} /><span>{error}</span></div>}
      {notice && <div className="assistant-notice" role="status"><CheckCircle2 size={15} /><span>{notice}</span></div>}

      {job && (
        <div className={`agent-job-card is-${job.status}`} role="region" aria-label="AI 任务状态">
          {jobRunning && (
            <>
              <p role="status"><LoaderCircle className="spin" size={15} /> AI 正在规划编辑（{job.status === "queued" ? "排队中" : "运行中"}），不会冻结手动编辑。</p>
              <button type="button" className="button button-quiet" disabled={actionBusy} onClick={() => void cancelCurrent()}>取消 AI 任务</button>
            </>
          )}
          {waitingApproval && result && (
            <>
              <p><strong>受保护的手动属性需要确认</strong></p>
              <p>{result.summary || "AI 想修改你手动设置过的属性；授权只覆盖下列具体字段。"}</p>
              <ul className="agent-conflicts">
                {conflicts.map((conflict) => {
                  const grantKey = `${conflict.clip_id}:${conflict.property}`;
                  return (
                    <li key={grantKey}>
                      <label>
                        <input
                          type="checkbox"
                          checked={selectedGrants.has(grantKey)}
                          onChange={(event) => {
                            setSelectedGrants((current) => {
                              const next = new Set(current);
                              if (event.target.checked) next.add(grantKey); else next.delete(grantKey);
                              return next;
                            });
                          }}
                        />
                        <span>
                          片段 {conflict.clip_id} · {PROPERTY_LABELS[conflict.property] ?? conflict.property}：
                          {formatValue(conflict.property, conflict.old_value)}
                          {" → "}
                          {formatValue(conflict.property, conflict.new_value)}
                        </span>
                      </label>
                    </li>
                  );
                })}
              </ul>
              <button type="button" className="button button-primary" disabled={actionBusy} onClick={() => void approveProposal()}>
                允许本次覆盖
              </button>
              <p className="agent-hint">批准只绑定当前 revision、对象与这些字段，消费一次；时间轴或撤销变化后旧提案自动失效。</p>
            </>
          )}
          {applied && result && (
            <p role="status"><CheckCircle2 size={15} /> AI 已整批应用：{result.summary || "编辑已完成"}（revision {result.new_revision}，可一次撤销）。</p>
          )}
          {job.status === "failed" && (
            <>
              <p role="alert"><AlertCircle size={15} /> {job.error_code === "revision_conflict"
                ? "时间轴在 AI 运行期间已被修改，迟到结果未覆盖；请基于最新版本重新提出。"
                : job.error_message || "AI 任务失败。"}</p>
              {(job.error_code === "provider_error" || job.error_code === "provider_timeout") && (
                <button type="button" className="button button-quiet" disabled={actionBusy} onClick={() => void retryCurrent()}>重试 AI 任务</button>
              )}
            </>
          )}
          {job.status === "cancelled" && (
            <p role="alert">{job.error_code === "proposal_stale"
              ? "旧提案已失效：等待批准期间时间轴发生变化，请重新提出。"
              : "AI 任务已取消，未修改时间轴。"}</p>
          )}
          {job.status === "interrupted" && (
            <>
              <p role="alert">AI 任务因重启中断，可安全重试。</p>
              <button type="button" className="button button-quiet" disabled={actionBusy} onClick={() => void retryCurrent()}>重试 AI 任务</button>
            </>
          )}
        </div>
      )}

      <div className="agent-compose">
        <label htmlFor="agent-instruction">告诉 AI 想怎么改</label>
        <textarea
          id="agent-instruction"
          rows={3}
          value={instruction}
          disabled={disabled || sending || !timeline}
          placeholder="例如：把选中的片段缩短到 0.5 秒"
          onChange={(event) => setInstruction(event.target.value)}
        />
        <button
          type="button"
          className="button button-primary"
          disabled={disabled || sending || !timeline || !instruction.trim()}
          onClick={() => void submitTask()}
        >
          {sending ? <LoaderCircle className="spin" size={15} /> : <Send size={15} />}
          {sending ? "提交中…" : "发送给 AI"}
        </button>
        <p className="agent-hint">AI 只能使用与 GUI 相同的受控编辑命令；不直接写文件、数据库或调用 FFmpeg。</p>
      </div>
    </div>
  );
}
