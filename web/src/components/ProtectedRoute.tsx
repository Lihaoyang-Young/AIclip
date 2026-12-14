import { Clapperboard, LoaderCircle, RefreshCw } from "lucide-react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";

export function ProtectedRoute() {
  const auth = useAuth();
  const location = useLocation();

  if (auth.status === "loading") return <SessionLoading />;
  if (auth.status === "error") return <SessionError message={auth.error} retry={auth.retry} />;
  if (auth.status === "unauthenticated") {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: `${location.pathname}${location.search}`, notice: auth.notice }}
      />
    );
  }
  return <Outlet />;
}

export function SessionLoading() {
  return (
    <main className="session-page" aria-busy="true">
      <span className="brand-mark"><Clapperboard size={24} /></span>
      <LoaderCircle className="spin" size={22} />
      <h1>正在恢复你的创作会话</h1>
      <p role="status">正在安全地确认登录状态，请稍候。</p>
    </main>
  );
}

export function SessionError({ message, retry }: { message: string; retry: () => void }) {
  return (
    <main className="session-page">
      <span className="brand-mark"><Clapperboard size={24} /></span>
      <h1>暂时无法确认登录状态</h1>
      <p role="alert">{message}</p>
      <button className="button button-primary" type="button" onClick={retry}>
        <RefreshCw size={16} />重新连接
      </button>
    </main>
  );
}
