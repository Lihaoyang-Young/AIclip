import { appendFileSync, mkdirSync, writeFileSync } from "node:fs";
import { spawn, execFileSync, type ChildProcess } from "node:child_process";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { API_ORIGIN, E2E_DATA_DIR, PROVIDER_ORIGIN, WEB_ORIGIN } from "./server";

// Own direct children; Windows shell/taskkill cleanup may wait indefinitely.
export default async function globalSetup() {
  // Test workers must seed the same isolated data directory as this real Worker.
  process.env.AICLIP_F02_E2E_DATA_DIR = E2E_DATA_DIR;
  const repository = fileURLToPath(new URL("../..", import.meta.url));
  const web = join(repository, "web");
  mkdirSync(E2E_DATA_DIR, { recursive: true });
  const stopPath = join(E2E_DATA_DIR, "services.stop");
  const children: { name: string; child: ChildProcess; exited: Promise<void> }[] = [];
  const env = {
    ...process.env,
    AICLIP_DATA_DIR: E2E_DATA_DIR,
    AICLIP_SECURE_COOKIES: "0",
    AICLIP_BUILD_COMMIT: "du11-e2e",
    DASHSCOPE_API_KEY: "playwright-offline-key",
    AICLIP_API_URL: `${PROVIDER_ORIGIN}/analysis`,
    AICLIP_ASR_API_URL: `${PROVIDER_ORIGIN}/asr`,
    AICLIP_GENERATION_API_URL: `${PROVIDER_ORIGIN}/generate-video`,
    AICLIP_GENERATION_QUERY_BASE_URL: `${PROVIDER_ORIGIN}/tasks`,
    AICLIP_GENERATION_POLL_SECONDS: "0.05",
    AICLIP_GENERATION_TIMEOUT_S: "10",
    AICLIP_PROVIDER_ALLOW_LOOPBACK: "1",
    AICLIP_JOB_HEARTBEAT_SECONDS: "0.1",
    AICLIP_JOB_LEASE_SECONDS: "10",
    AICLIP_WORKER_POLL_SECONDS: "0.05",
    AICLIP_API_PROXY_TARGET: API_ORIGIN,
    AICLIP_E2E_STOP_FILE: stopPath,
    PYTHONIOENCODING: "utf-8",
  };
  function launch(name: string, command: string, args: string[]) {
    const child = spawn(command, args, { cwd: repository, env, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
    child.stdout!.on("data", chunk => appendFileSync(join(E2E_DATA_DIR, `${name}.log`), chunk));
    child.stderr!.on("data", chunk => appendFileSync(join(E2E_DATA_DIR, `${name}.log`), chunk));
    const exited = new Promise<void>(resolve => {
      child.once("exit", () => resolve());
      child.once("error", error => { appendFileSync(join(E2E_DATA_DIR, `${name}.log`), String(error)); resolve(); });
    });
    children.push({ name, child, exited });
    return child;
  }
  async function waitReady(url: string) {
    const deadline = Date.now() + 30_000;
    while (Date.now() < deadline) {
      const stopped = children.find(({ child }) => child.exitCode !== null || !child.pid);
      if (stopped) throw new Error(`E2E ${stopped.name} exited early; see ${E2E_DATA_DIR}`);
      try { if ((await fetch(url, { signal: AbortSignal.timeout(1000) })).ok) return; }
      catch { /* Starting; bounded by deadline. */ }
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw new Error(`Timed out starting E2E services; see ${E2E_DATA_DIR}`);
  }
  async function stop() {
    writeFileSync(stopPath, "stop");
    try {
      await Promise.all(children.map(async ({ name, child, exited }) => {
        if (child.exitCode !== null || !child.pid) return;
        let timer: ReturnType<typeof setTimeout> | undefined;
        try {
          await Promise.race([exited, new Promise<never>((_, reject) => {
            timer = setTimeout(() => { child.kill(); reject(new Error(`E2E ${name} did not stop gracefully`)); }, 10_000);
          })]);
        } finally { clearTimeout(timer); }
      }));
    } finally {
      for (const { child } of children) { child.stdout?.destroy(); child.stderr?.destroy(); }
    }
  }
  try {
    // Never attach to or terminate a developer's pre-existing server.
    for (const url of [API_ORIGIN + "/api/health", WEB_ORIGIN, PROVIDER_ORIGIN + "/health"]) {
      let occupied = false;
      try { await fetch(url, { signal: AbortSignal.timeout(1000) }); occupied = true; } catch { /* Free. */ }
      if (occupied) throw new Error(`Dedicated E2E port already occupied: ${url}`);
    }
    execFileSync(process.execPath, [join(web, "node_modules/vite/bin/vite.js"), "build"], { cwd: web, env, stdio: "pipe", timeout: 120_000 });
    launch("provider", process.execPath, ["web/e2e/provider.mjs"]);
    await waitReady(PROVIDER_ORIGIN + "/health");
    launch("api", "python", ["web/e2e/api_runner.py", stopPath]);
    await waitReady(API_ORIGIN + "/api/health");
    launch("vite", process.execPath, ["web/e2e/vite_runner.mjs"]);
    await waitReady(WEB_ORIGIN);
    const worker = launch("worker", "python", ["web/e2e/worker_runner.py", stopPath]);
    let ready = false;
    worker.stdout!.on("data", chunk => { if (chunk.toString().includes("AIclip worker ready")) ready = true; });
    const deadline = Date.now() + 10_000;
    while (!ready) {
      if (worker.exitCode !== null || Date.now() > deadline) throw new Error(`E2E worker not ready; see ${E2E_DATA_DIR}`);
      await new Promise(resolve => setTimeout(resolve, 50));
    }
    return stop;
  } catch (error) { await stop(); throw error; }
}
