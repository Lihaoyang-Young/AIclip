import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  ApiError,
  SESSION_EXPIRED_EVENT,
  getMe,
  login as loginRequest,
  logout as logoutRequest,
  register as registerRequest,
  type AuthResponse,
} from "../api/client";
import type { LoginRequest, RegisterRequest } from "../api/contracts";

type User = AuthResponse["user"];
type AuthState =
  | { status: "loading"; user: null; notice: string | null; error: null }
  | { status: "authenticated"; user: User; notice: string | null; error: null }
  | { status: "unauthenticated"; user: null; notice: string | null; error: null }
  | { status: "error"; user: null; notice: null; error: string };

type AuthContextValue = AuthState & {
  login: (input: LoginRequest) => Promise<void>;
  register: (input: RegisterRequest) => Promise<void>;
  logout: () => Promise<void>;
  retry: () => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);
const initialState: AuthState = { status: "loading", user: null, notice: null, error: null };

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>(initialState);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const onExpired = (event: Event) => {
      const detail = event instanceof CustomEvent && typeof event.detail === "object" && event.detail !== null
        ? event.detail as { message?: unknown }
        : null;
      setState({
        status: "unauthenticated",
        user: null,
        notice: typeof detail?.message === "string"
          ? `${detail.message} 请重新登录后继续。`
          : "登录会话已过期，请重新登录后继续。",
        error: null,
      });
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setState(initialState);
    getMe(controller.signal)
      .then((auth) => setState({ status: "authenticated", user: auth.user, notice: null, error: null }))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        if (error instanceof ApiError && error.status === 401) {
          setState({ status: "unauthenticated", user: null, notice: null, error: null });
          return;
        }
        setState({
          status: "error",
          user: null,
          notice: null,
          error: error instanceof Error ? error.message : "无法确认登录状态，请重试。",
        });
      });
    return () => controller.abort();
  }, [attempt]);

  const login = useCallback(async (input: LoginRequest) => {
    const auth = await loginRequest(input);
    setState({ status: "authenticated", user: auth.user, notice: null, error: null });
  }, []);

  const register = useCallback(async (input: RegisterRequest) => {
    const auth = await registerRequest(input);
    setState({ status: "authenticated", user: auth.user, notice: null, error: null });
  }, []);

  const logout = useCallback(async () => {
    try {
      await logoutRequest();
    } catch (error) {
      if (!(error instanceof ApiError && error.status === 401)) throw error;
    }
    setState({ status: "unauthenticated", user: null, notice: "已安全退出登录。", error: null });
  }, []);

  const retry = useCallback(() => setAttempt((value) => value + 1), []);
  const value = useMemo<AuthContextValue>(() => ({ ...state, login, register, logout, retry }), [state, login, register, logout, retry]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
