import { expect, test } from "@playwright/test";
import { createProject, goHome, loginUser, logoutUser, registerUser, uniqueUsername } from "./helpers";

test("register, logout/login, two-project lifecycle, refresh and second-user isolation", async ({ page }) => {
  test.setTimeout(90_000);
  const userA = uniqueUsername("owner");
  await registerUser(page, userA);
  await logoutUser(page);
  await loginUser(page, userA);

  const firstId = await createProject(page, "保留的创意项目", "idea");
  await goHome(page);
  const secondId = await createProject(page, "只删除这个项目", "assets");
  await goHome(page);
  await expect(page.locator(".project-card")).toHaveCount(2);

  const firstCard = page.locator(".project-card").filter({ has: page.locator(`[id="project-title-${firstId}"]`) });
  await firstCard.getByRole("button", { name: "重命名" }).click();
  await firstCard.getByLabel("新项目名称").fill("改名后仍然保留");
  await firstCard.getByRole("button", { name: "保存名称" }).click();
  await expect(page.getByRole("heading", { name: "改名后仍然保留", exact: true })).toBeVisible();

  await firstCard.getByRole("link", { name: /继续创作/ }).click();
  await expect(page).toHaveURL(new RegExp(`/projects/${firstId}/workspace/planning$`));
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  await expect(page).toHaveURL(new RegExp(`/projects/${firstId}/workspace/editing$`));
  await expect(page.locator(".save-state")).toContainText("已保存");
  await page.reload();
  await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  await expect(page.getByText("改名后仍然保留", { exact: true })).toBeVisible();
  await expect(page.locator(".save-state")).toContainText("已保存");
  await goHome(page);

  const secondCard = page.locator(".project-card").filter({ has: page.locator(`[id="project-title-${secondId}"]`) });
  await secondCard.getByRole("button", { name: "删除" }).click();
  await expect(secondCard.getByText(/其他项目不受影响/)).toBeVisible();
  await secondCard.getByRole("button", { name: "确认删除" }).click();
  await expect(page.locator(`[id="project-title-${secondId}"]`)).toHaveCount(0);
  await expect(page.locator(`[id="project-title-${firstId}"]`)).toHaveText("改名后仍然保留");
  await expect(page.locator(".project-card")).toHaveCount(1);

  await logoutUser(page);
  const userB = uniqueUsername("other");
  await page.getByRole("link", { name: "创建账号" }).click();
  await page.getByLabel("用户名", { exact: true }).fill(userB);
  await page.getByLabel("密码", { exact: true }).fill("anotherE2E2026safe");
  await page.getByRole("button", { name: "注册并登录" }).click();
  await expect(page.getByText("还没有项目")).toBeVisible();
  await expect(page.getByText("改名后仍然保留", { exact: true })).toHaveCount(0);

  const forbidden = await page.request.get(`/api/projects/${firstId}`);
  expect(forbidden.status()).toBe(404);
  await page.goto(`/projects/${firstId}/workspace/planning`);
  await expect(page.getByRole("heading", { name: "无法打开这个项目" })).toBeVisible();
  await expect(page.getByRole("alert")).toContainText("不存在或无权访问");
  await expect(page.getByText("改名后仍然保留", { exact: true })).toHaveCount(0);
});

test("small screens keep registration, logout and real project creation reachable", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 720 });
  await registerUser(page);
  await expect(page.getByRole("button", { name: "退出登录" })).toBeVisible();
  await expect(page.getByLabel("创意项目名称", { exact: true })).toBeVisible();
  await expect(page.getByLabel("素材项目名称", { exact: true })).toBeVisible();
  let dimensions = await page.evaluate(() => ({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth }));
  expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.width);

  await createProject(page, "小屏真实项目", "assets");
  await expect(page.getByRole("heading", { level: 1, name: "素材准备" })).toBeVisible();
  await expect(page.getByRole("button", { name: "退出登录" })).toBeVisible();
  dimensions = await page.evaluate(() => ({ width: innerWidth, scrollWidth: document.documentElement.scrollWidth }));
  expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.width);
});
