import { expect, test } from "../../../../web/node_modules/@playwright/test/index.mjs";
import { createProject, registerUser } from "../../../../web/e2e/helpers";

// Expected AT047 behavior: an adopted generated Asset appears in the live AssetPanel
// without a reload. This intentionally fails on the fixed target if the panel is stale.
test("review: adopted generated Asset is visible in live library", async ({ page }, testInfo) => {
  await registerUser(page);
  const projectId = await createProject(page, "DU11 Review 素材库", "assets");
  const panel = page.getByRole("region", { name: "受控辅助生成" });
  await panel.getByRole("checkbox", { name: "允许本项目使用AI补充素材" }).check();
  await panel.getByRole("checkbox", { name: "补充空镜" }).check();
  await panel.getByRole("button", { name: "保存生成设置" }).click();
  await panel.getByLabel("让AI根据当前项目提出补充建议").fill("建议空镜");
  await panel.getByRole("button", { name: "获取AI建议（不生成视频）" }).click();
  await panel.getByRole("button", { name: "采用这条建议，准备确认" }).click();
  await panel.getByRole("region", { name: "本次生成确认" })
    .getByRole("button", { name: "确认并生成这一次" }).click();
  await expect(panel.locator("video[aria-label^='AI生成候选']")).toBeVisible({ timeout: 30_000 });
  await panel.getByRole("button", { name: "采用并插入当前Timeline" }).click();
  await expect(panel.getByText(/候选已采用并插入当前Timeline/)).toBeVisible();
  // The notice is set before follow-up loads. Wait until the whole action, including
  // its generation/workspace refresh, has left busy state before reading the UI.
  await expect(panel.getByText("正在处理，请勿重复点击")).toHaveCount(0);
  const assetPanel = page.getByRole("complementary", { name: "素材库" });
  const badge = assetPanel.locator(".count-badge");
  const beforeReload = await badge.textContent();
  const uiStatus = await panel.locator(".generation-request strong").first().textContent();
  const generation = await (await page.request.get(`/api/projects/${projectId}/generation`)).json();
  const persistedStatus = generation.requests[0].status;
  const apiAssets = await (await page.request.get(`/api/projects/${projectId}/assets`)).json();
  await page.screenshot({ path: testInfo.outputPath("asset-panel-before-reload.png"), fullPage: true });
  await page.reload();
  await expect(page.getByRole("region", { name: "受控辅助生成" })).toBeVisible();
  await expect(assetPanel).toHaveAttribute("aria-busy", "false");
  const afterReload = await assetPanel.locator(".count-badge").textContent();
  await page.screenshot({ path: testInfo.outputPath("asset-panel-after-reload.png"), fullPage: true });
  console.log("ASSET_PANEL_REPRO", JSON.stringify({
    beforeReload, uiStatus, persistedStatus, apiAssetCount: apiAssets.assets.length, afterReload,
    origins: apiAssets.assets.map((asset: { origin: string }) => asset.origin),
  }));
  expect({ beforeReload, uiStatus, persistedStatus, apiAssetCount: apiAssets.assets.length, afterReload }).toEqual({
    beforeReload: "1", uiStatus: "已采用", persistedStatus: "adopted", apiAssetCount: 1, afterReload: "1",
  });
});
