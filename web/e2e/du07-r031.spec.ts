import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { createProject, registerUser } from "./helpers";

function videoFixture(directory: string): string {
  const path = join(directory, "dialogue-2s.mp4");
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=2",
    "-f", "lavfi", "-i",
    "aevalsrc=0.5*sin(2*PI*880*t)|0.5*sin(2*PI*880*t):s=48000:d=2:c=stereo",
    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "192k", path,
  ], { stdio: "pipe" });
  return path;
}

function musicFixture(directory: string): string {
  const path = join(directory, "music-2s.wav");
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", "aevalsrc=0.2*sin(2*PI*440*t)|0.2*sin(2*PI*440*t):s=48000:d=2:c=stereo",
    "-c:a", "pcm_s16le", path,
  ], { stdio: "pipe" });
  return path;
}

async function workspace(page: Page, pid: string): Promise<any> {
  const response = await page.request.get(`/api/projects/${pid}/workspace`);
  expect(response.status()).toBe(200);
  return response.json();
}

function audioPcm(path: string): Float32Array {
  const raw = execFileSync("ffmpeg", [
    "-v", "error", "-xerror", "-i", path, "-vn", "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
  ], { maxBuffer: 64 * 1024 * 1024 });
  return new Float32Array(raw.buffer, raw.byteOffset, Math.floor(raw.byteLength / 4));
}

function assertExactAacPackets(path: string, expectedSamples: number): void {
  const packets = JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-select_streams", "a:0", "-show_packets",
    "-show_entries", "packet=pts,duration:packet_side_data=skip_samples,discard_padding",
    "-of", "json", path,
  ], { encoding: "utf8" })).packets as Array<Record<string, any>>;
  const dataPackets = Math.ceil(expectedSamples / 1024);
  expect(packets).toHaveLength(dataPackets + 1);
  expect(Number(packets[0].pts)).toBe(-1024);
  expect(Number((packets[0].side_data_list?.[0] ?? {}).skip_samples ?? 0)).toBe(1024);
  const expectedDiscard = dataPackets * 1024 - expectedSamples;
  for (let index = 1; index < packets.length; index++) {
    expect(Number(packets[index].pts)).toBe((index - 1) * 1024);
    if (index < packets.length - 1) expect(Number(packets[index].duration)).toBe(1024);
    const side = packets[index].side_data_list?.[0] ?? {};
    expect(Number(side.skip_samples ?? 0)).toBe(0);
    expect(Number(side.discard_padding ?? 0)).toBe(index === packets.length - 1 ? expectedDiscard : 0);
  }
  const last = packets[packets.length - 1];
  const lastDuration = Number(last.duration);
  expect([1024, 1024 - expectedDiscard]).toContain(lastDuration);
  const presentedEnd = Number(last.pts) + lastDuration - (lastDuration === 1024 ? expectedDiscard : 0);
  expect(presentedEnd).toBe(expectedSamples);
}

test("DU07 R031 music ducking + normalization consent/preview/export real path", async ({ page }, testInfo) => {
  test.setTimeout(300_000);
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du07-r031-e2e-"));
  const mediaDirectory = process.env.AICLIP_DU07_E2E_MEDIA_DIR ?? join(directory, "media");
  mkdirSync(mediaDirectory, { recursive: true });
  const video = videoFixture(directory);
  const music = musicFixture(directory);
  await registerUser(page, `du07r031-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "DU07 R031 避让与归一化", "assets");
  const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(video);
  await expect(page.getByRole("button", { name: /dialogue-2s\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("上传配乐/音频", { exact: true }).setInputFiles(music);
  await expect(page.getByRole("button", { name: /music-2s\.wav/ })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  for (const [label, revision] of [["dialogue-2s.mp4（视频）", 2], ["music-2s.wav（音频）", 3]] as const) {
    await page.getByLabel("选择素材").selectOption({ label });
    await page.getByRole("button", { name: "加入时间轴" }).click();
    await expect(page.locator(".timeline-toolbar")).toContainText(`Timeline revision ${revision}`);
  }
  // Select music clip, enable ducking with strict defaults, verify protection.
  await page.getByRole("button", { name: /音乐 M1 music-2s\.wav 0\.000秒/ }).click();
  await page.getByLabel("自动避让开关").check();
  await page.getByLabel("自动避让阈值").fill("-45");
  await page.getByLabel("自动避让比率").fill("8");
  await page.getByLabel("自动避让最大衰减").fill("12");
  await page.getByRole("button", { name: "保存自动避让" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  let state = await workspace(page, pid);
  const musicClip = state.timeline.tracks.find((t: any) => t.role === "music").clips[0];
  expect(musicClip.effects.find((e: any) => e.registry_id === "ducking").params)
    .toMatchObject({ enabled: true, threshold_db: -45, ratio: 8, amount_db: 12 });
  expect(musicClip.protected_properties).toContain("effects.ducking.enabled");

  // Enable full-mix normalization; UI switches to rendered preview mode.
  await page.getByRole("button", { name: "响度归一化开关" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(5);
  state = await workspace(page, pid);
  expect(state.timeline.audio_master).toEqual({ normalization: "normalize" });
  expect(state.timeline.protected_properties).toContain("audio_master_policy");
  await expect(page.locator(".preview-mode")).toContainText("渲染预览");

  // Low-res preview: must show exact protected scope before minting single-use grant.
  await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  const previewDialog = page.getByRole("dialog", { name: "归一化单次许可范围" });
  await expect(previewDialog).toBeVisible();
  await expect(previewDialog).toContainText(musicClip.id);
  await expect(previewDialog).toContainText("effects.ducking.enabled");
  await expect(previewDialog).toContainText("本次低清预览");
  await previewDialog.getByRole("button", { name: "确认范围并授权本次处理" }).click();
  await expect(page.getByLabel("FFmpeg低清渲染预览")).toBeVisible({ timeout: 90_000 });
  await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_preview")?.status,
    { timeout: 60_000 }).toBe("succeeded");
  state = await workspace(page, pid);
  const previewJob = state.jobs.find((j: any) => j.type === "timeline_preview");
  expect(previewJob.result.normalization.target_met).toBe(true);
  expect(previewJob.result.normalization.mode).toBe("linear_gain");
  expect(previewJob.result.normalization.final_validation.decoded_samples).toBe(96_000);
  const previewUrl = await page.getByLabel("FFmpeg低清渲染预览").getAttribute("src");
  const previewPath = join(mediaDirectory, "du07-r031-preview.mp4");
  writeFileSync(previewPath, await (await page.request.get(previewUrl!)).body());
  assertExactAacPackets(previewPath, 96_000);

  // Formal export needs its own separate purpose grant and emits exact copy AAC.
  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  const exportDialog = page.getByRole("dialog", { name: "归一化单次许可范围" });
  await expect(exportDialog).toBeVisible();
  await expect(exportDialog).toContainText("本次导出");
  await exportDialog.getByRole("button", { name: "确认范围并授权本次处理" }).click();
  await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_export")?.status,
    { timeout: 120_000 }).toBe("succeeded");
  state = await workspace(page, pid);
  const exportJob = state.jobs.find((j: any) => j.type === "timeline_export");
  expect(exportJob.result.normalization.target_met).toBe(true);
  expect(exportJob.result.normalization.mode).toBe("linear_gain");
  expect(exportJob.result.normalization.final_validation.decoded_samples).toBe(96_000);
  expect(state.artifacts).toHaveLength(1);
  const artifact = state.artifacts[0];
  const finalPath = join(mediaDirectory, "du07-r031-final.mp4");
  const finalBytes = await (await page.request.get(artifact.download_url)).body();
  writeFileSync(finalPath, finalBytes);
  expect(createHash("sha256").update(finalBytes).digest("hex")).toBe(artifact.content_hash);
  assertExactAacPackets(finalPath, 96_000);
  const previewProbe = JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-show_streams", "-of", "json", previewPath,
  ], { encoding: "utf8" }));
  const finalProbe = JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-show_streams", "-of", "json", finalPath,
  ], { encoding: "utf8" }));
  expect(previewProbe.streams.find((s: any) => s.codec_type === "video")).toMatchObject({ width: 640, height: 360 });
  expect(finalProbe.streams.find((s: any) => s.codec_type === "video")).toMatchObject({ width: 1280, height: 720 });
  const previewPcm = audioPcm(previewPath), finalPcm = audioPcm(finalPath);
  expect(previewPcm.length).toBe(96_000 * 2);
  expect(finalPcm.length).toBe(96_000 * 2);
  let worst = 0;
  for (let i = 0; i < finalPcm.length; i++) worst = Math.max(worst, Math.abs(finalPcm[i] - previewPcm[i]));
  expect(worst).toBeLessThan(0.00001);
  const metrics = {
    previewPath, finalPath, previewSha: createHash("sha256").update(await (await page.request.get(previewUrl!)).body()).digest("hex"),
    finalSha: artifact.content_hash, previewSamples: previewPcm.length / 2, finalSamples: finalPcm.length / 2,
    previewNormalization: previewJob.result.normalization, finalNormalization: exportJob.result.normalization,
    timeline: state.timeline,
    receipts: state.jobs.filter((j: any) => j.result?.normalization).map((j: any) => ({ type: j.type, auth: j.result.normalization_authorization_id })),
  };
  writeFileSync(join(mediaDirectory, "du07-r031-metrics.json"), JSON.stringify(metrics, null, 2));
  await testInfo.attach("du07-r031-metrics", { body: JSON.stringify(metrics, null, 2), contentType: "application/json" });
  await page.screenshot({ path: join(mediaDirectory, "du07-r031-editor.png"), fullPage: true });
});
