import { ArrowRight, Clapperboard, FolderOpen, Lightbulb, Sparkles, Upload } from "lucide-react";
import { Link } from "react-router-dom";
import { ConnectionError, ServiceBadge } from "../components/ServiceStatus";
import type { MetaState } from "../useAppMeta";

type Props = { meta: MetaState & { retry: () => void } };

export function HomePage({ meta }: Props) {
  return (
    <div className="home-page">
      <a className="skip-link" href="#main-content">跳到主要内容</a>
      <header className="home-header">
        <Link className="brand" to="/" aria-label="AIclip 首页">
          <span className="brand-mark"><Clapperboard size={22} /></span>
          <span>AIclip</span>
        </Link>
        <ServiceBadge meta={meta} />
      </header>

      <main id="main-content" className="home-main">
        <ConnectionError meta={meta} />
        <section className="hero" aria-labelledby="hero-title">
          <div className="eyebrow"><Sparkles size={15} />你的创作，从一句想法开始</div>
          <h1 id="hero-title">把零散的素材，<br /><span>变成值得分享的故事。</span></h1>
          <p>不需要先学会剪辑。AIclip 帮你整理素材、理解内容，<br className="desktop-break" />把复杂的剪辑过程变成清楚、可确认的每一步。</p>
        </section>

        <section className="start-section" aria-labelledby="start-title">
          <div className="section-heading">
            <div><span className="section-kicker">新建项目</span><h2 id="start-title">今天想做什么？</h2></div>
            <span className="prototype-tag">DU-01 布局预览</span>
          </div>
          <div className="start-grid">
            <Link className="start-card start-card-idea" to="/workspace/planning">
              <span className="card-icon"><Lightbulb size={25} /></span>
              <span className="card-content"><strong>从一个创意开始</strong><span>先聊聊想法，再规划脚本、分镜和拍摄清单</span></span>
              <span className="card-action">开始规划<ArrowRight size={18} /></span>
            </Link>
            <Link className="start-card start-card-media" to="/workspace/assets">
              <span className="card-icon"><Upload size={25} /></span>
              <span className="card-content"><strong>已有素材，直接剪辑</strong><span>上传手头视频，让 AI 帮你找出值得保留的片段</span></span>
              <span className="card-action">整理素材<ArrowRight size={18} /></span>
            </Link>
          </div>
        </section>

        <section className="recent-section" aria-labelledby="recent-title">
          <div className="section-heading"><h2 id="recent-title">最近项目</h2></div>
          <div className="empty-projects">
            <FolderOpen size={24} />
            <div><strong>还没有已保存的项目</strong><p>当前可体验页面与导航；项目保存将在后续开发单元接入。</p></div>
          </div>
        </section>
      </main>
      <footer className="home-footer"><span>让创作更专注，让工具更简单。</span><span>{meta.status === "ready" ? `基线 ${meta.data.baseline_commit.slice(0, 7)}` : "第三阶段"}</span></footer>
    </div>
  );
}
