import { expect, test } from "@playwright/test";

test("project home reads real API metadata and opens both creation paths", async ({ page, request }) => {
  const response = await request.get("/api/meta");
  expect(response.ok()).toBeTruthy();
  const meta = await response.json();
  expect(meta.baseline_commit).toBe("7bdbd350568eac7f90bbe74253e5bc8818bc9aea");
  expect(meta.stages.map((stage: { key: string }) => stage.key)).toEqual(["planning", "assets", "editing", "delivery"]);

  await page.goto("/");
  await expect(page.getByRole("heading", { name: /把零散的素材/ })).toBeVisible();
  await expect(page.locator(".service-badge")).toHaveText(meta.version);
  await page.getByRole("link", { name: /从一个创意开始/ }).click();
  await expect(page).toHaveURL(/\/workspace\/planning$/);
  await expect(page.getByRole("heading", { level: 1, name: "拍摄规划" })).toBeVisible();
  await page.goto("/");
  await page.getByRole("link", { name: /已有素材，直接剪辑/ }).click();
  await expect(page).toHaveURL(/\/workspace\/assets$/);
});

test("four-stage navigation and deep-link refresh stay usable", async ({ page }) => {
  await page.goto("/workspace/editing");
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  for (const stage of ["拍摄规划", "素材准备", "智能剪辑", "成片交付"]) {
    await page.getByRole("link", { name: new RegExp(stage) }).click();
    await expect(page.getByRole("heading", { level: 1, name: stage })).toBeVisible();
  }
  await page.getByRole("button", { name: "收起素材栏" }).click();
  await expect(page.getByRole("complementary", { name: "素材库" })).toHaveCount(0);
  await page.getByRole("button", { name: "展开素材栏" }).click();
  await expect(page.getByRole("complementary", { name: "素材库" })).toBeVisible();
});

test("a disconnected backend produces a visible error and retry recovers", async ({ page }) => {
  await page.route("**/api/meta", (route) => route.abort("failed"));
  await page.goto("/workspace/planning");
  await expect(page.getByRole("alert")).toContainText("暂时无法读取服务信息");
  await expect(page.getByRole("heading", { level: 1, name: "拍摄规划" })).toBeVisible();
  await page.unroute("**/api/meta");
  await page.getByRole("button", { name: "重新连接" }).click();
  await expect(page.getByRole("alert")).toHaveCount(0);
  await expect(page.locator(".service-badge")).toContainText("du01");
});

test("1024px layout keeps navigation and workspace controls in view", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto("/workspace/editing");
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  const dimensions = await page.evaluate(() => ({ width: window.innerWidth, scrollWidth: document.documentElement.scrollWidth }));
  expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.width);
  await expect(page.getByRole("button", { name: "收起 AI 助手" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "创作阶段" })).toBeVisible();
});

test("FastAPI serves the built SPA deep link without a blank refresh", async ({ page }) => {
  const response = await page.goto("http://127.0.0.1:8000/workspace/editing");
  expect(response?.status()).toBe(200);
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  await expect(page.locator(".service-badge")).toContainText("du01");
});

test("capture review screenshots", async ({ page }, testInfo) => {
  await page.goto("/");
  await expect(page.locator(".service-badge")).toContainText("du01");
  const home = await page.screenshot({ fullPage: true });
  await testInfo.attach("home", { body: home, contentType: "image/png" });
  await page.goto("/workspace/editing");
  await expect(page.locator(".service-badge")).toContainText("du01");
  const workspace = await page.screenshot({ fullPage: true });
  await testInfo.attach("workspace", { body: workspace, contentType: "image/png" });
});
