import { useEffect, useRef, useState } from "react";
import type { Timeline } from "../api/contracts";
import {
  createNormalizationAuthorization, previewNormalizationScope,
  type NormalizationScopePreviewResponse,
} from "../api/client";

type Props = {
  projectId: string;
  timeline: Timeline;
  purpose: "preview" | "export";
  disabled?: boolean;
  onAuthorized: (authorizationId: string | null) => void | Promise<void>;
  onCancel: () => void;
};

export function NormalizationConsent({ projectId, timeline, purpose, disabled, onAuthorized, onCancel }: Props) {
  const [allowDynamic, setAllowDynamic] = useState(false);
  const [scope, setScope] = useState<NormalizationScopePreviewResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sequence = useRef(0);
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // A retry can open below the current scroll position, and asynchronous scope
    // details can expand the dialog after its initially small mount layout.
    // Reveal the same single-purpose dialog without changing authorization state.
    root.current?.scrollIntoView?.({ block: "nearest" });
  }, [scope]);

  async function refresh(allow: boolean) {
    const id = ++sequence.current;
    setBusy(true);
    setError("");
    try {
      const next = await previewNormalizationScope(projectId, {
        timeline_id: timeline.id, expected_revision: timeline.revision,
        purpose, allow_dynamic: allow,
      });
      if (id === sequence.current) setScope(next);
    } catch (cause) {
      if (id === sequence.current) {
        setScope(null);
        setError(cause instanceof Error ? cause.message : "无法读取归一化许可范围");
      }
    } finally {
      if (id === sequence.current) setBusy(false);
    }
  }

  useEffect(() => { void refresh(false); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [projectId, timeline.id, timeline.revision, purpose]);

  async function confirm() {
    if (!scope || disabled) return;
    if (scope.base_revision !== timeline.revision || scope.timeline_id !== timeline.id) {
      setError("许可范围已陈旧，请重新读取当前 revision 的范围。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      let authorizationId: string | null = null;
      if (scope.authorization_required) {
        const authorization = await createNormalizationAuthorization(projectId, {
          timeline_id: timeline.id, expected_revision: timeline.revision, purpose,
          allow_dynamic: allowDynamic, ack_scope_digest: scope.scope_digest,
          idempotency_key: `norm-auth-${crypto.randomUUID()}`,
        });
        authorizationId = authorization.authorization_id;
      }
      await onAuthorized(authorizationId);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "归一化许可未生效");
    } finally {
      setBusy(false);
    }
  }

  return <div ref={root} className="normalization-consent" role="dialog" aria-label="归一化单次许可范围">
    <div className="normalization-consent-body">
      <strong>{purpose === "preview" ? "本次低清预览" : "本次导出"}的响度归一化许可范围</strong>
      <p>归一化作用于完整最终混音。默认仅线性安全增益；本地 FFmpeg 处理不调用付费 Provider，费用与技术许可分开；以下确认仅对当前 revision 与本次{purpose === "preview" ? "预览" : "导出"}单次生效。</p>
      <label>
        <input type="checkbox" aria-label="允许本次动态限幅" checked={allowDynamic} disabled={disabled || busy}
          onChange={(event) => { const value = event.target.checked; setAllowDynamic(value); void refresh(value); }} />
        允许本次动态限幅（线性不可行时可能使用显著压缩/限幅，最高约30dB衰减，非无损）
      </label>
      {scope && <>
        <p role="status">范围摘要 <code>{scope.scope_digest}</code> · Timeline revision {scope.base_revision} · {scope.allow_dynamic ? "允许动态（仍需按结果报告）" : "仅线性"}</p>
        {scope.overrides_protected_audio && <div role="alert">
          本次归一化会改变以下受保护音频片段的有效输出（用户须明确同意此范围）：
          <ul>{scope.affected_protected_clips.map((clip) => <li key={String(clip.clip_id)}>
            <code>{String(clip.clip_id)}</code>：{Array.isArray(clip.protected_properties) ? clip.protected_properties.join("、") : "受保护音频属性"}
          </li>)}</ul>
        </div>}
        {(scope.warnings ?? []).map((warning, index) => <p key={index} className="audio-cut-hint">{warning}</p>)}
      </>}
      {error && <p role="alert">{error} · 未创建或未使用任何许可；当前成片与时间轴未被替换。</p>}
    </div>
    <div className="clip-command-row normalization-consent-actions">
      <button className="button button-secondary" type="button" disabled={disabled || busy} onClick={() => void refresh(allowDynamic)}>重新读取当前范围</button>
      <button className="button button-primary" type="button" disabled={disabled || busy || !scope} onClick={() => void confirm()}>
        {scope?.authorization_required ? "确认范围并授权本次处理" : `确认并${purpose === "preview" ? "渲染预览" : "导出"}`}
      </button>
      <button className="button button-quiet" type="button" disabled={busy} onClick={onCancel}>取消</button>
    </div>
  </div>;
}
