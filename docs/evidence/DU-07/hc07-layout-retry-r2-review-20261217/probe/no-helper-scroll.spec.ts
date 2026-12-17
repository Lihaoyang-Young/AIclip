import { writeFileSync } from "node:fs";
import { test } from "../../../../../web/node_modules/@playwright/test/index.mjs";
import "../../../../../web/e2e/du07-hc07.spec";

// Strict reviewer probe: the formal helper currently scrolls the dialog on the
// user's behalf. Suppress only that compensating {block:"start"} call. Product
// mount-time {block:"nearest"} and all other browser behavior remain unchanged.
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    const records: Array<Record<string, unknown>> = [];
    Object.defineProperty(window, "__hc07ReviewerSuppressedHelperScroll", { value: records });
    const original = Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView = function (options?: boolean | ScrollIntoViewOptions) {
      if (this instanceof HTMLElement && this.classList.contains("normalization-consent")
        && typeof options === "object" && options.block === "start") {
        const rect = this.getBoundingClientRect();
        records.push({
          purpose: this.querySelector("strong")?.textContent ?? "",
          hasScopeDigest: Boolean(this.querySelector("code")),
          viewport: { width: window.innerWidth, height: window.innerHeight },
          rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height,
            bottom: rect.bottom, right: rect.right },
          scrollY: window.scrollY,
        });
        return undefined;
      }
      return original.call(this, options);
    };
  });
});

test.afterEach(async ({ page }, testInfo) => {
  const records = await page.evaluate(() => (
    (window as unknown as { __hc07ReviewerSuppressedHelperScroll: Array<Record<string, unknown>> })
      .__hc07ReviewerSuppressedHelperScroll
  ));
  const output = process.env.AICLIP_REVIEW_PROBE_JSON;
  if (output) writeFileSync(output, JSON.stringify(records, null, 2));
  await testInfo.attach("reviewer-suppressed-helper-scroll", {
    body: JSON.stringify(records, null, 2), contentType: "application/json",
  });
  console.log(`HC07_REVIEW_SUPPRESSED_HELPER ${JSON.stringify(records)}`);
});
