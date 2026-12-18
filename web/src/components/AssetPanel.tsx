import { useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, Film, LoaderCircle, Music2, RefreshCw, Video } from "lucide-react";
import {
  ApiError,
  getProject,
  listAssets,
  uploadAsset,
  type Asset,
  type Project,
} from "../api/client";

type UploadItem = {
  id: string;
  file: File;
  idempotencyKey: string;
  mediaType: "video" | "audio";
  loaded: number;
  total: number;
  status: "uploading" | "done" | "error";
  error: string | null;
};

type Props = {
  project: Project;
  workspaceAssets?: Asset[];
  selected: Asset | null;
  disabled?: boolean;
  onSelect: (asset: Asset) => void;
  onProjectChange: (project: Project) => void;
  onUploadingChange: (busy: boolean) => void;
};

function formatBytes(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDuration(asset: Asset): string {
  return `${((asset.source_range.end_us - asset.source_range.start_us) / 1_000_000).toFixed(2)} 秒`;
}

function sourceLabel(asset: Asset): string {
  if (asset.origin === "generated") {
    const review = asset.provenance?.review_status;
    return `AI生成 · 非实拍 · ${review === "adopted" ? "已采用" : review === "discarded" ? "已舍弃" : "待评估"}`;
  }
  return asset.media_type === "audio" ? "本地配乐/音频" : asset.probe.has_audio ? "实拍/上传 · 含原声" : "实拍/上传 · 无音轨";
}

export function AssetPanel({
  project,
  workspaceAssets,
  selected,
  disabled = false,
  onSelect,
  onProjectChange,
  onUploadingChange,
}: Props) {
  const [assets, setAssets] = useState<Asset[]>([]);
  const [loadState, setLoadState] = useState<"loading" | "ready" | "error">("loading");
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [items, setItems] = useState<UploadItem[]>([]);
  const [busy, setBusy] = useState(false);
  const controllers = useRef(new Map<string, AbortController>());
  const active = useRef(new Set<string>());
  const mounted = useRef(true);
  const localChanges = useRef(0);
  const workspaceChanges = useRef(0);

  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    const changeAtLoad = localChanges.current;
    const workspaceAtLoad = workspaceChanges.current;
    setAssets([]);
    setItems([]);
    setLoadState("loading");
    setLoadError(null);
    void listAssets(project.project_id, controller.signal).then((rows) => {
      if (controller.signal.aborted) return;
      setAssets((current) => {
        if (workspaceChanges.current !== workspaceAtLoad) return current;
        if (localChanges.current === changeAtLoad) return rows;
        // The list request may have completed on the server before an upload
        // committed. Keep later local Asset additions instead of erasing them.
        const listed = new Set(rows.map((asset) => asset.asset_id));
        return [...rows, ...current.filter((asset) => !listed.has(asset.asset_id))];
      });
      setLoadState("ready");
    }).catch((cause: unknown) => {
      if (controller.signal.aborted) return;
      setLoadState("error");
      setLoadError(cause instanceof Error ? cause.message : "无法读取素材，请重试。");
    });
    return () => {
      mounted.current = false;
      controller.abort();
      controllers.current.forEach((item) => item.abort());
      controllers.current.clear();
      active.current.clear();
      onUploadingChange(false);
    };
  }, [project.project_id, attempt, onUploadingChange]);

  useEffect(() => {
    if (workspaceAssets === undefined) return;
    workspaceChanges.current += 1;
    setAssets((current) => {
      const listed = new Set(workspaceAssets.map((asset) => asset.asset_id));
      // Assets are append-only in the current product. Do not let an older or
      // initially empty Workspace snapshot erase a concurrent list/upload;
      // same-id Workspace values still win for provenance/review updates.
      const notYetListed = current.filter((asset) => !listed.has(asset.asset_id));
      return [...workspaceAssets, ...notYetListed];
    });
    setLoadState("ready");
  }, [workspaceAssets]);

  function updateItem(id: string, changes: Partial<UploadItem>) {
    if (mounted.current) {
      setItems((current) => current.map((item) => item.id === id ? { ...item, ...changes } : item));
    }
  }

  function markActive(id: string, value: boolean) {
    if (value) active.current.add(id);
    else active.current.delete(id);
    const nextBusy = active.current.size > 0;
    setBusy(nextBusy);
    onUploadingChange(nextBusy);
  }

  async function runUpload(item: UploadItem) {
    if (active.current.has(item.id)) return;
    const controller = new AbortController();
    controllers.current.set(item.id, controller);
    markActive(item.id, true);
    updateItem(item.id, { status: "uploading", error: null, loaded: 0, total: item.file.size });
    try {
      const latest = await getProject(project.project_id, controller.signal);
      onProjectChange(latest);
      const result = await uploadAsset(project.project_id, {
        file: item.file,
        expectedRevision: latest.project_revision,
        idempotencyKey: item.idempotencyKey,
        mediaType: item.mediaType,
        signal: controller.signal,
        onProgress: (progress) => updateItem(item.id, progress),
      });
      if (controller.signal.aborted) return;
      localChanges.current += 1;
      setAssets((current) => current.some((asset) => asset.asset_id === result.asset.asset_id)
        ? current
        : [...current, result.asset]);
      updateItem(item.id, {
        status: "done",
        loaded: result.asset.size_bytes,
        total: result.asset.size_bytes,
      });
      onSelect(result.asset);
      const updated = await getProject(project.project_id, controller.signal);
      if (!controller.signal.aborted) onProjectChange(updated);
    } catch (cause) {
      if (controller.signal.aborted) return;
      updateItem(item.id, {
        status: "error",
        error: cause instanceof ApiError && cause.status === 409
          ? `${cause.message} 已读取最新版本时可安全重试。`
          : cause instanceof Error ? cause.message : "上传失败，请重试。",
      });
    } finally {
      controllers.current.delete(item.id);
      markActive(item.id, false);
    }
  }

  function startUploads(files: File[], mediaType: "video" | "audio" = "video") {
    const newItems: UploadItem[] = files.map((file) => ({
      id: crypto.randomUUID(),
      file,
      idempotencyKey: `upload-${crypto.randomUUID()}`,
      mediaType,
      loaded: 0,
      total: file.size,
      status: "uploading",
      error: null,
    }));
    setItems((current) => [...current, ...newItems]);
    void (async () => {
      for (const item of newItems) await runUpload(item);
    })();
  }

  return (
    <aside id="asset-panel" className="asset-panel" aria-label="素材库" aria-busy={loadState === "loading"}>
      <div className="panel-heading">
        <div><Film size={18} /><h2>素材库</h2></div>
        <span className="count-badge">{assets.length}</span>
      </div>
      <div className="asset-upload-control">
        <label htmlFor="asset-file-input">上传真实 MP4</label>
        <input
          id="asset-file-input"
          className="asset-file-input"
          type="file"
          accept=".mp4,video/mp4"
          multiple
          disabled={disabled || busy}
          onChange={(event) => {
            const files = Array.from(event.currentTarget.files ?? []);
            event.currentTarget.value = "";
            if (files.length > 0) startUploads(files);
          }}
        />
        <p>逐文件校验并保留原始素材；同名文件不会互相覆盖。</p>
        <label htmlFor="asset-audio-input">上传配乐/音频</label>
        <input
          id="asset-audio-input"
          className="asset-file-input"
          type="file"
          accept=".wav,.mp3,.m4a,audio/*"
          disabled={disabled || busy}
          onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = "";
            if (file) startUploads([file], "audio");
          }}
        />
      </div>
      {items.length > 0 && (
        <div className="upload-progress-list" aria-label="上传进度">
          {items.map((item) => {
            const percent = item.total > 0 ? Math.min(100, Math.round(item.loaded / item.total * 100)) : 0;
            return (
              <div className={`upload-progress-item is-${item.status}`} key={item.id}>
                <div className="upload-progress-heading">
                  {item.status === "uploading" ? <LoaderCircle className="spin" size={14} /> : item.status === "done" ? <CheckCircle2 size={14} /> : <AlertCircle size={14} />}
                  <span title={item.file.name}>{item.file.name}</span>
                  <span>{item.status === "done" ? "完成" : item.status === "uploading" ? `${percent}%` : "失败"}</span>
                </div>
                <progress max={100} value={percent} aria-label={`${item.file.name} 上传进度`} />
                {item.error && <p role="alert">{item.error}</p>}
                {item.status === "error" && (
                  <button className="button button-secondary" type="button" disabled={busy || disabled} onClick={() => void runUpload(item)}>
                    <RefreshCw size={13} />重试上传
                  </button>
                )}
              </div>
            );
          })}
        </div>
      )}
      {loadState === "loading" && <div className="asset-loading" role="status"><LoaderCircle className="spin" size={18} />正在读取素材</div>}
      {loadState === "error" && (
        <div className="asset-load-error" role="alert">
          <AlertCircle size={18} /><p>{loadError}</p>
          <button className="button button-secondary" type="button" onClick={() => setAttempt((value) => value + 1)}><RefreshCw size={14} />重新读取</button>
        </div>
      )}
      {loadState === "ready" && assets.length === 0 && (
        <div className="asset-empty">
          <div className="empty-illustration"><Video size={29} /></div>
          <h3>还没有素材</h3>
          <p>选择 MP4 后，这里会显示真实hash、可剪范围和原片预览。</p>
        </div>
      )}
      {assets.length > 0 && (
        <div className="asset-list" role="list" aria-label="项目素材">
          {assets.map((asset) => (
            <div role="listitem" key={asset.asset_id}>
              <button
                type="button"
                className={`asset-card ${selected?.asset_id === asset.asset_id ? "is-selected" : ""}`}
                aria-pressed={selected?.asset_id === asset.asset_id}
                onClick={() => onSelect(asset)}
              >
                <span className="asset-card-icon">{asset.media_type === "audio" ? <Music2 size={17} /> : <Video size={17} />}</span>
                <span className="asset-card-copy">
                  <strong title={asset.display_name}>{asset.display_name}</strong>
                  <span>{formatDuration(asset)} · {formatBytes(asset.size_bytes)}</span>
                  <span>{sourceLabel(asset)}</span>
                  <code title={asset.content_hash}>SHA-256 {asset.content_hash.slice(0, 12)}…</code>
                </span>
              </button>
            </div>
          ))}
        </div>
      )}
      <div className="panel-note"><CheckCircle2 size={16} /><span>原片只读保存；真实素材始终是作品的主体，AI补充素材会单独标记。</span></div>
    </aside>
  );
}
