import { defineConfig } from "@playwright/test";
import { fileURLToPath } from "node:url";

const repository = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: "http://127.0.0.1:5173",
    browserName: "chromium",
    viewport: { width: 1280, height: 800 },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: "python -m uvicorn server.app:app --host 127.0.0.1 --port 8000",
      cwd: repository,
      url: "http://127.0.0.1:8000/api/health",
      timeout: 30_000,
      reuseExistingServer: !process.env.CI,
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort",
      cwd: fileURLToPath(new URL(".", import.meta.url)),
      url: "http://127.0.0.1:5173",
      timeout: 30_000,
      reuseExistingServer: !process.env.CI,
    },
  ],
});
