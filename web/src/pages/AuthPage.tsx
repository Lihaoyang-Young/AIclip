import { Clapperboard, LoaderCircle, LogIn, UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import { ConnectionError, ServiceBadge } from "../components/ServiceStatus";
import { SessionError, SessionLoading } from "../components/ProtectedRoute";
import type { MetaState } from "../useAppMeta";

type Props = { mode: "login" | "register"; meta: MetaState & { retry: () => void } };
type LocationState = { from?: unknown; notice?: unknown } | null;

function validate(username: string, password: string, isRegister: boolean): string | null {
  const usernameLength = Array.from(username.trim()).length;
  if (usernameLength < 3 || usernameLength > 32) return "用户名需要 3～32 个字符。";
  if (password.length < 12 || password.length > 128) return "密码需要 12～128 个字符。";
  if (isRegister && (!/[A-Za-z]/.test(password) || !/[0-9]/.test(password))) {
    return "密码需要同时包含字母和数字。";
  }
  return null;
}

export function AuthPage({ mode, meta }: Props) {
  const auth = useAuth();
  const location = useLocation();
  const routeState = location.state as LocationState;
  const from = typeof routeState?.from === "string" && routeState.from.startsWith("/") && !routeState.from.startsWith("//")
    ? routeState.from
    : "/";
  const notice = typeof routeState?.notice === "string" ? routeState.notice : auth.notice;
  const isRegister = mode === "register";
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (auth.status === "loading") return <SessionLoading />;
  if (auth.status === "error") return <SessionError message={auth.error} retry={auth.retry} />;
  if (auth.status === "authenticated") return <Navigate to={from} replace />;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const cleanUsername = username.trim();
    const validation = validate(cleanUsername, password, isRegister);
    if (validation) {
      setError(validation);
      return;
    }
    setPending(true);
    setError(null);
    try {
      const input = { username: cleanUsername, password };
      if (isRegister) await auth.register(input);
      else await auth.login(input);
      setPassword("");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "操作失败，请重试。");
      setPending(false);
    }
  }

  return (
    <div className="auth-page">
      <a className="skip-link" href="#auth-main">跳到登录表单</a>
      <header className="auth-header">
        <Link className="brand" to="/" aria-label="AIclip 首页">
          <span className="brand-mark"><Clapperboard size={22} /></span><span>AIclip</span>
        </Link>
        <ServiceBadge meta={meta} />
      </header>
      <main id="auth-main" className="auth-main">
        <ConnectionError meta={meta} />
        <section className="auth-intro" aria-labelledby="auth-welcome">
          <span className="eyebrow">你的项目和素材，只属于你</span>
          <h1 id="auth-welcome">把每一个故事，<br />安全地保存下来。</h1>
          <p>登录后可以新建项目、继续上次创作，并在任意阶段回到自己的工作区。</p>
        </section>
        <section className="auth-card" aria-labelledby="auth-title">
          <div className="auth-card-icon">{isRegister ? <UserPlus size={23} /> : <LogIn size={23} />}</div>
          <span className="section-kicker">{isRegister ? "创建账号" : "欢迎回来"}</span>
          <h2 id="auth-title">{isRegister ? "注册 AIclip" : "登录 AIclip"}</h2>
          <p className="auth-subtitle">{isRegister ? "注册成功后会自动登录。" : "继续打开属于你的真实项目。"}</p>
          {notice && <div className="form-notice" role="status">{notice}</div>}
          {error && <div id="auth-error" className="form-error" role="alert">{error}</div>}
          <form className="auth-form" onSubmit={onSubmit} noValidate>
            <div className="field">
              <label htmlFor="username">用户名</label>
              <input
                id="username"
                name="username"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
                autoComplete="username"
                minLength={3}
                maxLength={32}
                required
                autoFocus
                aria-invalid={Boolean(error)}
                aria-describedby="username-help auth-error"
              />
              <span id="username-help" className="field-help">3～32 个字符</span>
            </div>
            <div className="field">
              <label htmlFor="password">密码</label>
              <input
                id="password"
                name="password"
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete={isRegister ? "new-password" : "current-password"}
                minLength={12}
                maxLength={128}
                required
                aria-invalid={Boolean(error)}
                aria-describedby="password-help auth-error"
              />
              <span id="password-help" className="field-help">{isRegister ? "12～128 个字符，需同时包含字母和数字" : "输入你注册时使用的密码"}</span>
            </div>
            <button className="button button-primary auth-submit" type="submit" disabled={pending}>
              {pending && <LoaderCircle className="spin" size={17} />}
              {pending ? "请稍候…" : isRegister ? "注册并登录" : "登录"}
            </button>
          </form>
          <p className="auth-switch">
            {isRegister ? "已有账号？" : "还没有账号？"}
            <Link to={isRegister ? "/login" : "/register"} state={{ from }}>{isRegister ? "直接登录" : "创建账号"}</Link>
          </p>
        </section>
      </main>
      <footer className="auth-footer">使用同源安全会话 · 密码不会保存在浏览器存储中</footer>
    </div>
  );
}
