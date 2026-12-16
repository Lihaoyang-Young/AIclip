import base from "../../../../web/playwright.config.ts";
import { defineConfig } from "../../../../web/node_modules/@playwright/test/index.mjs";
import { fileURLToPath } from "node:url";

const here = new URL(".", import.meta.url);
const absolute = (relative) => fileURLToPath(new URL(relative, here));

export default defineConfig({
  ...base,
  testDir: absolute("../../../../web/e2e/"),
  globalSetup: absolute("../../../../web/e2e/global-setup.ts"),
  outputDir: absolute("../../../../runtime/r2review/official-e2e-results/"),
  reporter: [
    ["list"],
    ["json", { outputFile: absolute("official-e2e.json") }],
    ["html", { open: "never", outputFolder: absolute("../../../../runtime/r2review/official-e2e-html/") }],
  ],
});
