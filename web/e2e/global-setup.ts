import { appendFileSync, mkdirSync } from "node:fs";
import { spawn } from "node:child_process";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { E2E_DATA_DIR, PROVIDER_ORIGIN } from "./server";

export default async function globalSetup() {
  // Test workers must seed the same isolated data directory as this real Worker.
  process.env.AICLIP_F02_E2E_DATA_DIR = E2E_DATA_DIR;
  const repository = fileURLToPath(new URL("../..", import.meta.url));
  mkdirSync(E2E_DATA_DIR, { recursive: true });
  const logPath = join(E2E_DATA_DIR, "worker.log");
  const child = spawn("python", ["-m", "server.worker"], {
    cwd: repository,
    env: {
      ...process.env,
      AICLIP_DATA_DIR: E2E_DATA_DIR,
      AICLIP_SECURE_COOKIES: "0",
      DASHSCOPE_API_KEY: "playwright-offline-key",
      AICLIP_API_URL: `${PROVIDER_ORIGIN}/analysis`,
      AICLIP_ASR_API_URL: `${PROVIDER_ORIGIN}/asr`,
      AICLIP_PROVIDER_ALLOW_LOOPBACK: "1",
      AICLIP_JOB_HEARTBEAT_SECONDS: "0.1",
      AICLIP_JOB_LEASE_SECONDS: "10",
      AICLIP_WORKER_POLL_SECONDS: "0.05",
      PYTHONIOENCODING: "utf-8",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let ready = false;
  child.stdout.on("data", (chunk) => {
    appendFileSync(logPath, chunk);
    if (chunk.toString().includes("AIclip worker ready")) ready = true;
  });
  child.stderr.on("data", (chunk) => appendFileSync(logPath, chunk));

  await new Promise<void>((resolve, reject) => {
    const deadline = Date.now() + 10_000;
    const check = () => {
      if (ready) {
        resolve();
        return;
      }
      if (child.exitCode !== null) {
        reject(new Error(`E2E worker exited early (${child.exitCode}); see ${logPath}`));
        return;
      }
      if (Date.now() > deadline) {
        child.kill();
        reject(new Error("Timed out starting the real E2E worker"));
        return;
      }
      setTimeout(check, 50);
    };
    check();
  });

  return async () => {
    if (child.exitCode === null) {
      child.kill();
      await new Promise<void>((resolve) => child.once("exit", () => resolve()));
    }
  };
}
