import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { createProject, registerUser } from "./helpers";

function mediaFixture(color: string, frequency: number, directory: string): string {
  const path = join(directory, `${color}-3s.mp4`);
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", `color=c=${color}:s=320x180:r=30:d=3`,
    "-f", "lavfi", "-i",
    `aevalsrc=0.5*sin(2*PI*${frequency}*t)|0.5*sin(2*PI*${frequency}*t):s=48000:d=3:c=stereo`,
    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", "-b:a", "192k", path,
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
    "-v", "error", "-i", path, "-vn", "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
  ], { maxBuffer: 64 * 1024 * 1024 });
  const view = new Float32Array(raw.buffer, raw.byteOffset, Math.floor(raw.byteLength / 4));
  return new Float32Array(view);
}

function rms(pcm: Float32Array, startS: number, endS: number): number {
  const begin = Math.round(startS * 48000) * 2;
  const end = Math.min(pcm.length, Math.round(endS * 48000) * 2);
  if (end <= begin) return 0;
  let sum = 0;
  for (let i = begin; i < end; i++) sum += pcm[i] * pcm[i];
  return Math.sqrt(sum / (end - begin));
}

function maxDifferent(left: Float32Array, right: Float32Array): number {
  if (left.length !== right.length) return Number.POSITIVE_INFINITY;
  let worst = 0;
  for (let i = 0; i < left.length; i++) worst = Math.max(worst, Math.abs(left[i] - right[i]));
  return worst;
}

function assertExactAacPackets(path: string, expectedSamples: number): Record<string, unknown> {
  const packets = JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-select_streams", "a:0", "-show_packets",
    "-show_entries", "packet=pts,duration:packet_side_data=skip_samples,discard_padding",
    "-of", "json", path,
  ], { encoding: "utf8" })).packets as Array<Record<string, any>>;
  const dataPackets = Math.ceil(expectedSamples / 1024);
  expect(packets).toHaveLength(dataPackets + 1);
  expect(Number(packets[0].pts)).toBe(-1024);
  expect(Number(packets[0].duration)).toBe(1024);
  const firstSide = packets[0].side_data_list?.[0] ?? {};
  expect(Number(firstSide.skip_samples ?? 0)).toBe(1024);
  expect(Number(firstSide.discard_padding ?? 0)).toBe(0);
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
  return { expectedSamples, dataPackets, packetCount: packets.length,
    firstPts: Number(packets[0].pts), lastPts: Number(last.pts), lastDuration, presentedEnd, expectedDiscard };
}

test("DU07 GUI audio fades + L/J-cut + crossfade real preview/export/undo", async ({ page }, testInfo) => {
  test.setTimeout(300_000);
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du07-e2e-"));
  const mediaDirectory = process.env.AICLIP_DU07_E2E_MEDIA_DIR ?? join(directory, "media");
  mkdirSync(mediaDirectory, { recursive: true });
  const red = mediaFixture("red", 440, directory);
  const blue = mediaFixture("blue", 880, directory);
  await registerUser(page, `du07-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "DU07 音频衔接真实切片", "assets");
  const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  for (const media of [red, blue]) {
    await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(media);
    await expect(page.getByRole("button", { name: new RegExp(media === red ? "red-3s\\.mp4" : "blue-3s\\.mp4") }))
      .toBeVisible({ timeout: 30_000 });
  }
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  for (const [color, revision] of [["red-3s", 2], ["blue-3s", 3]] as const) {
    await page.getByLabel("选择素材").selectOption({ label: `${color}.mp4（视频）` });
    await page.getByRole("button", { name: "加入时间轴" }).click();
    await expect(page.locator(".timeline-toolbar")).toContainText(`Timeline revision ${revision}`);
  }
  // Trim red linked to 2s, move blue linked to 2s: pictures/audio share 0-2 / 2-5.
  await page.getByRole("button", { name: /视频 V1 red-3s\.mp4 0\.000秒/ }).click();
  await page.getByLabel("到（秒）", { exact: true }).fill("2");
  await page.getByRole("button", { name: "保存裁切" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  await page.getByRole("button", { name: /视频 V1 blue-3s\.mp4 3\.000秒/ }).click();
  await page.getByLabel("成片位置（秒）", { exact: true }).fill("2");
  await page.getByRole("button", { name: "保存位置" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(5);
  // Subtitle starts at second picture; audio edits below must not move it.
  await page.getByLabel("新字幕", { exact: true }).fill("第二镜头字幕");
  await page.getByLabel("新字幕开始秒").fill("2");
  await page.getByLabel("新字幕结束秒").fill("4");
  await page.getByRole("button", { name: "添加字幕", exact: true }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(6);
  const beforeAudio = await workspace(page, pid);
  const videoTimesBefore = beforeAudio.timeline.tracks.find((t: any) => t.kind === "video").clips
    .map((c: any) => [c.id, c.timeline_start, c.duration_us]);
  const subtitleBefore = beforeAudio.timeline.tracks.find((t: any) => t.kind === "subtitle").clips;

  // L-cut: extend red original audio tail to source 2.5s with current-only trim.
  await page.getByRole("button", { name: /原声 A1 red-3s\.mp4 0\.000秒/ }).click();
  await page.getByLabel("联动规则").selectOption("current");
  await page.getByLabel("到（秒）", { exact: true }).fill("2.5");
  await page.getByRole("button", { name: "保存裁切" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(7);
  let state = await workspace(page, pid);
  let originals = state.timeline.tracks.find((t: any) => t.role === "original").clips;
  let redAudio = originals.find((c: any) => c.id === originals.find((x: any) => x.timeline_start === 0).id);
  expect([redAudio.timeline_start, redAudio.duration_us, redAudio.source_out]).toEqual([0, 2_500_000, 2_500_000]);

  // J-cut: move blue original audio 0.5s before blue picture with current-only move.
  await page.getByRole("button", { name: /原声 A1 blue-3s\.mp4 2\.000秒/ }).click();
  await page.getByLabel("联动规则").selectOption("current");
  await page.getByLabel("成片位置（秒）", { exact: true }).fill("1.5");
  await page.getByRole("button", { name: "保存位置" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(8);
  state = await workspace(page, pid);
  originals = state.timeline.tracks.find((t: any) => t.role === "original").clips;
  redAudio = originals.find((c: any) => c.timeline_start === 0);
  const blueAudio = originals.find((c: any) => c.timeline_start === 1_500_000);
  // Blue source range stays 3s; only its timeline start moved to 1.5s.
  expect([blueAudio.timeline_start, blueAudio.duration_us, blueAudio.source_out])
    .toEqual([1_500_000, 3_000_000, 3_000_000]);

  // Explicit audio fade-in GUI control on red (keeps crossfade-added fade-out on next save separately).
  await page.getByRole("button", { name: /原声 A1 red-3s\.mp4 0\.000秒/ }).click();
  await page.getByLabel("音频淡入（秒）").fill("0.25");
  await page.getByLabel("音频淡出（秒）").fill("0");
  await page.getByRole("button", { name: "保存音频淡入淡出" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(9);
  state = await workspace(page, pid);
  redAudio = state.timeline.tracks.find((t: any) => t.role === "original").clips.find((c: any) => c.timeline_start === 0);
  expect(redAudio.effects.find((e: any) => e.registry_id === "fade_in").params)
    .toEqual({ start_us: 0, duration_us: 250_000 });
  expect(redAudio.protected_properties).toContain("effects.fade_in.duration_us");

  // Existing overlap is 2.5 - 1.5 = 1s; crossfade GUI creates complementary fades in one batch.
  await page.getByLabel("交叉淡化（秒）").fill("1");
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "与下一段交叉淡化" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(10);
  state = await workspace(page, pid);
  originals = state.timeline.tracks.find((t: any) => t.role === "original").clips;
  redAudio = originals.find((c: any) => c.timeline_start === 0);
  const blueAudioAfter = originals.find((c: any) => c.timeline_start === 1_500_000);
  expect(redAudio.effects.find((e: any) => e.registry_id === "fade_out").params)
    .toEqual({ start_us: 1_500_000, duration_us: 1_000_000 });
  expect(blueAudioAfter.effects.find((e: any) => e.registry_id === "fade_in").params)
    .toEqual({ start_us: 0, duration_us: 1_000_000 });
  const videoTimesAfter = state.timeline.tracks.find((t: any) => t.kind === "video").clips
    .map((c: any) => [c.id, c.timeline_start, c.duration_us]);
  expect(videoTimesAfter).toEqual(videoTimesBefore);
  expect(state.timeline.tracks.find((t: any) => t.kind === "subtitle").clips).toEqual(subtitleBefore);
  await expect(page.locator(".preview-mode")).toContainText("渲染预览");
  await page.screenshot({ path: join(mediaDirectory, "du07-editor.png"), fullPage: true });

  // Real low-resolution preview uses the same FFmpeg audio fade/mix path.
  await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  await expect(page.getByLabel("FFmpeg低清渲染预览")).toBeVisible({ timeout: 60_000 });
  state = await workspace(page, pid);
  const previewJob = state.jobs.find((j: any) => j.type === "timeline_preview");
  expect(previewJob.status).toBe("succeeded");
  const previewUrl = await page.getByLabel("FFmpeg低清渲染预览").getAttribute("src");
  const previewPath = join(mediaDirectory, "du07-preview.mp4");
  const previewBytes = await (await page.request.get(previewUrl!)).body();
  writeFileSync(previewPath, previewBytes);
  const previewProbe = JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", previewPath,
  ], { encoding: "utf8" }));
  expect(previewProbe.streams.find((s: any) => s.codec_type === "video")).toMatchObject({
    codec_name: "h264", pix_fmt: "yuv420p", width: 640, height: 360,
  });
  expect(previewProbe.streams.find((s: any) => s.codec_type === "audio")).toMatchObject({
    codec_name: "aac", sample_rate: "48000", channels: 2, initial_padding: 1024,
  });
  expect(Number(previewProbe.streams.find((s: any) => s.codec_type === "audio").duration_ts)).toBe(240000);
  const previewPackets = assertExactAacPackets(previewPath, 240000);
  expect(state.artifacts).toHaveLength(0);

  // Formal export real artifact, hash verified.
  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_export")?.status,
    { timeout: 60_000 }).toBe("succeeded");
  state = await workspace(page, pid);
  const artifact = state.artifacts[0];
  const finalPath = join(mediaDirectory, "du07-final.mp4");
  const finalBytes = await (await page.request.get(artifact.download_url)).body();
  writeFileSync(finalPath, finalBytes);
  expect(createHash("sha256").update(finalBytes).digest("hex")).toBe(artifact.content_hash);
  const finalProbe = JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", finalPath,
  ], { encoding: "utf8" }));
  expect(finalProbe.streams.find((s: any) => s.codec_type === "video")).toMatchObject({
    codec_name: "h264", pix_fmt: "yuv420p", width: 1280, height: 720,
  });
  expect(finalProbe.streams.find((s: any) => s.codec_type === "audio")).toMatchObject({
    codec_name: "aac", sample_rate: "48000", channels: 2, initial_padding: 1024,
  });
  expect(Number(finalProbe.streams.find((s: any) => s.codec_type === "audio").duration_ts)).toBe(240000);
  const finalPackets = assertExactAacPackets(finalPath, 240000);
  execFileSync("ffmpeg", ["-v", "error", "-xerror", "-i", finalPath, "-f", "null", "-"], { stdio: "pipe" });
  const previewPcm = audioPcm(previewPath), finalPcm = audioPcm(finalPath);
  expect(previewPcm.length).toBe(240000 * 2);
  expect(finalPcm.length).toBe(240000 * 2);
  const previewRms = { start: rms(previewPcm, 0, 0.04), middle: rms(previewPcm, 0.8, 1.2), end: rms(previewPcm, 4.8, 5) };
  const finalRms = { start: rms(finalPcm, 0, 0.04), middle: rms(finalPcm, 0.8, 1.2), end: rms(finalPcm, 4.8, 5) };
  expect(finalRms.start).toBeLessThan(finalRms.middle * 0.35);
  expect(finalRms.end).toBeLessThan(finalRms.middle * 0.1);
  expect(Math.abs(finalRms.middle - previewRms.middle)).toBeLessThan(0.005);
  expect(maxDifferent(previewPcm, finalPcm)).toBeLessThan(0.00001);
  const metrics = { previewPath, finalPath, previewSha: createHash("sha256").update(previewBytes).digest("hex"),
    finalSha: artifact.content_hash, previewProbe, finalProbe, previewRms, finalRms,
    previewPcmSamples: previewPcm.length / 2, finalPcmSamples: finalPcm.length / 2,
    previewPackets, finalPackets, timeline: state.timeline };
  writeFileSync(join(mediaDirectory, "du07-audio-metrics.json"), JSON.stringify(metrics, null, 2));
  await testInfo.attach("du07-audio-metrics", { body: JSON.stringify(metrics, null, 2), contentType: "application/json" });

  // Undo the final crossfade batch only; J/L positions and explicit fade-in remain, old artifact downloadable.
  await page.getByRole("button", { name: "撤销", exact: true }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(11);
  state = await workspace(page, pid);
  originals = state.timeline.tracks.find((t: any) => t.role === "original").clips;
  expect(originals.map((c: any) => c.timeline_start).sort()).toEqual([0, 1_500_000]);
  redAudio = originals.find((c: any) => c.timeline_start === 0);
  expect(redAudio.effects.some((e: any) => e.registry_id === "fade_out")).toBe(false);
  expect(redAudio.effects.some((e: any) => e.registry_id === "fade_in")).toBe(true);
  expect((await page.request.get(artifact.download_url)).status()).toBe(200);
});
