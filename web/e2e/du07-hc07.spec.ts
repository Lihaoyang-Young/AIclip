import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { createProject, registerUser } from "./helpers";

const SAMPLE_RATE = 48_000;
const SECONDS = 12;
const EXPECTED_SAMPLES = SAMPLE_RATE * SECONDS;

function videoFixture(directory: string): string {
  const path = join(directory, "dialogue-video-12s.mp4");
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", `color=c=blue:s=320x180:r=30:d=${SECONDS}`,
    "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", path,
  ], { stdio: "pipe" });
  return path;
}

function highCrestWav(directory: string): string {
  const path = join(directory, "high-crest-music-12s.wav");
  const frames = EXPECTED_SAMPLES;
  const dataBytes = frames * 4;
  const wav = Buffer.alloc(44 + dataBytes);
  wav.write("RIFF", 0); wav.writeUInt32LE(36 + dataBytes, 4); wav.write("WAVE", 8);
  wav.write("fmt ", 12); wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20);
  wav.writeUInt16LE(2, 22); wav.writeUInt32LE(SAMPLE_RATE, 24);
  wav.writeUInt32LE(SAMPLE_RATE * 4, 28); wav.writeUInt16LE(4, 32); wav.writeUInt16LE(16, 34);
  wav.write("data", 36); wav.writeUInt32LE(dataBytes, 40);
  for (let index = 0; index < frames; index++) {
    const t = index / SAMPLE_RATE;
    const phase = t % 2;
    const burst = phase >= 1 && phase < 1.002 ? 1 : 0;
    // Volume=2 in the UI makes the effective mix identical to the audited
    // 0.005/0.8 dynamic vector without changing any normalization target.
    const value = 0.0025 * Math.sin(2 * Math.PI * 440 * t)
      + 0.4 * Math.sin(2 * Math.PI * 11000 * t) * burst;
    const sample = Math.max(-32768, Math.min(32767, Math.round(value * 32767)));
    wav.writeInt16LE(sample, 44 + index * 4);
    wav.writeInt16LE(sample, 46 + index * 4);
  }
  writeFileSync(path, wav);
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

function assertExactAacPackets(path: string): Record<string, unknown> {
  const packets = JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-select_streams", "a:0", "-show_packets",
    "-show_entries", "packet=pts,duration:packet_side_data=skip_samples,discard_padding",
    "-of", "json", path,
  ], { encoding: "utf8" })).packets as Array<Record<string, any>>;
  const dataPackets = Math.ceil(EXPECTED_SAMPLES / 1024);
  const expectedDiscard = dataPackets * 1024 - EXPECTED_SAMPLES;
  expect(packets).toHaveLength(dataPackets + 1);
  expect(Number(packets[0].pts)).toBe(-1024);
  expect(Number(packets[0].duration)).toBe(1024);
  expect(Number((packets[0].side_data_list?.[0] ?? {}).skip_samples ?? 0)).toBe(1024);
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
  expect(presentedEnd).toBe(EXPECTED_SAMPLES);
  return { packetCount: packets.length, firstPts: Number(packets[0].pts), lastPts: Number(last.pts),
    lastDuration, expectedDiscard, presentedEnd };
}

async function expectConsentUsable(page: Page, dialog: Locator, screenshot: string): Promise<void> {
  await expect(dialog).toBeVisible();
  // Measure the product's own post-scope reveal; the test must not scroll on
  // the user's behalf before checking the dialog bounds.
  await expect(dialog.getByRole("button", { name: /确认/ })).toBeEnabled();
  await expect(dialog).toHaveCSS("color", "rgb(30, 41, 59)");
  const box = await dialog.boundingBox();
  const viewport = page.viewportSize()!;
  expect(box).not.toBeNull();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(viewport.width + 1);
  expect(box!.y).toBeGreaterThanOrEqual(0);
  expect(box!.y + box!.height).toBeLessThanOrEqual(viewport.height + 1);
  const horizontal = await dialog.evaluate((element) => ({
    clientWidth: element.clientWidth, scrollWidth: element.scrollWidth,
  }));
  expect(horizontal.scrollWidth).toBeLessThanOrEqual(horizontal.clientWidth + 1);
  const body = dialog.locator(".normalization-consent-body");
  const bodyBox = await body.boundingBox();
  expect.soft(bodyBox!.height, "consent body must retain readable height").toBeGreaterThanOrEqual(96);
  const dynamic = dialog.getByLabel("允许本次动态限幅");
  await dynamic.scrollIntoViewIfNeeded();
  await expect.soft(dynamic, "dynamic checkbox must be reachable inside the consent body").toBeInViewport();
  const actions = dialog.locator(".clip-command-row");
  await expect(actions).toBeInViewport();
  writeFileSync(screenshot.replace(/\.png$/, ".json"), JSON.stringify({
    viewport, dialog: box, body: bodyBox, actions: await actions.boundingBox(),
    dynamic: await dynamic.boundingBox(), horizontal,
  }, null, 2));
  for (const button of await dialog.getByRole("button").all()) {
    await expect(button).toBeInViewport();
    const rect = await button.boundingBox();
    expect(rect!.width).toBeGreaterThanOrEqual(80);
    expect(rect!.height).toBeLessThanOrEqual(80);
    await expect(button).toHaveCSS("writing-mode", "horizontal-tb");
  }
  await page.screenshot({ path: screenshot });
}

async function expectFailureLayoutUsable(page: Page, rendered: Locator, metricsPath: string): Promise<void> {
  const configure = rendered.getByRole("button", { name: "配置本次归一化许可" });
  const status = rendered.getByRole("status");
  const message = rendered.locator(".rendered-preview-feedback p").last();
  await expect(configure).toBeVisible();
  await expect(message).toBeVisible();
  await configure.scrollIntoViewIfNeeded();
  const boxes = {
    status: await status.boundingBox(),
    message: await message.boundingBox(),
    configure: await configure.boundingBox(),
  };
  writeFileSync(metricsPath, JSON.stringify({ viewport: page.viewportSize(), boxes }, null, 2));
  expect.soft(boxes.status!.width, "failed status must not collapse to a vertical strip").toBeGreaterThanOrEqual(200);
  expect.soft(boxes.configure!.width, "reconfiguration action must not collapse to a vertical strip").toBeGreaterThanOrEqual(200);
  expect.soft(boxes.configure!.height).toBeLessThanOrEqual(80);
  expect.soft(boxes.message!.width, "failure details must retain usable width").toBeGreaterThanOrEqual(200);
  const overlaps = (left: { x: number; y: number; width: number; height: number },
    right: { x: number; y: number; width: number; height: number }) =>
    left.x < right.x + right.width && right.x < left.x + left.width
    && left.y < right.y + right.height && right.y < left.y + left.height;
  expect.soft(overlaps(boxes.message!, boxes.configure!), "failure details must not overlap reconfiguration").toBe(false);
  expect.soft(overlaps(boxes.status!, boxes.configure!), "failed status must not overlap reconfiguration").toBe(false);
  await expect(configure).toBeInViewport();
  await expect(configure).toHaveCSS("writing-mode", "horizontal-tb");
}

test("DU07 HC07 failure retry + wide/narrow consent + dynamic 12s media + old artifact safety", async ({ page }, testInfo) => {
  test.setTimeout(420_000);
  await page.setViewportSize({ width: 1440, height: 700 });
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du07-hc07-e2e-"));
  const mediaDirectory = process.env.AICLIP_DU07_E2E_MEDIA_DIR ?? join(directory, "media");
  mkdirSync(mediaDirectory, { recursive: true });
  const video = videoFixture(directory);
  const music = highCrestWav(directory);
  await registerUser(page, `du07hc07-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "DU07 HC07 动态归一化复验", "assets");
  const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(video);
  await expect(page.getByRole("button", { name: /dialogue-video-12s\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("上传配乐/音频", { exact: true }).setInputFiles(music);
  await expect(page.getByRole("button", { name: /high-crest-music-12s\.wav/ })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  for (const [label, revision] of [["dialogue-video-12s.mp4（视频）", 2], ["high-crest-music-12s.wav（音频）", 3]] as const) {
    await page.getByLabel("选择素材").selectOption({ label });
    await page.getByRole("button", { name: "加入时间轴" }).click();
    await expect(page.locator(".timeline-toolbar")).toContainText(`Timeline revision ${revision}`);
  }
  await page.getByRole("button", { name: /音乐 M1 high-crest-music-12s\.wav/ }).click();
  await page.getByLabel("音量（0–4）").fill("2");
  await page.getByRole("button", { name: "保存声音" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  await page.getByLabel("自动避让开关").check();
  await page.getByRole("button", { name: "保存自动避让" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(5);
  const musicClip = (await workspace(page, pid)).timeline.tracks.find((t: any) => t.role === "music").clips[0];
  await page.getByRole("button", { name: "响度归一化开关" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(6);

  // Reproduce the intentional linear-only denial and measure every reported
  // failure-layout viewport before attempting a direct, no-reload retry.
  await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  let dialog = page.getByRole("dialog", { name: "归一化单次许可范围" });
  await expect(dialog).toBeVisible();
  await dialog.locator(".clip-command-row").getByRole("button", { name: /确认/ }).click();
  await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_preview")?.status,
    { timeout: 120_000 }).toBe("failed");
  let state = await workspace(page, pid);
  const deniedPreview = state.jobs.find((j: any) => j.type === "timeline_preview");
  expect(deniedPreview.error_code).toBe("normalization_dynamic_authorization_required");
  const deniedPreviewId = deniedPreview.job_id as string;
  const rendered = page.locator(".rendered-preview");
  for (const [name, width, height] of [["wide-1440", 1440, 700], ["wide-1100", 1100, 700], ["narrow-360", 360, 640]] as const) {
    await page.setViewportSize({ width, height });
    await expectFailureLayoutUsable(page, rendered, join(mediaDirectory, `du07-hc07-failure-layout-${name}.json`));
    await page.screenshot({ path: join(mediaDirectory, `du07-hc07-failed-${name}.png`) });
  }

  // HC07 specifically requires the primary render action to recover directly;
  // do not use the separate configure shortcut or reload the page here.
  await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  dialog = page.getByRole("dialog", { name: "归一化单次许可范围" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button", { name: /确认/ })).toBeEnabled();
  await dialog.getByLabel("允许本次动态限幅").check();
  await expect(dialog).toContainText(musicClip.id);
  await expect(dialog).toContainText("volume");
  await expect(dialog).toContainText("effects.ducking.enabled");
  await expect(dialog.getByRole("button", { name: "确认范围并授权本次处理" })).toBeEnabled();
  await expectConsentUsable(page, dialog, join(mediaDirectory, "du07-hc07-preview-consent-narrow.png"));
  const protectedScope = dialog.getByRole("alert").filter({ hasText: "受保护音频片段" });
  await protectedScope.scrollIntoViewIfNeeded();
  await expect(protectedScope).toBeInViewport();
  await expect(dialog.getByRole("button", { name: "确认范围并授权本次处理" })).toBeInViewport();
  await page.screenshot({ path: join(mediaDirectory, "du07-hc07-preview-protected-scope-narrow.png") });
  await dialog.getByRole("button", { name: "确认范围并授权本次处理" }).click();
  await expect.poll(async () => (await workspace(page, pid)).jobs
    .find((j: any) => j.type === "timeline_preview" && j.job_id !== deniedPreviewId)?.status, { timeout: 120_000 })
    .toMatch(/^(succeeded|failed|cancelled|interrupted)$/);
  state = await workspace(page, pid);
  const previewJob = state.jobs.find((j: any) => j.type === "timeline_preview" && j.job_id !== deniedPreviewId);
  expect(previewJob.status).toBe("succeeded");
  await expect(page.getByLabel("FFmpeg低清渲染预览")).toBeVisible({ timeout: 5_000 });
  expect(previewJob.result.normalization.mode).toBe("bounded_dynamic_crest");
  expect(previewJob.result.normalization.final_validation.decoded_samples).toBe(EXPECTED_SAMPLES);
  expect(previewJob.result.normalization.final_validation.presented_end_samples).toBe(EXPECTED_SAMPLES);
  expect([512, 1024]).toContain(previewJob.result.normalization.final_validation.last_packet_duration);
  const previewArtifact = state.preview_artifacts.find((a: any) => a.job_id === previewJob.job_id);
  const previewPath = join(mediaDirectory, "du07-hc07-dynamic-preview.mp4");
  writeFileSync(previewPath, await (await page.request.get(previewArtifact.download_url)).body());
  const previewPackets = assertExactAacPackets(previewPath);

  // Export is a separate purpose and cannot reuse the preview grant. Exercise
  // the exact wide-window dimensions from HC07 before the narrow layout.
  await page.setViewportSize({ width: 1440, height: 700 });
  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  dialog = page.getByRole("dialog", { name: "归一化单次许可范围" });
  await expect(dialog).toContainText("本次导出");
  await expectConsentUsable(page, dialog, join(mediaDirectory, "du07-hc07-export-consent-wide-1440.png"));
  await page.setViewportSize({ width: 1100, height: 700 });
  await expectConsentUsable(page, dialog, join(mediaDirectory, "du07-hc07-export-consent-wide-1100.png"));
  await page.setViewportSize({ width: 360, height: 640 });
  await dialog.getByLabel("允许本次动态限幅").check();
  await expect(dialog.getByRole("button", { name: "确认范围并授权本次处理" })).toBeEnabled();
  await expectConsentUsable(page, dialog, join(mediaDirectory, "du07-hc07-export-consent-narrow.png"));
  await dialog.getByRole("button", { name: "确认范围并授权本次处理" }).click();
  await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_export")?.status,
    { timeout: 120_000 }).toMatch(/^(succeeded|failed|cancelled|interrupted)$/);
  state = await workspace(page, pid);
  const exportJob = state.jobs.find((j: any) => j.type === "timeline_export");
  expect(exportJob.status).toBe("succeeded");
  expect(exportJob.result.normalization.mode).toBe("bounded_dynamic_crest");
  expect(exportJob.result.normalization.final_validation.decoded_samples).toBe(EXPECTED_SAMPLES);
  expect(exportJob.result.normalization.final_validation.presented_end_samples).toBe(EXPECTED_SAMPLES);
  expect(exportJob.result.normalization_authorization_id)
    .not.toBe(previewJob.result.normalization_authorization_id);
  const artifact = state.artifacts.find((a: any) => a.job_id === exportJob.job_id);
  const finalPath = join(mediaDirectory, "du07-hc07-dynamic-final.mp4");
  writeFileSync(finalPath, await (await page.request.get(artifact.download_url)).body());
  const finalPackets = assertExactAacPackets(finalPath);
  const previewPcm = audioPcm(previewPath), finalPcm = audioPcm(finalPath);
  expect(previewPcm.length).toBe(EXPECTED_SAMPLES * 2);
  expect(finalPcm.length).toBe(EXPECTED_SAMPLES * 2);
  let worst = 0;
  for (let index = 0; index < finalPcm.length; index++) {
    worst = Math.max(worst, Math.abs(finalPcm[index] - previewPcm[index]));
  }
  expect(worst).toBeLessThan(0.00001);

  // A later linear-only export is intentionally denied. The prior successful
  // artifact must remain current, downloadable by API, and visible in delivery.
  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  dialog = page.getByRole("dialog", { name: "归一化单次许可范围" });
  await expect(dialog).toBeVisible();
  await dialog.locator(".clip-command-row").getByRole("button", { name: /确认/ }).click();
  await expect.poll(async () => (await workspace(page, pid)).jobs
    .find((j: any) => j.type === "timeline_export" && j.job_id !== exportJob.job_id)?.status,
  { timeout: 120_000 }).toBe("failed");
  state = await workspace(page, pid);
  const failedExport = state.jobs.find((j: any) => j.type === "timeline_export" && j.job_id !== exportJob.job_id);
  expect(failedExport.error_code).toBe("normalization_dynamic_authorization_required");
  expect(state.last_success_artifact_id).toBe(artifact.artifact_id);
  const preservedDownload = await page.request.get(artifact.download_url);
  expect(preservedDownload.status()).toBe(200);
  expect((await preservedDownload.body()).equals(readFileSync(finalPath))).toBe(true);
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /成片交付/ }).click();
  const oldArtifactLink = page.getByRole("link", { name: /下载 MP4/ });
  await expect(oldArtifactLink).toBeVisible();
  await expect(oldArtifactLink).toHaveAttribute("href", artifact.download_url);
  const deliveryDownload = await page.request.get((await oldArtifactLink.getAttribute("href"))!);
  expect(deliveryDownload.status()).toBe(200);
  expect((await deliveryDownload.body()).equals(readFileSync(finalPath))).toBe(true);
  const artifactSafety = {
    successfulJobId: exportJob.job_id, failedJobId: failedExport.job_id,
    artifactId: artifact.artifact_id, lastSuccessArtifactId: state.last_success_artifact_id,
    preservedBytes: readFileSync(finalPath).length, apiDownloadStatus: preservedDownload.status(),
    deliveryDownloadStatus: deliveryDownload.status(), byteIdentical: true,
  };
  writeFileSync(join(mediaDirectory, "du07-hc07-old-artifact-safety.json"), JSON.stringify(artifactSafety, null, 2));

  const metrics = {
    ffmpeg: execFileSync("ffmpeg", ["-version"], { encoding: "utf8" }).split("\n")[0],
    previewPath, finalPath, previewPackets, finalPackets, expectedSamples: EXPECTED_SAMPLES,
    previewSamples: previewPcm.length / 2, finalSamples: finalPcm.length / 2, maxPcmDifference: worst,
    previewValidation: previewJob.result.normalization.final_validation,
    finalValidation: exportJob.result.normalization.final_validation,
    previewAuthorization: previewJob.result.normalization_authorization_id,
    exportAuthorization: exportJob.result.normalization_authorization_id,
  };
  writeFileSync(join(mediaDirectory, "du07-hc07-metrics.json"), JSON.stringify(metrics, null, 2));
  await testInfo.attach("du07-hc07-metrics", { body: JSON.stringify(metrics, null, 2), contentType: "application/json" });
});
