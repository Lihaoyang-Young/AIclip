import { defineConfig } from "../../../../web/node_modules/@playwright/test/index.mjs";

export default defineConfig({
  testDir: ".",
  testMatch: "review-asset-panel.spec.ts",
  fullyParallel: false,
  workers: 1,
  globalSetup: "../../../../web/e2e/global-setup.ts",
  reporter: [["list"]],
  use: {
    baseURL: `http://127.0.0.1:${process.env.AICLIP_E2E_WEB_PORT ?? "16611"}`,
    browserName: "chromium",
    viewport: { width: 1280, height: 800 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
});
