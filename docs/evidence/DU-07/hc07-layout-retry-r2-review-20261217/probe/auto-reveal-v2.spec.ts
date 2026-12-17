import { writeFileSync } from "node:fs";
import { expect, test } from "../../../../../web/node_modules/@playwright/test/index.mjs";
import "../../../../../web/e2e/du07-hc07.spec";

// Reviewer-only observer: run the unchanged formal HC07 scenario while recording
// the product's own mount-time auto-reveal, not the test helper's later scrolling.
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    const records: Array<Record<string, unknown>> = [];
    Object.defineProperty(window, "__hc07ReviewerAutoReveal", { value: records });
    const original = Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView = function (options?: boolean | ScrollIntoViewOptions) {
      const result = original.call(this, options);
      if (this instanceof HTMLElement && this.classList.contains("normalization-consent")
        && typeof options === "object" && options.block === "nearest") {
        const rect = this.getBoundingClientRect();
        records.push({
          purpose: this.querySelector("strong")?.textContent ?? "",
          viewport: { width: window.innerWidth, height: window.innerHeight },
          rect: { x: rect.x, y: rect.y, width: rect.width, height: rect.height,
            bottom: rect.bottom, right: rect.right },
          scrollY: window.scrollY,
        });
      }
      return result;
    };
  });
});

test.afterEach(async ({ page }, testInfo) => {
  const records = await page.evaluate(() => (
    (window as unknown as { __hc07ReviewerAutoReveal: Array<Record<string, unknown>> })
      .__hc07ReviewerAutoReveal
  ));
  const output = process.env.AICLIP_REVIEW_PROBE_JSON;
  if (output) writeFileSync(output, JSON.stringify(records, null, 2));
  await testInfo.attach("reviewer-auto-reveal", {
    body: JSON.stringify(records, null, 2), contentType: "application/json",
  });
  console.log(`HC07_REVIEW_AUTO_REVEAL ${JSON.stringify(records)}`);
  // React development StrictMode invokes each mount effect twice. The unchanged
  // formal path has four distinct consent mounts, hence four unique geometries.
  const unique = [...new Set(records.map((record) => JSON.stringify(record)))];
  expect(unique.length).toBe(4);
  expect(records.length).toBe(8);
  for (const record of records) {
    const viewport = record.viewport as { width: number; height: number };
    const rect = record.rect as { x: number; y: number; bottom: number; right: number };
    expect(rect.x, `auto-reveal x for ${record.purpose}`).toBeGreaterThanOrEqual(0);
    expect(rect.y, `auto-reveal y for ${record.purpose}`).toBeGreaterThanOrEqual(0);
    expect(rect.right, `auto-reveal right for ${record.purpose}`).toBeLessThanOrEqual(viewport.width + 1);
    expect(rect.bottom, `auto-reveal bottom for ${record.purpose}`).toBeLessThanOrEqual(viewport.height + 1);
  }
});
