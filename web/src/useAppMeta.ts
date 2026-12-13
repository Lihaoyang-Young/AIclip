import { useCallback, useEffect, useState } from "react";
import { getAppMeta, type AppMeta } from "./api/client";

export type MetaState =
  | { status: "loading"; data: null; error: null }
  | { status: "ready"; data: AppMeta; error: null }
  | { status: "error"; data: null; error: string };

export function useAppMeta(): MetaState & { retry: () => void } {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<MetaState>({ status: "loading", data: null, error: null });

  useEffect(() => {
    const controller = new AbortController();
    setState({ status: "loading", data: null, error: null });
    getAppMeta(controller.signal)
      .then((data) => setState({ status: "ready", data, error: null }))
      .catch((error: unknown) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        const message = error instanceof Error ? error.message : "创作服务暂时不可用，请重试。";
        setState({ status: "error", data: null, error: message });
      });
    return () => controller.abort();
  }, [attempt]);

  const retry = useCallback(() => setAttempt((value) => value + 1), []);
  return { ...state, retry };
}
