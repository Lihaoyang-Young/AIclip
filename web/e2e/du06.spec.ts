import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { createProject, registerUser } from "./helpers";
import { PROVIDER_ORIGIN } from "./server";

function mediaFixture(color: string, seconds: number, directory: string): string {
  const path = join(directory, `${color}.mp4`);
  execFileSync("ffmpeg", ["-nostdin", "-v", "error", "-xerror", "-y", "-f", "lavfi", "-i",
    `color=c=${color}:s=320x180:r=30:d=${seconds}`, "-f", "lavfi", "-i",
    `sine=frequency=${color === "red" ? 440 : 880}:sample_rate=48000:duration=${seconds}`,
    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", path], { stdio: "pipe" });
  return path;
}
async function workspace(page: Page, pid: string): Promise<any> {
  const response = await page.request.get(`/api/projects/${pid}/workspace`);
  expect(response.status()).toBe(200);
  return response.json();
}
async function seek(page: Page, microseconds: number) {
  await page.getByLabel("时间轴播放位置").evaluate((element, value) => {
    const input = element as HTMLInputElement;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, String(value));
    input.dispatchEvent(new Event("input", { bubbles: true }));
  }, microseconds);
}
function pixel(path: string, seconds: number): number[] {
  return [...execFileSync("ffmpeg", ["-v", "error", "-ss", String(seconds), "-i", path,
    "-frames:v", "1", "-vf", "crop=2:2:300:200,scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])];
}

test("DU06 GUI transition preflight + loopback Agent curves + real low-res preview/export + one undo", async ({ page }, testInfo) => {
  test.setTimeout(300_000);
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du06-e2e-"));
  const red = mediaFixture("red", 5, directory), blue = mediaFixture("blue", 6, directory);
  await registerUser(page, `du06-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "DU06 交叉溶解与推近", "assets");
  const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  for (const media of [red, blue]) {
    await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(media);
    await expect(page.getByRole("button", { name: new RegExp(media === red ? "red\\.mp4" : "blue\\.mp4") })).toBeVisible({ timeout: 30_000 });
  }
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  for (const color of ["red", "blue"]) {
    await page.getByLabel("选择素材").selectOption({ label: `${color}.mp4（视频）` });
    await page.getByRole("button", { name: "加入时间轴" }).click();
    await expect(page.locator(".timeline-toolbar")).toContainText(`Timeline revision ${color === "red" ? 2 : 3}`);
  }
  await page.getByRole("button", { name: /视频 V1 red\.mp4 0\.000秒/ }).click();
  await page.getByText("画面效果与关键帧", { exact: true }).click();
  await expect(page.getByLabel("效果缩放")).toBeVisible();
  await page.getByLabel("转场", { exact: true }).selectOption("cross_dissolve");
  await page.getByLabel("转场时长秒", { exact: true }).fill("1");
  await page.getByRole("button", { name: "预检转场与时间变化" }).click();
  const preflight = page.getByRole("region", { name: "提交前效果变化" });
  await expect(preflight).toContainText("11.000s → 10.000s");
  await expect(preflight).toContainText("独立音频/字幕保持原位");
  expect((await workspace(page, pid)).timeline.revision).toBe(3);
  await page.getByRole("button", { name: "应用已预检效果" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  await expect(page.getByRole("button", { name: /视频 V1 blue\.mp4 4\.000秒/ })).toBeVisible();
  const assistant = page.getByRole("complementary", { name: "AI 剪辑助手" });
  await assistant.getByLabel("告诉 AI 想怎么改").fill("E2E_DU06_EFFECTS 给当前镜头推近和透明度变化");
  await assistant.getByRole("button", { name: "发送给 AI" }).click();
  // Manual transition protection also covers opacity represented as a curve.
  // Do not bypass that policy or wait for an unauthorized revision advance.
  await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "agent_edit")?.status,
    { timeout: 25_000 }).toBe("waiting_approval");
  const pending = await workspace(page, pid);
  const proposal = pending.jobs.find((j: any) => j.type === "agent_edit");
  expect(pending.timeline.revision).toBe(4);
  const protectedClip = pending.timeline.tracks.find((t: any) => t.kind === "video").clips.find((c: any) => c.timeline_start === 0);
  expect(proposal.result.conflicts.map((c: any) => ({ clip_id: c.clip_id, property: c.property }))).toEqual([
    { clip_id: protectedClip.id, property: "visual_opacity_policy" },
  ]);
  await expect(assistant.getByRole("checkbox")).toHaveCount(1);
  await expect(assistant.getByRole("checkbox")).toBeChecked();
  await assistant.getByRole("button", { name: "允许本次覆盖" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision, { timeout: 25_000 }).toBe(5);
  let state = await workspace(page, pid);
  const agent = state.jobs.find((j: any) => j.type === "agent_edit");
  expect(agent.status).toBe("succeeded");
  expect(agent.result.authorization_ids).toHaveLength(1);
  const authorizationResponse = await page.request.get(`/api/projects/${pid}/authorizations`);
  expect(authorizationResponse.status()).toBe(200);
  const authorization = (await authorizationResponse.json()).authorizations;
  expect(authorization).toHaveLength(1);
  expect(authorization[0]).toMatchObject({
    clip_id: protectedClip.id, property: "visual_opacity_policy", status: "consumed", consumed_revision: 5,
  });
  const first = state.timeline.tracks.find((t: any) => t.kind === "video").clips.find((c: any) => c.timeline_start === 0);
  expect(first.effects[0].keyframes).toHaveLength(6);
  await expect(page.locator(".preview-revision")).toContainText("近似预览（关键帧）");
  const provider = await (await page.request.get(`${PROVIDER_ORIGIN}/requests`)).json();
  expect(provider.requests.at(-1).messages[1].content).toContain('"version":"du08.1"');
  await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  await expect(page.getByLabel("FFmpeg低清渲染预览")).toBeVisible({ timeout: 60_000 });
  state = await workspace(page, pid);
  const preview = state.jobs.find((j: any) => j.type === "timeline_preview");
  expect(preview.status).toBe("succeeded");
  expect(state.effect_registry.version).toBe("du08.1");
  expect(state.preview_artifacts.map((a: any) => a.artifact_id)).toContain(preview.result.artifact_id);
  expect(preview.result.config).toMatchObject({ width: 640, height: 360 });
  expect(state.artifacts).toHaveLength(0);
  const previewUrl = await page.getByLabel("FFmpeg低清渲染预览").getAttribute("src");
  const previewFile = join(directory, "preview.mp4");
  writeFileSync(previewFile, await (await page.request.get(previewUrl!)).body());
  const lowProbe = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-count_frames", "-show_streams", "-of", "json", previewFile], { encoding: "utf8" }));
  expect(lowProbe.streams.find((stream: any) => stream.codec_type === "video")).toMatchObject({ width: 640, height: 360, nb_read_frames: "300" });
  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_export")?.status,
    { timeout: 60_000 }).toBe("succeeded");
  state = await workspace(page, pid);
  const artifact = state.artifacts[0];
  const output = join(directory, "final.mp4");
  const bytes = await (await page.request.get(artifact.download_url)).body();
  writeFileSync(output, bytes);
  expect(createHash("sha256").update(bytes).digest("hex")).toBe(artifact.content_hash);
  const probe = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", output], { encoding: "utf8" }));
  expect(probe.streams.find((stream: any) => stream.codec_type === "video")).toMatchObject({ codec_name: "h264", pix_fmt: "yuv420p", width: 1280, height: 720, nb_read_frames: "300" });
  expect(Number(probe.format.duration)).toBeCloseTo(10, 1);
  execFileSync("ffmpeg", ["-v", "error", "-xerror", "-i", output, "-f", "null", "-"], { stdio: "pipe" });
  const samples = [0, 1.25, 2.5].map((time) => ({ time, rgb: pixel(output, time), expected: 253 * (time === 0 ? 0.2 : time === 1.25 ? 0.4 : 0.6) }));
  for (const sample of samples) expect(Math.abs(sample.rgb[0] - sample.expected)).toBeLessThanOrEqual(12);
  await testInfo.attach("du06-ir", { body: JSON.stringify(state.timeline, null, 2), contentType: "application/json" });
  await testInfo.attach("du06-media-metrics", { body: JSON.stringify({ probe, samples, lowProbe, sha256: artifact.content_hash }), contentType: "application/json" });
  await page.screenshot({ path: testInfo.outputPath("du06-effects.png"), fullPage: true });
  await page.getByRole("button", { name: "撤销", exact: true }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(6);
  state = await workspace(page, pid);
  expect(state.timeline.transitions).toHaveLength(1); // GUI transition remains
  expect(state.timeline.tracks.find((t: any) => t.kind === "video").clips.find((c: any) => c.timeline_start === 0).effects).toEqual([]);
  expect((await page.request.get(artifact.download_url)).status()).toBe(200);
  await expect(page.getByLabel("FFmpeg低清渲染预览")).toHaveCount(0); // stale preview cannot persist after undo
  // Remove the GUI transition, then have the same loopback Agent command
  // service create both endpoints + curves in one batch from visible chips.
  await page.getByRole("button", { name: "撤销", exact: true }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(7);
  await page.getByRole("button", { name: /视频 V1 red\.mp4 0\.000秒/ }).click();
  await assistant.getByRole("button", { name: "附加下一镜上下文（两镜头转场）" }).click();
  await expect(assistant.getByText(/下一镜 blue\.mp4/)).toBeVisible();
  await assistant.getByLabel("告诉 AI 想怎么改").fill("E2E_DU06_EFFECTS WITH_TRANSITION 两镜交叉溶解与推近透明度");
  await assistant.getByRole("button", { name: "发送给 AI" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision, { timeout: 25_000 }).toBe(8);
  state = await workspace(page, pid);
  expect(state.timeline.duration_us).toBe(10_000_000);
  expect(state.timeline.transitions[0].type).toBe("cross_dissolve");
  // The API poll can see the commit before the editor's independent workspace
  // poll. Exercise undo from the visibly updated UI, not a stale r7 control.
  await expect(page.locator(".timeline-toolbar")).toContainText("Timeline revision 8");
  await expect(assistant.getByRole("region", { name: "AI 任务状态" })).toContainText("revision 8");
  await page.getByRole("button", { name: "撤销", exact: true }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(9);
  state = await workspace(page, pid);
  expect(state.timeline.duration_us).toBe(11_000_000);
  expect(state.timeline.transitions).toEqual([]);
  expect(state.timeline.tracks.find((t: any) => t.kind === "video").clips.every((c: any) => c.effects.length === 0)).toBe(true);
});

test("DU06 fixed browser/FFmpeg opacity vectors and Chinese subtitle timing", async ({ page }, testInfo) => {
  test.setTimeout(180_000);
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du06-samples-"));
  const media = mediaFixture("red", 5, directory);
  await registerUser(page, `du06rgb-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "DU06 预览一致性", "assets");
  const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(media);
  await expect(page.getByRole("button", { name: /red\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  await page.getByLabel("选择素材").selectOption({ label: "red.mp4（视频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await page.getByRole("button", { name: /视频 V1 red\.mp4 0\.000秒/ }).click();
  await page.getByText("画面效果与关键帧", { exact: true }).click();
  await page.getByRole("button", { name: "透明度淡入预设" }).click();
  await expect(page.getByRole("region", { name: "提交前效果变化" })).toBeVisible();
  await page.getByRole("button", { name: "应用已预检效果" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(3);
  await page.getByLabel("新字幕", { exact: true }).fill("中文字幕固定采样");
  await page.getByLabel("新字幕开始秒").fill("1");
  await page.getByLabel("新字幕结束秒").fill("3");
  await page.getByRole("button", { name: "添加字幕", exact: true }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_export")?.status,
    { timeout: 60_000 }).toBe("succeeded");
  const state = await workspace(page, pid), artifact = state.artifacts[0];
  const output = join(directory, "opacity-subtitle.mp4");
  writeFileSync(output, await (await page.request.get(artifact.download_url)).body());
  const vector = [];
  for (const time of [0, 1.25, 2.5, 3.75, 4.9]) {
    await seek(page, Math.round(time * 1e6));
    const video = page.getByLabel("Timeline即时预览", { exact: true });
    await expect.poll(() => video.evaluate((el) => (el as HTMLVideoElement).readyState)).toBeGreaterThanOrEqual(2);
    const u = time <= 2.5 ? time / 2.5 : (time - 2.5) / 2.5;
    const smooth = u * u * (3 - 2 * u);
    const opacity = time <= 2.5 ? 0.5 * smooth : 0.5 + 0.5 * smooth;
    await expect(video).toHaveCSS("opacity", String(opacity));
    const box = await video.boundingBox();
    expect(box).not.toBeNull();
    // Sample a color region away from subtitle and transport. Decode the
    // browser's composited screenshot, not the unstyled <video> pixels.
    const screenshot = await page.screenshot({ clip: {
      x: Math.floor(box!.x + box!.width * 0.3), y: Math.floor(box!.y + box!.height * 0.3),
      width: 2, height: 2,
    } });
    const png = join(directory, `browser-${time}.png`); writeFileSync(png, screenshot);
    const rgb = [...execFileSync("ffmpeg", ["-v", "error", "-i", png, "-vf", "scale=1:1",
      "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])];
    const authoritative = pixel(output, time);
    for (let channel = 0; channel < 3; channel++) expect(Math.abs(rgb[channel] - authoritative[channel])).toBeLessThanOrEqual(12);
    const cue = page.locator(".subtitle-overlay").getByText("中文字幕固定采样");
    if (time >= 1 && time < 3) await expect(cue).toBeVisible(); else await expect(cue).toHaveCount(0);
    // Rendered subtitle is white in the bottom 120px, red-only source cannot
    // produce green/blue white pixels. Keep the same active interval assertion.
    const region = execFileSync("ffmpeg", ["-v", "error", "-ss", String(time), "-i", output, "-frames:v", "1",
      "-vf", "crop=1280:120:0:600", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], { maxBuffer: 2 * 1024 * 1024 });
    let white = 0;
    for (let i = 0; i < region.length; i += 3) if (region[i] > 180 && region[i + 1] > 180 && region[i + 2] > 180) white++;
    if (time >= 1 && time < 3) expect(white).toBeGreaterThan(20); else expect(white).toBe(0);
    vector.push({ time, opacity, browser_rgb: rgb, ffmpeg_rgb: authoritative, subtitle_white_pixels: white });
  }
  await testInfo.attach("du06-browser-ffmpeg-vectors", { body: JSON.stringify(vector, null, 2), contentType: "application/json" });
});
