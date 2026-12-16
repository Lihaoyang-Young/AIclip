// Official tests unchanged. Only output placement is overridden.
import base from "../../../../web/playwright.config";
import { defineConfig } from "../../../../web/node_modules/@playwright/test";
import { fileURLToPath } from "node:url";
export default defineConfig({
  ...base,
  testDir: fileURLToPath(new URL("../../../../web/e2e", import.meta.url)),
  globalSetup: fileURLToPath(new URL("../../../../web/e2e/global-setup.ts", import.meta.url)),
  outputDir: fileURLToPath(new URL("../../../../runtime/r2review/e2e-results", import.meta.url)),
  reporter: [
    ["list"],
    ["json", { outputFile: fileURLToPath(new URL("official-e2e.json", import.meta.url)) }],
    ["html", { open: "never", outputFolder: fileURLToPath(new URL("../../../../runtime/r2review/e2e-html", import.meta.url)) }],
  ],
});
