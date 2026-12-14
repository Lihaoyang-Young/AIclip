import { LogOut } from "lucide-react";
import { useState } from "react";
import { useAuth } from "../auth/AuthContext";

export function UserMenu({ compact = false }: { compact?: boolean }) {
  const auth = useAuth();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (auth.status !== "authenticated") return null;

  async function onLogout() {
    if (pending) return;
    setPending(true);
    setError(null);
    try {
      await auth.logout();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "退出失败，请重试。");
      setPending(false);
    }
  }

  return (
    <div className={`user-menu ${compact ? "is-compact" : ""}`}>
      {!compact && <span className="user-name" title={auth.user.username}>{auth.user.username}</span>}
      <button className="button button-quiet" type="button" onClick={onLogout} disabled={pending} aria-label="退出登录">
        <LogOut size={16} />{pending ? "正在退出…" : "退出"}
      </button>
      {error && <span className="logout-error" role="alert">{error}</span>}
    </div>
  );
}
