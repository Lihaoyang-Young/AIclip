import { defineConfig } from "../../../../../web/node_modules/@playwright/test/index.mjs";
import { fileURLToPath } from "node:url";
import {
  API_ORIGIN, API_PORT, E2E_DATA_DIR, PROVIDER_ORIGIN, WEB_ORIGIN, WEB_PORT, PROVIDER_PORT,
} from "../../../../../web/e2e/server";

const repository = fileURLToPath(new URL("../../../../../", import.meta.url));
const web = fileURLToPath(new URL("../../../../../web/", import.meta.url));

export default defineConfig({
  testDir: ".",
  testMatch: "no-helper-scroll.spec.ts",
  fullyParallel: false,
  workers: 1,
  globalSetup: fileURLToPath(new URL("../../../../../web/e2e/global-setup.ts", import.meta.url)),
  reporter: [["list"]],
  use: {
    baseURL: WEB_ORIGIN,
    browserName: "chromium",
    viewport: { width: 1280, height: 800 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: `npm run build --prefix web && python -m uvicorn server.app:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: repository,
      env: {
        AICLIP_DATA_DIR: E2E_DATA_DIR,
        AICLIP_SECURE_COOKIES: "0",
        AICLIP_BUILD_COMMIT: "du06-e2e",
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
      command: `npm run dev -- --host 127.0.0.1 --port ${WEB_PORT} --strictPort`,
      cwd: web,
      env: { AICLIP_API_PROXY_TARGET: API_ORIGIN },
      url: WEB_ORIGIN,
      timeout: 30_000,
      reuseExistingServer: false,
    },
    {
      command: "node e2e/provider.mjs",
      env: { AICLIP_E2E_PROVIDER_PORT: String(PROVIDER_PORT) },
      cwd: web,
      url: `${PROVIDER_ORIGIN}/health`,
      timeout: 30_000,
      reuseExistingServer: false,
    },
  ],
});
