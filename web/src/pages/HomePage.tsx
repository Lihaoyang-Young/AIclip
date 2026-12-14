import {
  ArrowRight,
  Clapperboard,
  FolderOpen,
  Lightbulb,
  LoaderCircle,
  Pencil,
  RefreshCw,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  createProject,
  deleteProject,
  listProjects,
  updateProject,
  type Project,
  type StageId,
  type StartMode,
} from "../api/client";
import { ConnectionError, ServiceBadge } from "../components/ServiceStatus";
import { UserMenu } from "../components/UserMenu";
import type { MetaState } from "../useAppMeta";

type Props = { meta: MetaState & { retry: () => void } };
type LoadState = { status: "loading" | "ready"; error: null } | { status: "error"; error: string };
type ProjectError = { message: string; status: number | null; currentRevision: number | null };

const stageLabels: Record<StageId, string> = {
  planning: "拍摄规划",
  assets: "素材准备",
  editing: "智能剪辑",
  delivery: "成片交付",
};

function asProjectError(cause: unknown): ProjectError {
  if (cause instanceof ApiError) {
    return { message: cause.message, status: cause.status, currentRevision: cause.currentRevision };
  }
  return { message: cause instanceof Error ? cause.message : "操作失败，请重试。", status: null, currentRevision: null };
}

function formatUpdatedAt(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function newIdempotencyKey(): string {
  return globalThis.crypto.randomUUID();
}

type ProjectCardProps = {
  project: Project;
  disabled: boolean;
  onRename: (project: Project, name: string) => Promise<Project>;
  onDelete: (project: Project) => Promise<void>;
  onRefresh: () => void;
};

function ProjectCard({ project, disabled, onRename, onDelete, onRefresh }: ProjectCardProps) {
  const [renaming, setRenaming] = useState(false);
  const [draftName, setDraftName] = useState(project.name);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ProjectError | null>(null);
  const isDeleting = project.status === "deleting";
  const isDisabled = disabled || pending || isDeleting;

  async function submitRename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const name = draftName.trim();
    if (!name) {
      setError({ message: "请输入项目名称。", status: null, currentRevision: null });
      return;
    }
    if (name === project.name) {
      setRenaming(false);
      setError(null);
      return;
    }
    setPending(true);
    setError(null);
    try {
      const updated = await onRename(project, name);
      setDraftName(updated.name);
      setRenaming(false);
    } catch (cause) {
      setError(asProjectError(cause));
    } finally {
      setPending(false);
    }
  }

  async function confirmDelete() {
    setPending(true);
    setError(null);
    try {
      await onDelete(project);
      setConfirmingDelete(false);
    } catch (cause) {
      setError(asProjectError(cause));
    } finally {
      setPending(false);
    }
  }

  return (
    <article className="project-card" aria-labelledby={`project-title-${project.project_id}`} aria-busy={pending}>
      <div className="project-cover" aria-hidden="true"><FolderOpen size={25} /></div>
      <div className="project-card-body">
        <div className="project-card-heading">
          <div>
            <span className={`project-status ${isDeleting ? "is-deleting" : ""}`}>{isDeleting ? "正在删除" : "已保存"}</span>
            <h3 id={`project-title-${project.project_id}`}>{project.name}</h3>
          </div>
          <span className="project-revision">revision {project.project_revision}</span>
        </div>
        <p className="project-meta">
          {project.start_mode === "idea" ? "从创意开始" : "从素材开始"} · 当前{stageLabels[project.active_stage]}
        </p>
        <p className="project-updated">最近编辑：{formatUpdatedAt(project.updated_at)}</p>

        {error && (
          <div className="project-error" role="alert">
            <p>{error.message}</p>
            {error.currentRevision !== null && <span>服务器当前 revision：{error.currentRevision}</span>}
            {error.status === 409 && <button type="button" onClick={onRefresh}>载入最新项目</button>}
          </div>
        )}

        {renaming ? (
          <form className="rename-form" onSubmit={submitRename}>
            <label htmlFor={`rename-${project.project_id}`}>新项目名称</label>
            <div>
              <input
                id={`rename-${project.project_id}`}
                value={draftName}
                onChange={(event) => setDraftName(event.target.value)}
                maxLength={120}
                required
                autoFocus
                disabled={isDisabled}
              />
              <button className="button button-primary" type="submit" disabled={isDisabled}>{pending ? "保存中…" : "保存名称"}</button>
              <button className="button button-quiet" type="button" onClick={() => { setRenaming(false); setDraftName(project.name); setError(null); }} disabled={pending}>取消</button>
            </div>
          </form>
        ) : confirmingDelete ? (
          <div className="delete-confirmation" role="group" aria-label={`确认删除 ${project.name}`}>
            <strong>确定删除「{project.name}」吗？</strong>
            <p>这会删除该项目及关联素材，其他项目不受影响。此操作不能撤销。</p>
            <div>
              <button className="button button-danger" type="button" onClick={confirmDelete} disabled={isDisabled} autoFocus>
                {pending ? "正在删除…" : "确认删除"}
              </button>
              <button className="button button-secondary" type="button" onClick={() => setConfirmingDelete(false)} disabled={pending}>取消</button>
            </div>
          </div>
        ) : (
          <div className="project-card-actions">
            {isDeleting ? (
              <button className="button button-secondary" type="button" onClick={onRefresh}><RefreshCw size={15} />刷新状态</button>
            ) : (
              <Link className="button button-primary" to={`/projects/${encodeURIComponent(project.project_id)}/workspace/${project.active_stage}`}>
                继续创作<ArrowRight size={16} />
              </Link>
            )}
            <button className="button button-secondary" type="button" onClick={() => { setRenaming(true); setError(null); }} disabled={isDisabled}>
              <Pencil size={15} />重命名
            </button>
            <button className="button button-danger-quiet" type="button" onClick={() => { setConfirmingDelete(true); setError(null); }} disabled={isDisabled}>
              <Trash2 size={15} />删除
            </button>
          </div>
        )}
      </div>
    </article>
  );
}

export function HomePage({ meta }: Props) {
  const auth = useAuth();
  const navigate = useNavigate();
  const [projects, setProjects] = useState<Project[]>([]);
  const [loadState, setLoadState] = useState<LoadState>({ status: "loading", error: null });
  const [attempt, setAttempt] = useState(0);
  const [names, setNames] = useState<Record<StartMode, string>>({ idea: "", assets: "" });
  const [creating, setCreating] = useState<StartMode | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const idempotencyKeys = useRef<Record<StartMode, string | null>>({ idea: null, assets: null });

  useEffect(() => {
    const controller = new AbortController();
    setLoadState({ status: "loading", error: null });
    listProjects(controller.signal)
      .then((items) => {
        setProjects(items);
        setLoadState({ status: "ready", error: null });
      })
      .catch((cause: unknown) => {
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setLoadState({ status: "error", error: cause instanceof Error ? cause.message : "无法读取项目，请重试。" });
      });
    return () => controller.abort();
  }, [attempt, auth.user?.user_id]);

  async function submitCreate(event: FormEvent<HTMLFormElement>, startMode: StartMode) {
    event.preventDefault();
    if (creating) return;
    const name = names[startMode].trim();
    if (!name) {
      setActionError("请先给项目起一个名字。");
      return;
    }
    setCreating(startMode);
    setActionError(null);
    setNotice(null);
    const key = idempotencyKeys.current[startMode] ?? newIdempotencyKey();
    idempotencyKeys.current[startMode] = key;
    try {
      const project = await createProject({
        name,
        start_mode: startMode,
        idempotency_key: key,
      });
      idempotencyKeys.current[startMode] = null;
      const stage: StageId = startMode === "idea" ? "planning" : "assets";
      navigate(`/projects/${encodeURIComponent(project.project_id)}/workspace/${stage}`);
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "创建项目失败，请重试。");
      setCreating(null);
    }
  }

  async function renameProject(project: Project, name: string): Promise<Project> {
    const updated = await updateProject(project.project_id, { name }, project.project_revision);
    setProjects((items) => items.map((item) => item.project_id === project.project_id ? updated : item));
    setNotice(`已将项目重命名为「${updated.name}」。`);
    return updated;
  }

  async function removeProject(project: Project): Promise<void> {
    const result = await deleteProject(project.project_id, project.project_revision);
    if (result.status === "deleted") {
      setProjects((items) => items.filter((item) => item.project_id !== project.project_id));
      setNotice(`项目「${project.name}」已删除，其他项目未受影响。`);
      return;
    }
    setProjects((items) => items.map((item) => item.project_id === project.project_id
      ? result.project ?? { ...item, status: "deleting" }
      : item));
    setNotice(`项目「${project.name}」正在安全停止任务并删除，可稍后刷新状态。`);
  }

  const refreshProjects = () => setAttempt((value) => value + 1);

  return (
    <div className="home-page">
      <a className="skip-link" href="#main-content">跳到主要内容</a>
      <header className="home-header">
        <Link className="brand" to="/" aria-label="AIclip 首页">
          <span className="brand-mark"><Clapperboard size={22} /></span>
          <span>AIclip</span>
        </Link>
        <div className="home-account"><ServiceBadge meta={meta} /><UserMenu /></div>
      </header>

      <main id="main-content" className="home-main">
        <ConnectionError meta={meta} />
        <section className="hero hero-projects" aria-labelledby="hero-title">
          <div className="eyebrow"><Sparkles size={15} />欢迎回来，{auth.status === "authenticated" ? auth.user.username : "创作者"}</div>
          <h1 id="hero-title">把零散的素材，<br /><span>变成值得分享的故事。</span></h1>
          <p>不需要先学会剪辑。选择一个真实起点，AIclip 会保存你的项目与创作进度。</p>
        </section>

        <section className="start-section" aria-labelledby="start-title">
          <div className="section-heading">
            <div><span className="section-kicker">新建项目</span><h2 id="start-title">今天想做什么？</h2></div>
          </div>
          {actionError && <div className="form-error create-error" role="alert">{actionError}</div>}
          <div className="start-grid">
            <form className="start-card start-card-idea" onSubmit={(event) => void submitCreate(event, "idea")} aria-busy={creating === "idea"}>
              <span className="card-icon"><Lightbulb size={25} /></span>
              <span className="card-content"><strong>从一个创意开始</strong><span>先聊聊想法，再规划脚本、分镜和拍摄清单</span></span>
              <label className="start-name">创意项目名称
                <input value={names.idea} onChange={(event) => setNames((value) => ({ ...value, idea: event.target.value }))} placeholder="例如：校园的一天" maxLength={120} required disabled={creating !== null} />
              </label>
              <button className="card-action" type="submit" disabled={creating !== null}>
                {creating === "idea" ? <LoaderCircle className="spin" size={17} /> : null}{creating === "idea" ? "正在创建…" : "开始规划"}<ArrowRight size={18} />
              </button>
            </form>
            <form className="start-card start-card-media" onSubmit={(event) => void submitCreate(event, "assets")} aria-busy={creating === "assets"}>
              <span className="card-icon"><Upload size={25} /></span>
              <span className="card-content"><strong>已有素材，直接剪辑</strong><span>建立素材项目，随后上传视频并整理值得保留的片段</span></span>
              <label className="start-name">素材项目名称
                <input value={names.assets} onChange={(event) => setNames((value) => ({ ...value, assets: event.target.value }))} placeholder="例如：新品上手视频" maxLength={120} required disabled={creating !== null} />
              </label>
              <button className="card-action" type="submit" disabled={creating !== null}>
                {creating === "assets" ? <LoaderCircle className="spin" size={17} /> : null}{creating === "assets" ? "正在创建…" : "整理素材"}<ArrowRight size={18} />
              </button>
            </form>
          </div>
        </section>

        <section className="recent-section" aria-labelledby="recent-title">
          <div className="section-heading">
            <div><span className="section-kicker">你的真实项目</span><h2 id="recent-title">最近项目</h2></div>
            <button className="button button-quiet" type="button" onClick={refreshProjects} disabled={loadState.status === "loading"}><RefreshCw size={15} />刷新</button>
          </div>
          {notice && <div className="project-notice" role="status">{notice}</div>}
          {loadState.status === "loading" ? (
            <div className="empty-projects" role="status"><LoaderCircle className="spin" size={23} /><strong>正在读取你的项目…</strong></div>
          ) : loadState.status === "error" ? (
            <div className="empty-projects project-load-error" role="alert">
              <FolderOpen size={24} /><div><strong>项目列表读取失败</strong><p>{loadState.error}</p></div>
              <button className="button button-secondary" type="button" onClick={refreshProjects}><RefreshCw size={15} />重试</button>
            </div>
          ) : projects.length === 0 ? (
            <div className="empty-projects">
              <FolderOpen size={24} /><div><strong>还没有项目</strong><p>在上方输入名字，从创意或已有素材创建你的第一个项目。</p></div>
            </div>
          ) : (
            <div className="project-list">
              {projects.map((project) => (
                <ProjectCard
                  key={project.project_id}
                  project={project}
                  disabled={creating !== null}
                  onRename={renameProject}
                  onDelete={removeProject}
                  onRefresh={refreshProjects}
                />
              ))}
            </div>
          )}
        </section>
      </main>
      <footer className="home-footer"><span>让创作更专注，让工具更简单。</span><span>{meta.status === "ready" ? `基线 ${meta.data.baseline_commit.slice(0, 7)}` : "第三阶段"}</span></footer>
    </div>
  );
}
