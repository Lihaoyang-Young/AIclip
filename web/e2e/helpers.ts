import { expect, type Page } from "@playwright/test";

export const TEST_PASSWORD = "aiclipE2E2026safe";

export function uniqueUsername(prefix = "user"): string {
  return `${prefix}-${crypto.randomUUID().replaceAll("-", "").slice(0, 12)}`;
}

export async function registerUser(page: Page, username = uniqueUsername()): Promise<string> {
  await page.goto("/register");
  await page.getByLabel("用户名", { exact: true }).fill(username);
  await page.getByLabel("密码", { exact: true }).fill(TEST_PASSWORD);
  await page.getByRole("button", { name: "注册并登录" }).click();
  await expect(page.getByRole("heading", { name: /把零散的素材/ })).toBeVisible();
  return username;
}

export async function loginUser(page: Page, username: string): Promise<void> {
  await page.getByLabel("用户名", { exact: true }).fill(username);
  await page.getByLabel("密码", { exact: true }).fill(TEST_PASSWORD);
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByRole("heading", { name: /把零散的素材/ })).toBeVisible();
}

export async function createProject(page: Page, name: string, mode: "idea" | "assets"): Promise<string> {
  await page.getByLabel(mode === "idea" ? "创意项目名称" : "素材项目名称", { exact: true }).fill(name);
  await page.getByRole("button", { name: mode === "idea" ? /开始规划/ : /整理素材/ }).click();
  await expect(page).toHaveURL(new RegExp(`/projects/[^/]+/workspace/${mode === "idea" ? "planning" : "assets"}$`));
  await expect(page.getByText(name, { exact: true })).toBeVisible();
  await expect(page.locator(".save-state")).toContainText("已保存");
  return /\/projects\/([^/]+)\/workspace\//.exec(page.url())![1];
}

export async function goHome(page: Page): Promise<void> {
  await page.getByRole("link", { name: "返回 AIclip 项目首页" }).click();
  await expect(page.getByRole("heading", { name: "最近项目" })).toBeVisible();
  await expect(page.locator(".empty-projects[role=status]")).toHaveCount(0);
}

export async function logoutUser(page: Page): Promise<void> {
  await page.getByRole("button", { name: "退出登录" }).click();
  await expect(page.getByRole("heading", { name: "登录 AIclip" })).toBeVisible();
}
