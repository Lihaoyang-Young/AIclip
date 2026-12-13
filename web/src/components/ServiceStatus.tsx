import { AlertCircle, Check, LoaderCircle, RefreshCw } from "lucide-react";
import type { MetaState } from "../useAppMeta";

type Props = MetaState & { retry: () => void };

export function ServiceBadge({ meta }: { meta: Props }) {
  if (meta.status === "loading") {
    return <span className="service-badge is-loading" role="status"><LoaderCircle size={14} />正在连接服务</span>;
  }
  if (meta.status === "error") {
    return <span className="service-badge is-error"><AlertCircle size={14} />服务未连接</span>;
  }
  return <span className="service-badge is-ready"><Check size={14} />{meta.data.version}</span>;
}

export function ConnectionError({ meta }: { meta: Props }) {
  if (meta.status !== "error") return null;
  return (
    <div className="connection-error" role="alert">
      <AlertCircle size={20} aria-hidden="true" />
      <div><strong>暂时无法读取服务信息</strong><p>{meta.error} 页面布局仍可浏览。</p></div>
      <button className="button button-secondary" type="button" onClick={meta.retry}>
        <RefreshCw size={16} />重新连接
      </button>
    </div>
  );
}
