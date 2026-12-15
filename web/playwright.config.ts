import { defineConfig } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { API_ORIGIN, E2E_DATA_DIR, PROVIDER_ORIGIN, WEB_ORIGIN } from "./e2e/server";

const repository = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  globalSetup: "./e2e/global-setup.ts",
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
        AICLIP_DATA_DIR: E2E_DATA_DIR,
        AICLIP_SECURE_COOKIES: "0",
        AICLIP_BUILD_COMMIT: "du04-e2e",
        DASHSCOPE_API_KEY: "playwright-offline-key",
        AICLIP_API_URL: `${PROVIDER_ORIGIN}/analysis`,
        AICLIP_ASR_API_URL: `${PROVIDER_ORIGIN}/asr`,
        AICLIP_PROVIDER_ALLOW_LOOPBACK: "1",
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
    {
      command: "node e2e/provider.mjs",
      cwd: fileURLToPath(new URL(".", import.meta.url)),
      url: `${PROVIDER_ORIGIN}/health`,
      timeout: 30_000,
      reuseExistingServer: false,
    },
  ],
});
