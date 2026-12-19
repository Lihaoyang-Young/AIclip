import { useEffect, useRef, useState, type ComponentType } from "react";
import {
  AlertCircle,
  ChevronLeft,
  Clapperboard,
  Download,
  Film,
  FolderOpen,
  Lightbulb,
  LoaderCircle,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  RefreshCw,
  Scissors,
  Sparkles,
} from "lucide-react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  ApiError,
  getProject,
  getWorkspace,
  updateProject,
  type Asset,
  type Project,
  type StageId,
  type Workspace,
} from "../api/client";
import { AgentAssistant } from "../components/AgentAssistant";
import { AssetPanel } from "../components/AssetPanel";
import { GenerationPanel } from "../components/GenerationPanel";
import { WorkflowPanel } from "../components/WorkflowPanel";
import { MatchingPanel } from "../components/MatchingPanel";
import { PlanningPanel } from "../components/PlanningPanel";
import { commitWorkspaceSnapshot } from '../workspaceSnapshot';
import { ConnectionError, ServiceBadge } from "../components/ServiceStatus";
import { TimelineEditor, type TimelineSelection } from "../components/TimelineEditor";
import { TimelinePreview } from "../components/TimelinePreview";
import { UserMenu } from "../components/UserMenu";
import type { MetaState } from "../useAppMeta";

type Icon = ComponentType<{ size?: number; strokeWidth?: number; "aria-hidden"?: boolean }>;
type Stage = { id: StageId; label: string; shortLabel: string; title: string; description: string; icon: Icon };

const STAGES: Stage[] = [
  { id: "planning", label: "拍摄规划", shortLabel: "规划", title: "先把想法说清楚", description: "从一句创意出发，逐步整理脚本、分镜和必拍清单。也可以随时跳过规划，直接剪辑已有素材。", icon: Lightbulb },
  { id: "assets", label: "素材准备", shortLabel: "素材", title: "把需要的画面放在一起", description: "上传真实 MP4，核对hash、可剪范围和原片预览，再创建持久素材评估任务。", icon: FolderOpen },
  { id: "editing", label: "智能剪辑", shortLabel: "剪辑", title: "把片段组织成完整故事", description: "核对 AI 的创作计划、素材依据与选段理由，确认后交给独立 Worker 渲染。", icon: Scissors },
  { id: "delivery", label: "成片交付", shortLabel: "交付", title: "检查、导出、分享", description: "仅预览和下载完整校验成功的成片；新任务失败时保留上一成功版本。", icon: Download },
];

type LoadState =
  | { status: "loading" | "ready"; error: null; statusCode: null }
  | { status: "error"; error: string; statusCode: number | null };
type SaveState = {
  status: "saved" | "saving" | "error" | "conflict";
  message: string | null;
  currentRevision: number | null;
  target: StageId | null;
};

const savedState: SaveState = { status: "saved", message: null, currentRevision: null, target: null };
type Props = { meta: MetaState & { retry: () => void } };

function isStageId(value: string | undefined): value is StageId {
  return STAGES.some((stage) => stage.id === value);
}

/**
 * A workspace snapshot is internally inconsistent when it references a newer
 * timeline_ref or carries an applied Agent terminal result whose revision is
 * ahead of the embedded Timeline. Applying it would leave the editor on stale
 * IR after polling stops; callers reject it and resynchronize visibly.
 */
export function workspaceTimelineMismatch(workspace: Workspace): number | null {
  const timelineRevision = workspace.timeline?.revision ?? 0;
  const refRevision = workspace.timeline_ref?.revision;
  if (typeof refRevision === "number" && refRevision !== timelineRevision) {
    return Math.max(refRevision, timelineRevision);
  }
  for (let index = workspace.jobs.length - 1; index >= 0; index -= 1) {
    const job = workspace.jobs[index];
    if (job.type !== "agent_edit" || !job.result || typeof job.result !== "object") continue;
    const result = job.result as { status?: unknown; new_revision?: unknown };
    if (
      result.status === "applied"
      && typeof result.new_revision === "number"
      && Number.isInteger(result.new_revision)
      && result.new_revision > timelineRevision
    ) {
      return result.new_revision;
    }
  }
  return null;
}

function saveFailure(cause: unknown, target: StageId): SaveState {
  const conflict = cause instanceof ApiError && cause.status === 409;
  return {
    status: conflict ? "conflict" : "error",
    message: cause instanceof Error ? cause.message : "保存失败，请重试。",
    currentRevision: cause instanceof ApiError ? cause.currentRevision : null,
    target,
  };
}

export function WorkspacePage({ meta }: Props) {
  const { projectId, stageId } = useParams();
  const requestedStage = isStageId(stageId) ? stageId : null;
  const navigate = useNavigate();
  const location = useLocation();
  const [project, setProject] = useState<Project | null>(null);
  const [loadState, setLoadState] = useState<LoadState>({ status: "loading", error: null, statusCode: null });
  const [saveState, setSaveState] = useState<SaveState>(savedState);
  const [attempt, setAttempt] = useState(0);
  const [assetsOpen, setAssetsOpen] = useState(true);
  const [assistantOpen, setAssistantOpen] = useState(true);
  const [selectedAsset, setSelectedAsset] = useState<Asset | null>(null);
  const [proxyAssets, setProxyAssets] = useState<Set<string>>(new Set());
  const [uploading, setUploading] = useState(false);
  const [workflow, setWorkflow] = useState<Workspace | null>(null);
  const [workflowError, setWorkflowError] = useState<string | null>(null);
  const [workflowBusy, setWorkflowBusy] = useState(false);
  const [resyncTick, setResyncTick] = useState(0);
  const [selectedTimelineClip, setSelectedTimelineClip] = useState<TimelineSelection | null>(null);
  const [playheadUs, setPlayheadUs] = useState(0);
  const resyncStreakRef = useRef(0);
  const saveLock = useRef(false);
  const activeProjectIdRef = useRef<string | undefined>(projectId);
  activeProjectIdRef.current = projectId;
  const workspaceRequestSeq = useRef(0);
  const appliedWorkspaceRef = useRef<{ projectId: string; projectRevision: number; timelineRevision: number } | null>(null);
  const latestWorkspaceRef = useRef<Workspace | null>(workflow);
  const latestProjectRef = useRef<Project | null>(project);
  latestProjectRef.current = project;

  useEffect(() => {
    setSelectedAsset(null);
    setProxyAssets(new Set());
    setWorkflow(null);
    latestWorkspaceRef.current = null;
    appliedWorkspaceRef.current = null;
    setWorkflowError(null);
    setWorkflowBusy(false);
    setSelectedTimelineClip(null);
    setPlayheadUs(0);
    resyncStreakRef.current = 0;
  }, [projectId]);

  useEffect(() => {
    if (!projectId || !requestedStage) return;
    const currentProjectId = projectId;
    const currentStage = requestedStage;
    const controller = new AbortController();
    setLoadState({ status: "loading", error: null, statusCode: null });
    setProject((current) => current?.project_id === currentProjectId ? current : null);

    async function load() {
      let loaded: Project;
      try {
        loaded = await getProject(currentProjectId, controller.signal);
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setProject(null);
        const statusCode = cause instanceof ApiError ? cause.status : null;
        setLoadState({
          status: "error",
          error: statusCode === 404 || statusCode === 403
            ? "项目不存在或无权访问，请返回项目首页。"
            : cause instanceof Error ? cause.message : "无法读取项目，请重试。",
          statusCode,
        });
        return;
      }
      if (controller.signal.aborted) return;
      setProject(loaded);
      setLoadState({ status: "ready", error: null, statusCode: null });

      // A pasted project deep link selects a real stage, never another project.
      // Reconcile its active_stage with the same CAS contract as button navigation.
      if (loaded.active_stage !== currentStage) {
        saveLock.current = true;
        setSaveState({ status: "saving", message: null, currentRevision: null, target: currentStage });
        try {
          const updated = await updateProject(
            loaded.project_id,
            { active_stage: currentStage },
            loaded.project_revision,
          );
          if (controller.signal.aborted) return;
          setProject(updated);
          setSaveState(savedState);
        } catch (cause) {
          if (!controller.signal.aborted) setSaveState(saveFailure(cause, currentStage));
        } finally {
          saveLock.current = false;
        }
      } else {
        setSaveState(savedState);
      }
    }
    void load();
    return () => controller.abort();
  }, [projectId, requestedStage, attempt]);

  const shouldPoll = workflow?.jobs.some((job) => job.status === "queued" || job.status === "running") ?? false;

  function workspaceResponseIsOlder(requestProjectId: string, loaded: Workspace): boolean {
    const timelineRevision = loaded.timeline?.revision ?? 0;
    const applied = appliedWorkspaceRef.current;
    if (applied && applied.projectId === requestProjectId
      && (loaded.project.project_revision < applied.projectRevision || timelineRevision < applied.timelineRevision)) {
      return true;
    }
    const existingProject = latestProjectRef.current;
    return Boolean(existingProject && existingProject.project_id === requestProjectId
      && loaded.project.project_revision < existingProject.project_revision);
  }

  function applyWorkspaceResponse(requestProjectId: string, loaded: Workspace): boolean {
    if (activeProjectIdRef.current !== requestProjectId) return false;
    if (loaded.project.project_id !== requestProjectId) return false;
    if (workspaceResponseIsOlder(requestProjectId, loaded)) return false;
    if (workspaceTimelineMismatch(loaded) !== null) return false;
    const timelineRevision = loaded.timeline?.revision ?? 0;
    appliedWorkspaceRef.current = {
      projectId: requestProjectId,
      projectRevision: loaded.project.project_revision,
      timelineRevision,
    };
    latestProjectRef.current = loaded.project;
    commitWorkspaceSnapshot(latestWorkspaceRef, loaded);
    setWorkflow(loaded);
    setWorkflowError(null);
    setProject((current) => (
      current?.project_id === loaded.project.project_id
      && current.project_revision >= loaded.project.project_revision
        ? current
        : loaded.project
    ));
    return true;
  }

  function reportInconsistentSnapshot(loaded: Workspace): number {
    const expected = workspaceTimelineMismatch(loaded);
    const currentRevision = loaded.timeline?.revision ?? 0;
    setWorkflowError(
      `检测到工作区快照未同步到最新Agent结果 revision ${expected ?? currentRevision}（当前Timeline revision ${currentRevision}）；`
      + "已拒绝陈旧快照并立即重新同步。",
    );
    return expected ?? currentRevision;
  }

  function scheduleImmediateResync(force = false): void {
    if (force || resyncStreakRef.current < 3) {
      if (!force) resyncStreakRef.current += 1;
      setResyncTick((value) => value + 1);
    }
  }

  async function refreshWorkflow(): Promise<Workspace> {
    if (!projectId) throw new Error("项目尚未加载，请稍后重试。");
    const requestProjectId = projectId;
    const requestSeq = ++workspaceRequestSeq.current;
    try {
      const loaded = await getWorkspace(requestProjectId);
      const current = latestWorkspaceRef.current;
      if (activeProjectIdRef.current !== requestProjectId) return loaded;
      if (!workspaceResponseIsOlder(requestProjectId, loaded) && workspaceTimelineMismatch(loaded) !== null) {
        reportInconsistentSnapshot(loaded);
        scheduleImmediateResync(true);
        return current && current.project.project_id === requestProjectId ? current : loaded;
      }
      if (applyWorkspaceResponse(requestProjectId, loaded)) {
        resyncStreakRef.current = 0;
        return loaded;
      }
      return current && current.project.project_id === requestProjectId ? current : loaded;
    } catch (cause) {
      if (activeProjectIdRef.current === requestProjectId && requestSeq === workspaceRequestSeq.current) {
        setWorkflowError(cause instanceof Error ? cause.message : "无法读取工作流，请重试。");
      }
      throw cause;
    }
  }

  useEffect(() => {
    if (!projectId || loadState.status !== "ready") return;
    const controller = new AbortController();
    const requestProjectId = projectId;
    const load = async () => {
      const requestSeq = ++workspaceRequestSeq.current;
      try {
        const loaded = await getWorkspace(requestProjectId, controller.signal);
        if (controller.signal.aborted) return;
        if (activeProjectIdRef.current !== requestProjectId) return;
        if (!workspaceResponseIsOlder(requestProjectId, loaded) && workspaceTimelineMismatch(loaded) !== null) {
          reportInconsistentSnapshot(loaded);
          scheduleImmediateResync();
          return;
        }
        if (applyWorkspaceResponse(requestProjectId, loaded)) {
          resyncStreakRef.current = 0;
        }
      } catch (cause) {
        if (controller.signal.aborted) return;
        if (activeProjectIdRef.current === requestProjectId && requestSeq === workspaceRequestSeq.current) {
          setWorkflowError(cause instanceof Error ? cause.message : "无法读取工作流，请重试。");
        }
      }
    };
    void load();
    const interval = shouldPoll ? window.setInterval(() => void load(), 1000) : null;
    return () => {
      controller.abort();
      if (interval !== null) window.clearInterval(interval);
    };
  }, [projectId, loadState.status, project?.project_revision, shouldPoll, resyncTick]);

  async function changeStage(target: StageId, force = false) {
    if (!project || !requestedStage || saveLock.current || loadState.status !== "ready" || workflowBusy) return;
    if (!force && target === requestedStage && project.active_stage === target) return;
    saveLock.current = true;
    setSaveState({ status: "saving", message: null, currentRevision: null, target });
    try {
      // Background analysis/render may advance project state while the user clicks.
      const latest = await getProject(project.project_id);
      setProject(latest);
      const updated = await updateProject(
        project.project_id,
        { active_stage: target },
        latest.project_revision,
      );
      setProject(updated);
      setSaveState(savedState);
      setSelectedAsset(null);
      if (target !== requestedStage) {
        navigate(`/projects/${encodeURIComponent(updated.project_id)}/workspace/${target}`);
      }
    } catch (cause) {
      setSaveState(saveFailure(cause, target));
    } finally {
      saveLock.current = false;
    }
  }

  if (!projectId || !requestedStage) {
    return (
      <main className="not-found">
        <span className="brand-mark"><Clapperboard size={24} /></span>
        <p className="section-kicker">无效工作区链接</p>
        <h1>没有找到这个创作阶段</h1>
        <p>请回到项目首页，从真实项目进入拍摄规划、素材准备、智能剪辑或成片交付。</p>
        <Link className="button button-primary" to="/">返回项目首页</Link>
      </main>
    );
  }

  if (loadState.status === "error") {
    const missing = loadState.statusCode === 404 || loadState.statusCode === 403;
    return (
      <main className="not-found workspace-load-error">
        <span className="brand-mark"><Clapperboard size={24} /></span>
        <p className="section-kicker">{missing ? "项目不可用" : "连接失败"}</p>
        <h1>{missing ? "无法打开这个项目" : "暂时无法读取项目"}</h1>
        <p role="alert">{loadState.error}</p>
        <p>{missing ? "项目可能已删除、不存在，或不属于当前账号。" : "项目没有被修改，可以检查服务后重试。"}</p>
        <div className="not-found-actions">
          {loadState.statusCode === 401 && <Link className="button button-primary" to="/login" state={{ from: location.pathname }}>重新登录</Link>}
          {loadState.statusCode !== 404 && loadState.statusCode !== 403 && loadState.statusCode !== 401 && (
            <button className="button button-primary" type="button" onClick={() => setAttempt((value) => value + 1)}><RefreshCw size={16} />重试</button>
          )}
          <Link className="button button-secondary" to="/">返回项目首页</Link>
        </div>
      </main>
    );
  }

  if (!project) {
    return (
      <main className="session-page" aria-busy="true">
        <LoaderCircle className="spin" size={23} />
        <h1>正在打开项目</h1>
        <p role="status">正在读取项目名称和保存进度…</p>
      </main>
    );
  }

  const stage = STAGES.find((item) => item.id === requestedStage)!;
  const StageIcon = stage.icon;
  const saving = saveState.status === "saving";
  // Keep navigation locked continuously from shell load through the initial
  // workspace and Timeline load. Otherwise an enabled button can become
  // disabled between pointer-down and click when Timeline initialization starts.
  const controlsDisabled = saving || uploading || workflowBusy || loadState.status === "loading" || !workflow;
  const saveLabel = saving
    ? `保存中… · revision ${project.project_revision}`
    : saveState.status === "conflict"
      ? `保存冲突 · revision ${project.project_revision}`
      : saveState.status === "error"
        ? `保存失败 · revision ${project.project_revision}`
        : `已保存 · revision ${project.project_revision}`;
  const showTimeline = requestedStage === "editing" && Boolean(workflow?.timeline) && !selectedAsset;
  const timelineNeedsRenderedPreview = Boolean(workflow?.timeline && (
    (workflow.timeline.transitions ?? []).some((transition) => transition.type !== "hard_cut")
    || workflow.timeline.audio_master?.normalization === "normalize"
    || workflow.timeline.tracks.filter((track) => track.kind === "video" && track.clips.length > 0).length > 1
    || workflow.timeline.tracks.some((track) => track.kind === "audio" && track.clips.some((clip) =>
      (clip.effects ?? []).some((effect) => ["fade_in", "fade_out", "ducking"].includes(effect.registry_id))))
    || workflow.timeline.tracks.some((track) => track.kind === "video" && track.clips.some((clip) =>
      (clip.effects ?? []).some((effect) => ["rotate", "color", "blur"].includes(effect.registry_id))))
  ));

  return (
    <div className="workspace-page">
      <a className="skip-link" href="#workspace-main">跳到工作区</a>
      <header className="workspace-topbar">
        <div className="workspace-identity">
          <Link className="brand brand-compact" to="/" aria-label="返回 AIclip 项目首页">
            <span className="brand-mark"><Clapperboard size={20} /></span><span>AIclip</span>
          </Link>
          <span className="header-divider" />
          <Link className="back-home" to="/" aria-label="返回项目首页"><ChevronLeft size={16} /></Link>
          <div className="project-name">
            <strong title={project.name}>{project.name}</strong>
            <span className={`save-state is-${saveState.status}`} role="status" aria-live="polite">{saveLabel}</span>
          </div>
        </div>
        <div className="workspace-actions">
          <ServiceBadge meta={meta} />
          <UserMenu compact />
          <button type="button" className="icon-button" onClick={() => setAssetsOpen((value) => !value)} aria-label={assetsOpen ? "收起素材栏" : "展开素材栏"} aria-expanded={assetsOpen} aria-controls="asset-panel" title={assetsOpen ? "收起素材栏" : "展开素材栏"}>
            {assetsOpen ? <PanelLeftClose size={19} /> : <PanelLeftOpen size={19} />}
          </button>
          <button type="button" className={`icon-button ${assistantOpen ? "is-active" : ""}`} onClick={() => setAssistantOpen((value) => !value)} aria-label={assistantOpen ? "收起 AI 助手" : "展开 AI 助手"} aria-expanded={assistantOpen} aria-controls="assistant-panel" title={assistantOpen ? "收起 AI 助手" : "展开 AI 助手"}>
            {assistantOpen ? <PanelRightClose size={19} /> : <PanelRightOpen size={19} />}
          </button>
        </div>
      </header>

      <nav className="stage-navigation" aria-label="创作阶段">
        {STAGES.map((item, index) => (
          <button
            key={item.id}
            type="button"
            className={item.id === requestedStage ? "stage-link is-active" : "stage-link"}
            aria-current={item.id === requestedStage ? "page" : undefined}
            onClick={() => void changeStage(item.id)}
            disabled={controlsDisabled}
          >
            <span className="stage-number">0{index + 1}</span><span>{item.label}</span>
          </button>
        ))}
      </nav>

      <ConnectionError meta={meta} />
      {workflowError && (
        <div className="workflow-load-error" role="alert">
          <AlertCircle size={18} /><span>{workflowError}</span>
          <button className="button button-secondary" type="button" onClick={() => void refreshWorkflow().catch(() => undefined)}><RefreshCw size={14} />重试工作流</button>
        </div>
      )}
      {(saveState.status === "error" || saveState.status === "conflict") && (
        <div className={`save-error ${saveState.status === "conflict" ? "is-conflict" : ""}`} role="alert">
          <AlertCircle size={20} />
          <div>
            <strong>{saveState.status === "conflict" ? "项目已在其他地方更新" : "阶段保存失败"}</strong>
            <p>{saveState.message}</p>
            {saveState.currentRevision !== null && <p>服务器当前 revision：{saveState.currentRevision}</p>}
          </div>
          {saveState.status === "conflict" ? (
            <button className="button button-secondary" type="button" onClick={() => setAttempt((value) => value + 1)}><RefreshCw size={16} />载入最新项目</button>
          ) : (
            <button className="button button-secondary" type="button" onClick={() => saveState.target && void changeStage(saveState.target, true)}><RefreshCw size={16} />重试保存</button>
          )}
        </div>
      )}

      <main id="workspace-main" className={`workspace-grid ${requestedStage === 'planning' ? 'is-planning' : ''} ${assetsOpen ? "" : "assets-collapsed"} ${assistantOpen && requestedStage !== 'planning' ? "" : "assistant-collapsed"}`} aria-busy={loadState.status === "loading"}>
        {assetsOpen && (
          <AssetPanel
            project={project}
            workspaceAssets={workflow?.assets}
            selected={selectedAsset}
            disabled={saving}
            onSelect={setSelectedAsset}
            onProjectChange={setProject}
            onUploadingChange={setUploading}
          />
        )}

        <section className="preview-column" aria-labelledby="stage-title">
          <div className="preview-heading">
            <div><span className="section-kicker">当前阶段</span><h1 id="stage-title">{stage.label}</h1></div>
            <div className="preview-heading-actions">
              {selectedAsset && workflow?.timeline && requestedStage === "editing" && <button className="button button-quiet" type="button" onClick={() => setSelectedAsset(null)}>时间轴即时预览</button>}
              <span className="preview-mode">{requestedStage === 'planning' ? '脚本、分镜与拍摄清单' : showTimeline ? `${timelineNeedsRenderedPreview ? "渲染预览" : workflow?.timeline?.tracks.some((t) => t.clips.some((c) => (c.effects ?? []).some((e) => ["transform", "volume", "fade_in", "fade_out"].includes(e.registry_id)))) ? "近似预览" : "即时预览"} · Timeline revision ${workflow?.timeline?.revision}` : selectedAsset ? `${proxyAssets.has(selectedAsset.asset_id) ? "代理" : "原片"}预览 · hash已校验` : "预览区域 · 暂无内容"}</span>
            </div>
          </div>
          {workflow?.timeline?.metadata?.legacy_subtitles_pending === true && (
            <p className="timeline-message" role="status">
              旧计划尚未保存可编辑字幕。请在“素材准备”确认开剪，后台会先恢复字幕再导出；原片和上次成片均保留。
            </p>
          )}
          {requestedStage === 'planning' && <PlanningPanel key={projectId} projectId={projectId}
            disabled={saving || uploading} onContinue={() => void changeStage('assets')}
            onBusyChange={setWorkflowBusy} />}
          {requestedStage !== 'planning' && <div className={`video-canvas ${selectedAsset || showTimeline ? "has-media" : ""}`}>
            {showTimeline && workflow?.timeline ? (
              <TimelinePreview timeline={workflow.timeline} assets={workflow.assets} onPlayheadChange={setPlayheadUs} />
            ) : selectedAsset ? (
              <>
                {selectedAsset.media_type === "audio" ? (
                  <audio
                    key={selectedAsset.asset_id}
                    className="asset-audio-preview"
                    controls
                    preload="metadata"
                    src={selectedAsset.media_url}
                    aria-label={`音频预览 ${selectedAsset.display_name}`}
                  />
                ) : (
                  <video
                    key={`${selectedAsset.asset_id}-${proxyAssets.has(selectedAsset.asset_id) ? "proxy" : "original"}`}
                    className="asset-preview"
                    controls
                    preload="metadata"
                    src={`${selectedAsset.media_url}${proxyAssets.has(selectedAsset.asset_id) ? "?proxy=1" : ""}`}
                    aria-label={`${selectedAsset.origin === "generated" ? "AI候选" : "原片"}预览 ${selectedAsset.display_name}`}
                    onError={() => setProxyAssets((current) => new Set(current).add(selectedAsset.asset_id))}
                  />
                )}
                <span className="canvas-time">{((selectedAsset.source_range.end_us - selectedAsset.source_range.start_us) / 1_000_000).toFixed(2)} 秒{selectedAsset.origin === "generated" ? "AI候选 · 非实拍" : "原片"}</span>
              </>
            ) : (
              <>
                <div className="canvas-grid" aria-hidden="true" />
                <div className="canvas-empty">
                  <span className="canvas-icon"><StageIcon size={30} /></span>
                  <h2>{stage.title}</h2>
                  <p>{stage.description}</p>
                </div>
                <span className="canvas-time">00:00 / 00:00</span>
              </>
            )}
          </div>}
          {requestedStage !== 'planning' && <div className="stage-guidance">
            <StageIcon size={19} />
            <div><strong>{stage.title}</strong><p>{stage.description}</p></div>
          </div>}
          {workflow && requestedStage === 'assets' && <MatchingPanel key={projectId} projectId={projectId} assets={workflow.assets} onRefresh={refreshWorkflow} onBusyChange={setWorkflowBusy} />}
          {workflow && requestedStage !== 'planning' && (
            <WorkflowPanel
              workspace={workflow}
              stage={requestedStage}
              disabled={controlsDisabled}
              onProjectChange={setProject}
              onRefresh={refreshWorkflow}
              onBusyChange={setWorkflowBusy}
            />
          )}
          {workflow && (requestedStage === "assets" || requestedStage === "editing") && (
            <GenerationPanel
              project={project}
              timeline={workflow.timeline ?? null}
              jobs={workflow.jobs}
              disabled={controlsDisabled}
              onRefresh={refreshWorkflow}
            />
          )}
        </section>

        {assistantOpen && requestedStage !== 'planning' && (
          <aside id="assistant-panel" className="assistant-panel" aria-label="AI 剪辑助手">
            {workflow ? (
              <AgentAssistant
                workspace={workflow}
                stageLabel={STAGES.find((item) => item.id === workflow.project.active_stage)?.label ?? workflow.project.active_stage}
                timeline={workflow.timeline ?? null}
                selection={selectedTimelineClip}
                playheadUs={playheadUs}
                disabled={controlsDisabled}
                projectRevision={project.project_revision}
                onRefresh={refreshWorkflow}
              />
            ) : (
              <>
                <div className="panel-heading"><div><Sparkles size={18} /><h2>AI 剪辑助手</h2></div><span className="assistant-status">等待工作流</span></div>
                <div className="assistant-notice"><AlertCircle size={16} /><span>正在读取真实项目与 Timeline 上下文；加载完成前不会发送内容或修改项目。</span></div>
              </>
            )}
          </aside>
        )}

        {requestedStage !== 'planning' && (loadState.status === "ready" && requestedStage === "editing" && project.active_stage === requestedStage && !saving && workflow ? (
          <TimelineEditor
            workspace={workflow}
            disabled={controlsDisabled}
            onRefresh={refreshWorkflow}
            onBusyChange={setWorkflowBusy}
            onPreview={() => setSelectedAsset(null)}
            onSelectionChange={setSelectedTimelineClip}
          />
        ) : (
          <section className="timeline-panel" aria-label="多轨时间轴只读状态">
            <div className="timeline-toolbar"><div><h2>时间轴</h2><span>{workflow?.timeline ? `Timeline revision ${workflow.timeline.revision}` : "进入智能剪辑后初始化"}</span></div><span className="timeline-duration">总时长 {workflow?.timeline ? (workflow.timeline.duration_us / 1_000_000).toFixed(3) : "0.000"} 秒</span></div>
            <div className="timeline-readonly"><Film size={16} />{workflow?.timeline ? "当前快照已保存；进入智能剪辑可继续手动编辑。" : "上传素材后，可在智能剪辑中直接加入时间轴，或确认AI选段后一次转换。"}</div>
          </section>
        ))}
      </main>
      <footer className="workspace-footer"><span>多轨编辑 · 预览与导出</span><span>{meta.status === "ready" ? `版本 ${meta.data.version} · 构建 ${meta.data.build_commit}` : "等待服务元信息"}</span></footer>
    </div>
  );
}

export function LegacyWorkspacePage() {
  return (
    <main className="not-found">
      <span className="brand-mark"><Clapperboard size={24} /></span>
      <p className="section-kicker">链接需要项目 ID</p>
      <h1>请先选择一个真实项目</h1>
      <p>旧工作区链接没有项目身份，系统不会替你随机选择或隐式创建项目。</p>
      <Link className="button button-primary" to="/">返回项目首页选择项目</Link>
    </main>
  );
}
