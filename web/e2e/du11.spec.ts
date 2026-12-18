import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { expect, test } from "@playwright/test";
import { createProject, registerUser } from "./helpers";
import { PROVIDER_ORIGIN } from "./server";

test("DU11 suggestion, one-shot consent, candidate review, adoption and export with generation off", async ({ page }, testInfo) => {
  await registerUser(page);
  const projectId = await createProject(page, "DU11 受控生成", "assets");
  const panel = page.getByRole("region", { name: "受控辅助生成" });
  await expect(panel).toBeVisible();
  await panel.getByRole("checkbox", { name: "允许本项目使用AI补充素材" }).check();
  await panel.getByRole("checkbox", { name: "补充空镜" }).check();
  await panel.getByRole("button", { name: "保存生成设置" }).click();
  await expect(panel.getByText(/每次视频仍需单独确认/)).toBeVisible();

  await panel.getByLabel("让AI根据当前项目提出补充建议").fill("DU11_INVALID_REPLY");
  await panel.getByRole("button", { name: "获取AI建议（不生成视频）" }).click();
  await expect(panel.getByRole("alert")).toContainText("AI建议未返回有效 JSON", { timeout: 30_000 });
  await expect(panel.getByText("采用这条建议，准备确认")).toHaveCount(0);
  await panel.getByLabel("让AI根据当前项目提出补充建议").fill("建议一个校园衔接空镜");
  await panel.getByRole("button", { name: "获取AI建议（不生成视频）" }).click();
  await expect(panel.getByText("校园图书馆外的蓝色测试空镜", { exact: true })).toBeVisible({ timeout: 30_000 });
  await expect(panel.getByRole("alert")).toHaveCount(0);
  let submissions = await (await page.request.get(`${PROVIDER_ORIGIN}/generation-requests`)).json();
  expect(submissions.count).toBe(0);

  await panel.getByRole("button", { name: "采用这条建议，准备确认" }).click();
  const consent = panel.getByRole("region", { name: "本次生成确认" });
  await expect(consent).toBeVisible();
  await expect(consent).toContainText("费用未知");
  await expect(consent).toContainText("校园图书馆外的蓝色测试空镜");
  submissions = await (await page.request.get(`${PROVIDER_ORIGIN}/generation-requests`)).json();
  expect(submissions.count).toBe(0);
  const fingerprint = await consent.locator("code").innerText();
  await page.reload();
  await panel.getByRole("button", { name: "继续核对这次请求" }).click();
  await expect(consent.locator("code")).toHaveText(fingerprint);
  submissions = await (await page.request.get(`${PROVIDER_ORIGIN}/generation-requests`)).json();
  expect(submissions.count).toBe(0);
  await consent.getByRole("button", { name: "确认并生成这一次" }).click();

  const candidate = panel.locator("video[aria-label^='AI生成候选']");
  await expect(candidate).toBeVisible({ timeout: 30_000 });
  await expect(candidate).toBeInViewport();
  submissions = await (await page.request.get(`${PROVIDER_ORIGIN}/generation-requests`)).json();
  expect(submissions.count).toBe(1);
  expect(submissions.requests[0].parameters).toMatchObject({
    size: "1280*720", duration: 2, prompt_extend: false, shot_type: "single", watermark: true,
  });
  const candidateSource = await candidate.getAttribute("src");
  expect(candidateSource).toBeTruthy();
  const media = await page.request.get(candidateSource!);
  expect(media.status()).toBe(200);
  expect((await media.body()).length).toBeGreaterThan(1000);
  const assetPanel = page.locator("#asset-panel");
  await expect(assetPanel.locator(".count-badge")).toHaveText("1");
  await expect(assetPanel.getByText("AI生成 · 非实拍 · 待评估", { exact: true })).toBeVisible();
  const adoptButton = panel.getByRole("button", { name: "采用并插入当前Timeline" });
  await expect(adoptButton).toBeInViewport();
  await page.screenshot({ path: testInfo.outputPath("du11-candidate.png"), fullPage: true });

  await adoptButton.click();
  await expect(panel.getByText(/候选已采用并插入当前Timeline/)).toBeVisible();
  await expect(panel.getByText("已采用", { exact: true }).first()).toBeVisible();
  await expect(assetPanel.locator(".count-badge")).toHaveText("1");
  await expect(assetPanel.getByText("AI生成 · 非实拍 · 已采用", { exact: true })).toBeVisible();
  await expect(panel.getByRole("button", { name: "重试采用（不会重复插入）" })).toHaveCount(0);
  await page.getByRole("button", { name: /03.*智能剪辑/ }).click();
  const exportButton = page.getByRole("button", { name: "导出当前 Timeline" });
  await expect(exportButton).toBeEnabled();
  await exportButton.click();
  await expect.poll(async () => {
    const response = await page.request.get(`/api/projects/${projectId}/artifacts`);
    return (await response.json()).artifacts.length;
  }, { timeout: 60_000 }).toBe(1);

  await page.getByRole("button", { name: /02.*素材准备/ }).click();
  await panel.getByRole("checkbox", { name: "允许本项目使用AI补充素材" }).uncheck();
  await panel.getByRole("button", { name: "保存生成设置" }).click();
  await expect(panel.getByText(/已关闭新生成；已有素材和普通剪辑保留/)).toBeVisible();
  await page.getByRole("button", { name: /03.*智能剪辑/ }).click();
  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  let artifacts: { artifact_id: string; download_url: string }[] = [];
  await expect.poll(async () => {
    const response = await page.request.get(`/api/projects/${projectId}/artifacts`);
    artifacts = (await response.json()).artifacts;
    return artifacts.length;
  }, { timeout: 60_000 }).toBe(2);
  const download = await page.request.get(`/api/projects/${projectId}/artifacts/${artifacts[0].artifact_id}/download`);
  expect(download.status()).toBe(200);
  const output = testInfo.outputPath("du11-export.mp4");
  writeFileSync(output, await download.body());
  execFileSync("ffmpeg", ["-nostdin", "-v", "error", "-xerror", "-i", output, "-f", "null", "-"], {
    stdio: "pipe", timeout: 60_000,
  });
  await page.screenshot({ path: testInfo.outputPath("du11-generation-off.png"), fullPage: true });
});
