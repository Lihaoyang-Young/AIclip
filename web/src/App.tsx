import { Clapperboard } from "lucide-react";
import { Link, Route, Routes } from "react-router-dom";
import { HomePage } from "./pages/HomePage";
import { WorkspacePage } from "./pages/WorkspacePage";
import { useAppMeta } from "./useAppMeta";

function NotFoundPage() {
  return (
    <main className="not-found">
      <span className="brand-mark"><Clapperboard size={24} /></span>
      <p className="section-kicker">404</p>
      <h1>没有找到这个页面</h1>
      <p>链接可能已经失效，回到项目首页继续创作。</p>
      <Link className="button button-primary" to="/">返回项目首页</Link>
    </main>
  );
}

export default function App() {
  const meta = useAppMeta();
  return (
    <Routes>
      <Route path="/" element={<HomePage meta={meta} />} />
      <Route path="/workspace/:stageId" element={<WorkspacePage meta={meta} />} />
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
