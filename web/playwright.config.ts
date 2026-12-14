import { defineConfig } from "@playwright/test";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { API_ORIGIN, WEB_ORIGIN } from "./e2e/server";

const repository = fileURLToPath(new URL("..", import.meta.url));
const isolatedDataDir = mkdtempSync(join(tmpdir(), "aiclip-du02-e2e-"));

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: WEB_ORIGIN,
    browserName: "chromium",
    viewport: { width: 1280, height: 800 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      // Build first so the FastAPI static deep-link assertion uses this frontend.
      command: "npm run build --prefix web && python -m uvicorn server.app:app --host 127.0.0.1 --port 18002",
      cwd: repository,
      env: {
        AICLIP_DATA_DIR: isolatedDataDir,
        AICLIP_SECURE_COOKIES: "0",
        AICLIP_BUILD_COMMIT: "du02-e2e",
      },
      url: `${API_ORIGIN}/api/health`,
      timeout: 120_000,
      reuseExistingServer: false,
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 15173 --strictPort",
      cwd: fileURLToPath(new URL(".", import.meta.url)),
      env: { AICLIP_API_PROXY_TARGET: API_ORIGIN },
      url: WEB_ORIGIN,
      timeout: 30_000,
      reuseExistingServer: false,
    },
  ],
});
