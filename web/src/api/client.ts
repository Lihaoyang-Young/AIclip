import type { paths } from "./generated";

export type AppMeta = paths["/api/meta"]["get"]["responses"][200]["content"]["application/json"];
export type Health = paths["/api/health"]["get"]["responses"][200]["content"]["application/json"];

async function readJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { signal, headers: { Accept: "application/json" } });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new Error("无法连接创作服务，请确认服务已启动后重试。", { cause: error });
  }
  if (!response.ok) {
    throw new Error(`创作服务暂时不可用（HTTP ${response.status}），请稍后重试。`);
  }
  try {
    return await response.json() as T;
  } catch (error) {
    throw new Error("创作服务返回了无法读取的数据，请重试。", { cause: error });
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isAppMeta(value: unknown): value is AppMeta {
  if (!isRecord(value)) return false;
  const strings = ["app_name", "version", "phase", "du", "release_stage", "baseline_commit", "build_commit"];
  if (!strings.every((key) => typeof value[key] === "string")) return false;
  return Array.isArray(value.stages) && value.stages.length === 4 && value.stages.every(
    (stage) => isRecord(stage) && typeof stage.key === "string" && typeof stage.label === "string" && stage.status === "planned",
  );
}

export async function getAppMeta(signal?: AbortSignal): Promise<AppMeta> {
  const data: unknown = await readJson<unknown>("/api/meta", signal);
  if (!isAppMeta(data)) throw new Error("创作服务返回的版本信息不完整，请重试。");
  return data;
}

export async function getHealth(signal?: AbortSignal): Promise<Health> {
  const data: unknown = await readJson<unknown>("/api/health", signal);
  if (!isRecord(data) || typeof data.status !== "string") {
    throw new Error("创作服务返回的健康信息不完整，请重试。");
  }
  return data as Health;
}
