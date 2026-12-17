import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdirSync, mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { createProject, registerUser } from "./helpers";

function mediaFixture(color: string, directory: string): string {
  const path = join(directory, `${color}-2s.mp4`);
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", `color=c=${color}:s=320x180:r=30:d=2`,
    "-f", "lavfi", "-i", `sine=frequency=${color === "red" ? 440 : color === "blue" ? 660 : 880}:sample_rate=48000:duration=2`,
    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", path,
  ], { stdio: "pipe" });
  return path;
}

async function workspace(page: Page, pid: string): Promise<any> {
  const response = await page.request.get(`/api/projects/${pid}/workspace`);
  expect(response.status()).toBe(200);
  return response.json();
}

function probe(path: string): any {
  return JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", path,
  ], { encoding: "utf8" }));
}

function pixel(path: string, seconds: number, x: number, y: number): number[] {
  return [...execFileSync("ffmpeg", [
    "-v", "error", "-ss", String(seconds), "-i", path, "-frames:v", "1",
    "-vf", `crop=2:2:${x}:${y},scale=1:1`, "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
  ])];
}

test("DU08 GUI extended transition + PIP + speed + combined effects + real preview/export", async ({ page }, testInfo) => {
  test.setTimeout(300_000);
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du08-e2e-"));
  const mediaDirectory = process.env.AICLIP_DU08_E2E_MEDIA_DIR ?? join(directory, "media");
  mkdirSync(mediaDirectory, { recursive: true });
  const red = mediaFixture("red", directory), blue = mediaFixture("blue", directory), green = mediaFixture("green", directory);
  await registerUser(page, `du08-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "DU08 扩展画面与多层合成", "assets");
  const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  for (const media of [red, blue, green]) {
    await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(media);
    await expect(page.getByRole("button", { name: new RegExp(media.split(/[\\/]/).pop()!.replace(".", "\\.")) })).toBeVisible({ timeout: 30_000 });
  }
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  for (const name of ["red-2s.mp4（视频）", "green-2s.mp4（视频）"]) {
    await page.getByLabel("选择素材").selectOption({ label: name });
    await page.getByRole("button", { name: "加入时间轴" }).click();
  }
  await expect.poll(async () => (await workspace(page, pid)).timeline.tracks.find((t: any) => t.id === "video-v1").clips.length).toBe(2);

  await page.getByRole("button", { name: /视频 V1 red-2s\.mp4 0\.000秒/ }).click();
  await page.getByText("画面效果与关键帧", { exact: true }).click();
  await page.getByLabel("转场", { exact: true }).selectOption("fade_white");
  await page.getByLabel("转场时长秒", { exact: true }).fill("0.5");
  await page.getByRole("button", { name: "预检转场与时间变化" }).click();
  const confirmation = page.getByRole("region", { name: "提交前效果变化" });
  await expect(confirmation).toContainText("4.000s → 3.500s");
  await expect(confirmation).toBeInViewport();
  await page.screenshot({ path: join(mediaDirectory, "du08-preflight.png"), fullPage: true });
  await page.getByRole("button", { name: "应用已预检效果" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.transitions[0]?.type).toBe("fade_white");

  await page.getByRole("button", { name: "新增视频层" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.tracks.some((t: any) => t.id === "video-v2")).toBe(true);
  await page.getByLabel("目标视频层").selectOption("video-v2");
  await page.getByLabel("新视频原声").selectOption("muted");
  await page.getByLabel("选择素材").selectOption({ label: "blue-2s.mp4（视频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.tracks.find((t: any) => t.id === "video-v2").clips.length).toBe(1);
  let state = await workspace(page, pid);
  const original = state.timeline.tracks.find((t: any) => t.role === "original");
  expect(original.clips.find((clip: any) => clip.asset_id === state.assets.find((a: any) => a.display_name === "blue-2s.mp4")?.asset_id)?.muted).toBe(true);

  await page.getByRole("button", { name: /视频 V2 blue-2s\.mp4 0\.000秒/ }).click();
  await page.getByText("画面效果与关键帧", { exact: true }).click();
  await page.getByRole("button", { name: "预检右下画中画预设" }).click();
  await page.getByRole("button", { name: "应用已预检效果" }).click();
  await expect.poll(async () => {
    const current = await workspace(page, pid);
    return current.timeline.tracks.find((t: any) => t.id === "video-v2").clips[0].effects.some((e: any) => e.registry_id === "transform");
  }).toBe(true);
  await page.getByRole("button", { name: "预检旋转＋调色＋模糊组合" }).click();
  await page.getByRole("button", { name: "应用已预检效果" }).click();
  await expect.poll(async () => {
    const current = await workspace(page, pid);
    return current.timeline.tracks.find((t: any) => t.id === "video-v2").clips[0].effects.length;
  }).toBe(4);
  await page.getByLabel("播放速度").selectOption("2");
  await page.getByRole("button", { name: "保存变速" }).click();
  await expect.poll(async () => (await workspace(page, pid)).timeline.tracks.find((t: any) => t.id === "video-v2").clips[0].duration_us).toBe(1_000_000);
  state = await workspace(page, pid);
  expect(state.effect_registry.version).toBe("du08.1");
  expect(state.timeline.duration_us).toBe(3_500_000);
  const overlayClip = state.timeline.tracks.find((t: any) => t.id === "video-v2").clips[0];
  expect(overlayClip.effects.map((effect: any) => effect.registry_id).sort()).toEqual(["blur", "color", "rotate", "transform"]);
  const rotate = overlayClip.effects.find((effect: any) => effect.registry_id === "rotate");
  expect(rotate.keyframes.map((point: any) => point.time_us)).toEqual([0, 500_000, 1_000_000]);
  await expect(page.locator(".preview-mode")).toContainText("渲染预览");

  await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  await expect(page.getByLabel("FFmpeg低清渲染预览")).toBeVisible({ timeout: 90_000 });
  await expect.poll(async () => (await workspace(page, pid)).jobs.find((job: any) => job.type === "timeline_preview")?.status,
    { timeout: 90_000 }).toBe("succeeded");
  state = await workspace(page, pid);
  const preview = state.jobs.find((job: any) => job.type === "timeline_preview");
  const previewUrl = await page.getByLabel("FFmpeg低清渲染预览").getAttribute("src");
  const previewPath = join(mediaDirectory, "du08-preview.mp4");
  writeFileSync(previewPath, await (await page.request.get(previewUrl!)).body());
  const lowProbe = probe(previewPath);
  expect(lowProbe.streams.find((stream: any) => stream.codec_type === "video")).toMatchObject({ width: 640, height: 360, nb_read_frames: "105" });
  expect(state.artifacts).toHaveLength(0);

  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  await expect.poll(async () => (await workspace(page, pid)).jobs.find((job: any) => job.type === "timeline_export")?.status,
    { timeout: 120_000 }).toBe("succeeded");
  state = await workspace(page, pid);
  const artifact = state.artifacts[0];
  const finalPath = join(mediaDirectory, "du08-final.mp4");
  const finalBytes = await (await page.request.get(artifact.download_url)).body();
  writeFileSync(finalPath, finalBytes);
  expect(createHash("sha256").update(finalBytes).digest("hex")).toBe(artifact.content_hash);
  const finalProbe = probe(finalPath);
  expect(finalProbe.streams.find((stream: any) => stream.codec_type === "video")).toMatchObject({
    codec_name: "h264", pix_fmt: "yuv420p", width: 1280, height: 720, nb_read_frames: "105",
  });
  execFileSync("ffmpeg", ["-v", "error", "-xerror", "-i", finalPath, "-f", "null", "-"], { stdio: "pipe" });
  const pcm = execFileSync("ffmpeg", ["-v", "error", "-i", finalPath, "-vn", "-ac", "2", "-ar", "48000", "-f", "s16le", "pipe:1"], { maxBuffer: 32 * 1024 * 1024 });
  expect(pcm.length / 4).toBe(168_000);
  // After the 1x? overlay has been sped to 1s, the base picture must survive;
  // at 2s the outgoing green base is present and no stale blue PIP is frozen.
  const late = pixel(finalPath, 2.0, 300, 200);
  expect(late[1]).toBeGreaterThan(100);
  const metrics = {
    previewPath, finalPath, previewArtifact: preview.result.artifact_id,
    finalSha: artifact.content_hash, lowProbe, finalProbe, decodedSamples: pcm.length / 4,
    lateRgb: late, timeline: state.timeline,
  };
  writeFileSync(join(mediaDirectory, "du08-metrics.json"), JSON.stringify(metrics, null, 2));
  await testInfo.attach("du08-metrics", { body: JSON.stringify(metrics, null, 2), contentType: "application/json" });
  await expect(page.getByRole("button", { name: /视频 V2 blue-2s\.mp4 0\.000秒/ })).toBeVisible();
  const overlayTrackBox = await page.locator('[data-track-id="video-v2"]').boundingBox();
  expect(overlayTrackBox?.height).toBeGreaterThanOrEqual(50);
  await page.screenshot({ path: join(mediaDirectory, "du08-editor.png"), fullPage: true });
  expect((await page.request.get(artifact.download_url)).status()).toBe(200);
});
