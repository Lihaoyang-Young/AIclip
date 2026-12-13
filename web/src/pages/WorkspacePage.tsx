import { useState, type ComponentType } from "react";
import {
  AlertCircle,
  Captions,
  CheckCircle2,
  ChevronLeft,
  Clapperboard,
  Download,
  Film,
  FolderOpen,
  Lightbulb,
  Music2,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
  Scissors,
  Sparkles,
  Upload,
  Video,
} from "lucide-react";
import { Link, NavLink, Navigate, useParams } from "react-router-dom";
import { ConnectionError, ServiceBadge } from "../components/ServiceStatus";
import type { MetaState } from "../useAppMeta";

type StageId = "planning" | "assets" | "editing" | "delivery";
type Icon = ComponentType<{ size?: number; strokeWidth?: number; "aria-hidden"?: boolean }>;
type Stage = { id: StageId; label: string; shortLabel: string; title: string; description: string; icon: Icon };

const STAGES: Stage[] = [
  { id: "planning", label: "拍摄规划", shortLabel: "规划", title: "先把想法说清楚", description: "从一句创意出发，逐步整理脚本、分镜和必拍清单。也可以随时跳过规划，直接剪辑已有素材。", icon: Lightbulb },
  { id: "assets", label: "素材准备", shortLabel: "素材", title: "把需要的画面放在一起", description: "在这里查看素材、了解内容覆盖和缺口。上传与分析功能将在后续开发单元接入。", icon: FolderOpen },
  { id: "editing", label: "智能剪辑", shortLabel: "剪辑", title: "把片段组织成完整故事", description: "确认 AI 的选段方案，再在中央预览和底部时间轴中调整画面、声音与字幕。", icon: Scissors },
  { id: "delivery", label: "成片交付", shortLabel: "交付", title: "检查、导出、分享", description: "最终成片会与预览版本清楚区分。下载和失败恢复将在真实剪辑链路接入后开放。", icon: Download },
];

type Props = { meta: MetaState & { retry: () => void } };

export function WorkspacePage({ meta }: Props) {
  const { stageId } = useParams();
  const [assetsOpen, setAssetsOpen] = useState(true);
  const [assistantOpen, setAssistantOpen] = useState(true);
  const stage = STAGES.find((item) => item.id === stageId);
  if (!stage) return <Navigate to="/workspace/planning" replace />;
  const StageIcon = stage.icon;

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
          <div className="project-name"><strong>未命名项目</strong><span>布局原型 · 不会保存更改</span></div>
        </div>
        <div className="workspace-actions">
          <ServiceBadge meta={meta} />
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
          <NavLink key={item.id} to={`/workspace/${item.id}`} className={({ isActive }) => isActive ? "stage-link is-active" : "stage-link"}>
            <span className="stage-number">0{index + 1}</span><span>{item.label}</span>
          </NavLink>
        ))}
      </nav>

      <ConnectionError meta={meta} />

      <main id="workspace-main" className={`workspace-grid ${assetsOpen ? "" : "assets-collapsed"} ${assistantOpen ? "" : "assistant-collapsed"}`}>
        {assetsOpen && (
          <aside id="asset-panel" className="asset-panel" aria-label="素材库">
            <div className="panel-heading"><div><Film size={18} /><h2>素材库</h2></div><span className="count-badge">0</span></div>
            <div className="asset-empty">
              <div className="empty-illustration"><Video size={29} /></div>
              <h3>还没有素材</h3>
              <p>上传 MP4 后，原片会显示在这里，并保留清楚的来源标记。</p>
              <span className="availability"><Upload size={14} />上传功能将在后续开放</span>
            </div>
            <div className="panel-note"><CheckCircle2 size={16} /><span>真实素材始终是作品的主体，AI 补充素材会单独标记。</span></div>
          </aside>
        )}

        <section className="preview-column" aria-labelledby="stage-title">
          <div className="preview-heading">
            <div><span className="section-kicker">当前阶段</span><h1 id="stage-title">{stage.label}</h1></div>
            <span className="preview-mode">预览区域</span>
          </div>
          <div className="video-canvas">
            <div className="canvas-grid" aria-hidden="true" />
            <div className="canvas-empty">
              <span className="canvas-icon"><StageIcon size={30} /></span>
              <h2>{stage.title}</h2>
              <p>{stage.description}</p>
            </div>
            <span className="canvas-time">00:00 / 00:00</span>
          </div>
          <div className="stage-guidance">
            <StageIcon size={19} />
            <div><strong>{stage.title}</strong><p>{stage.description}</p></div>
          </div>
        </section>

        {assistantOpen && (
          <aside id="assistant-panel" className="assistant-panel" aria-label="AI 剪辑助手">
            <div className="panel-heading"><div><Sparkles size={18} /><h2>AI 剪辑助手</h2></div><span className="assistant-status">待开始</span></div>
            <div className="assistant-context"><span>当前上下文</span><span className="context-chip">{stage.label}</span></div>
            <div className="assistant-empty">
              <div className="assistant-orb"><Sparkles size={25} /></div>
              <h3>一起把故事剪清楚</h3>
              <p>素材或片段准备好后，可以用自然语言告诉 AI 你想怎么改。</p>
              <ul><li>“开场缩短到 3 秒”</li><li>“让这句话说完再切换”</li><li>“只调整选中的片段”</li></ul>
            </div>
            <div className="assistant-notice"><AlertCircle size={16} /><span>当前为布局预览，尚未接入 AI 对话。</span></div>
          </aside>
        )}

        <section className="timeline-panel" aria-label="多轨时间轴">
          <div className="timeline-toolbar"><div><h2>时间轴</h2><span>0 个片段</span></div><span className="timeline-duration">总时长 00:00</span></div>
          <div className="timeline-content">
            <div className="track-labels">
              <div className="ruler-label" />
              <div><Video size={15} /><span>视频 V1</span></div>
              <div><Music2 size={15} /><span>原声 A1</span></div>
              <div><Captions size={15} /><span>字幕 S1</span></div>
            </div>
            <div className="tracks-area">
              <div className="time-ruler">{["00:00", "00:05", "00:10", "00:15", "00:20"].map((time) => <span key={time}>{time}</span>)}</div>
              <div className="track track-video" />
              <div className="track" />
              <div className="track" />
              <div className="timeline-empty"><Film size={16} />加入素材后，在这里裁切、排序和调整</div>
            </div>
          </div>
        </section>
      </main>
      <footer className="workspace-footer"><span>DU-01 · 真实应用骨架</span><span>{meta.status === "ready" ? `版本 ${meta.data.version} · 构建 ${meta.data.build_commit}` : "等待服务元信息"}</span></footer>
    </div>
  );
}
