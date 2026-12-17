import { useEffect, useRef, useState } from "react";
import { cancelJob, createTimelinePreview, getJob, type Job, type Timeline } from "../api/client";
import { NormalizationConsent } from "./NormalizationConsent";

/** Separate polling/fencing from workspace refresh: an old workspace cannot
 * stop this preview's polling or replace a newer revision's video. */
export function RenderedPreview({ timeline }: { timeline: Timeline }) {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [showConsent, setShowConsent] = useState(false);
  const normalized = timeline.audio_master?.normalization === "normalize";
  const identity = `${timeline.project_id}:${timeline.id}:${timeline.revision}`;
  const current = useRef(identity);
  current.current = identity;
  useEffect(() => { setJob(null); setError(""); setBusy(false); setShowConsent(false); }, [identity]);
  useEffect(() => {
    if (!job || !["queued", "running"].includes(job.status)) return;
    let disposed = false;
    const timer = setInterval(() => {
      void getJob(timeline.project_id, job.job_id).then((next) => {
        if (!disposed && current.current === identity) setJob(next);
      }).catch((cause) => { if (!disposed && current.current === identity) setError(String(cause)); });
    }, 700);
    return () => { disposed = true; clearInterval(timer); };
  }, [job?.job_id, job?.status, identity]);
  async function create(authorizationId: string | null = null) {
    setBusy(true); setError("");
    try {
      const result = await createTimelinePreview(timeline.project_id, {
        timeline_id: timeline.id, expected_revision: timeline.revision,
        idempotency_key: `preview-${crypto.randomUUID()}`,
        ...(authorizationId ? { normalization_authorization_id: authorizationId } : {}),
      });
      if (current.current === identity) { setJob(result.job); setShowConsent(false); }
    } catch (cause) { if (current.current === identity) setError(String(cause)); }
    finally { if (current.current === identity) setBusy(false); }
  }
  const result = job?.result as Record<string, unknown> | undefined;
  const ready = job?.status === "succeeded" && result?.timeline_id === timeline.id
    && result?.timeline_revision === timeline.revision && typeof result?.artifact_id === "string";
  return <div className="rendered-preview" aria-label="低清渲染预览">
    <div className="rendered-preview-heading">
      <button className="button button-secondary" type="button" disabled={busy || ["queued", "running"].includes(job?.status ?? "")}
        onClick={() => { if (normalized) setShowConsent(true); else void create(); }}>渲染低清预览（640×360）</button>
      <span role="status">{job ? `渲染预览 · ${job.status} · revision ${timeline.revision}` : normalized ? "含响度归一化：需先确认本次许可范围，低清预览与成片使用相同配置" : "转场/音频淡化待低清渲染；下方即时画面与音量为近似"}</span>
    </div>
    {showConsent && <NormalizationConsent projectId={timeline.project_id} timeline={timeline} purpose="preview"
      disabled={busy} onCancel={() => setShowConsent(false)} onAuthorized={(authId) => create(authId)} />}
    {job && ["queued", "running"].includes(job.status) && <button type="button" onClick={() => {
      void cancelJob(timeline.project_id, job.job_id).then((next) => { if (current.current === identity) setJob(next); }).catch((cause) => setError(String(cause)));
    }}>取消低清预览</button>}
    {(error || (job && ["failed", "cancelled", "interrupted"].includes(job.status))) && <div className="rendered-preview-feedback">
      {error && <p role="alert">{error} · 可重试；正式成片未被替换。</p>}
      {job && ["failed", "cancelled", "interrupted"].includes(job.status) && <p>{job.error_message ?? "预览未完成，可重新渲染"}</p>}
      {job?.status === "failed" && normalized && !showConsent && <button className="button button-secondary" type="button" onClick={() => setShowConsent(true)}>配置本次归一化许可</button>}
    </div>}
    {ready && <video aria-label="FFmpeg低清渲染预览" controls preload="metadata"
      src={`/api/projects/${encodeURIComponent(timeline.project_id)}/artifacts/${encodeURIComponent(String(result.artifact_id))}/download`} />}
  </div>;
}
