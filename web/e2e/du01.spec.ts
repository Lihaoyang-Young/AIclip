import { expect, test } from "@playwright/test";
import { createProject, goHome, registerUser } from "./helpers";
import packageInfo from "../package.json" with { type: "json" };
import { API_ORIGIN } from "./server";

test("project home reads real API metadata and both entries create real projects", async ({ page, request }) => {
  const response = await request.get("/api/meta");
  expect(response.ok()).toBeTruthy();
  const meta = await response.json();
  expect(meta.baseline_commit).toBe("7bdbd350568eac7f90bbe74253e5bc8818bc9aea");
  expect(meta.stages.map((stage: { key: string }) => stage.key)).toEqual(["planning", "assets", "editing", "delivery"]);

  await registerUser(page);
  await expect(page.locator(".service-badge")).toHaveText(meta.version);
  await createProject(page, "DU01 创意入口", "idea");
  await expect(page.getByRole("heading", { level: 1, name: "拍摄规划" })).toBeVisible();
  await goHome(page);
  await createProject(page, "DU01 素材入口", "assets");
  await expect(page.getByRole("heading", { level: 1, name: "素材准备" })).toBeVisible();
});

test("four-stage navigation and project deep-link refresh stay usable", async ({ page }) => {
  await registerUser(page);
  const projectId = await createProject(page, "DU01 四阶段", "idea");
  await page.goto(`/projects/${projectId}/workspace/editing`);
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  await expect(page.locator(".save-state")).toContainText("已保存");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  for (const stage of ["拍摄规划", "素材准备", "智能剪辑", "成片交付"]) {
    await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: new RegExp(stage) }).click();
    await expect(page.getByRole("heading", { level: 1, name: stage })).toBeVisible();
    await expect(page).toHaveURL(new RegExp(`/projects/${projectId}/workspace/`));
  }
  await page.getByRole("button", { name: "收起素材栏" }).click();
  await expect(page.getByRole("complementary", { name: "素材库" })).toHaveCount(0);
  await page.getByRole("button", { name: "展开素材栏" }).click();
  await expect(page.getByRole("complementary", { name: "素材库" })).toBeVisible();
});

test("a disconnected metadata request produces a visible error and retry recovers", async ({ page }) => {
  await registerUser(page);
  const projectId = await createProject(page, "DU01 断连恢复", "assets");
  await page.route("**/api/meta", (route) => route.abort("failed"));
  await page.goto(`/projects/${projectId}/workspace/assets`);
  await expect(page.locator(".connection-error")).toContainText("暂时无法读取服务信息");
  await expect(page.getByRole("heading", { level: 1, name: "素材准备" })).toBeVisible();
  await page.unroute("**/api/meta");
  await page.getByRole("button", { name: "重新连接" }).click();
  await expect(page.locator(".connection-error")).toHaveCount(0);
  await expect(page.locator(".service-badge")).toContainText(packageInfo.version);
});

test("1024px layout keeps project navigation and workspace controls in view", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await registerUser(page);
  await createProject(page, "DU01 1024 布局", "idea");
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  const dimensions = await page.evaluate(() => ({ width: window.innerWidth, scrollWidth: document.documentElement.scrollWidth }));
  expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.width);
  await expect(page.getByRole("button", { name: "收起 AI 助手" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "创作阶段" })).toBeVisible();
  await expect(page.getByRole("button", { name: "退出登录" })).toBeVisible();
});

test("FastAPI serves the built project SPA deep link without a blank refresh", async ({ page }) => {
  await registerUser(page);
  const projectId = await createProject(page, "DU01 静态深链", "idea");
  const response = await page.goto(`${API_ORIGIN}/projects/${projectId}/workspace/editing`);
  expect(response?.status()).toBe(200);
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  await expect(page.locator(".save-state")).toContainText("已保存");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  await expect(page.locator(".service-badge")).toContainText(packageInfo.version);
});

test("capture authenticated project home and workspace review screenshots", async ({ page }, testInfo) => {
  await registerUser(page);
  await expect(page.locator(".service-badge")).toContainText(packageInfo.version);
  await expect(page.getByText("还没有项目")).toBeVisible();
  const home = await page.screenshot({ fullPage: true });
  await testInfo.attach("home", { body: home, contentType: "image/png" });
  await createProject(page, "DU01 截图项目", "idea");
  const workspace = await page.screenshot({ fullPage: true });
  await testInfo.attach("workspace", { body: workspace, contentType: "image/png" });
});
