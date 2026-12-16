import { execFileSync } from "node:child_process";
import { mkdtempSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

test("F02 recovered detached video captions follow GUI linked move/delete and undo without relinking old audio", async ({ page }, testInfo) => {
  test.setTimeout(120_000);
  const dataDirectory = process.env.AICLIP_F02_E2E_DATA_DIR;
  if (!dataDirectory) throw new Error("F02 global setup data directory missing");
  const seed = JSON.parse(execFileSync("python", [
    fileURLToPath(new URL("./f02_seed.py", import.meta.url)), dataDirectory,
  ], { encoding: "utf8" }));
  const project = seed.project_id;
  await page.goto("/login");
  await page.getByLabel("用户名", { exact: true }).fill("DU04UpgradeSubtitles");
  await page.getByLabel("密码", { exact: true }).fill("Correct-horse-12345");
  await page.getByRole("button", { name: "登录", exact: true }).click();
  await expect(page.getByRole("heading", { name: /把零散的素材/ })).toBeVisible();
  await page.goto(`/projects/${project}/workspace/editing`);
  const workspace = async () => {
    const response = await page.request.get(`/api/projects/${project}/workspace`);
    expect(response.status()).toBe(200);
    return response.json();
  };
  const clips = (w: any, role: string) => w.timeline.tracks.find((t: any) => t.role === role).clips;
  await expect.poll(async () => {
    const w = await workspace();
    return w.timeline?.metadata.legacy_subtitles_pending;
  }, { timeout: 30_000 }).toBe(false);
  const restored = await workspace();
  await expect(page.locator(".timeline-toolbar")).toContainText(`Timeline revision ${restored.timeline.revision}`);
  const cue = clips(restored, "subtitle").find((s: any) => s.timeline_start === 0);
  expect(cue.linked_group_id).toBeTruthy();
  for (const old of seed.old_audio) {
    expect(clips(restored, "original").find((a: any) => a.id === old.id)).toEqual(old);
  }
  const oldAudio = clips(restored, "original");
  await page.getByRole("button", { name: /视频 V1 f02-blue\.mp4 0\.000秒/ }).click();
  await page.getByLabel("联动规则").selectOption("linked");
  await page.getByLabel("成片位置（秒）", { exact: true }).fill("1");
  await page.getByRole("button", { name: "保存位置" }).click();
  await expect.poll(async () => clips(await workspace(), "subtitle").find((s: any) => s.id === cue.id)?.timeline_start).toBe(1_000_000);
  const moved = await workspace();
  expect(clips(moved, "original")).toEqual(oldAudio);
  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  let job: any;
  await expect.poll(async () => {
    job = (await workspace()).jobs.find((j: any) => j.type === "timeline_export");
    return job?.status;
  }, { timeout: 60_000 }).toBe("succeeded");
  expect(job.result.subtitles_vtt).toContain("00:00:01.000 --> 00:00:01.900");
  expect(job.result.subtitles_vtt).not.toContain("00:00:00.000 --> 00:00:00.900");
  const artifact = (await workspace()).artifacts.find((a: any) => a.job_id === job.job_id);
  const media = join(mkdtempSync(join(tmpdir(), "f02-browser-")), "moved.mp4");
  writeFileSync(media, await (await page.request.get(artifact.download_url)).body());
  execFileSync("ffmpeg", ["-v", "error", "-xerror", "-i", media, "-f", "null", "-"]);
  const pixels = execFileSync("ffmpeg", ["-v", "error", "-ss", "0.2", "-i", media, "-frames:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], { maxBuffer: 8 * 1024 * 1024 });
  expect(pixels.every((value) => value < 5)).toBe(true);
  await page.getByRole("button", { name: /视频 V1 f02-blue\.mp4 1\.000秒/ }).click();
  page.once("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "删除片段", exact: true }).click();
  await expect.poll(async () => clips(await workspace(), "subtitle").some((s: any) => s.id === cue.id)).toBe(false);
  const deleted = await workspace();
  expect(clips(deleted, "original")).toEqual(oldAudio);
  expect(clips(deleted, "subtitle")).toHaveLength(1);
  await page.getByRole("button", { name: "撤销", exact: true }).click();
  await expect.poll(async () => clips(await workspace(), "subtitle").some((s: any) => s.id === cue.id)).toBe(true);
  await page.getByRole("button", { name: "重做", exact: true }).click();
  await expect.poll(async () => clips(await workspace(), "subtitle").some((s: any) => s.id === cue.id)).toBe(false);
  await page.reload();
  await expect(page.getByRole("button", { name: /视频 V1 f02-blue\.mp4 2\.000秒/ })).toBeVisible();
  expect(clips(await workspace(), "original")).toEqual(oldAudio);
  await testInfo.attach("f02-browser", { body: await page.screenshot({ fullPage: true }), contentType: "image/png" });
  await testInfo.attach("f02-states", { body: JSON.stringify({ restored, moved, deleted, job, media }), contentType: "application/json" });
});
