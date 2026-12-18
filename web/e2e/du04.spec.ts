import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Page, type TestInfo } from "@playwright/test";
import { createProject, registerUser } from "./helpers";

function mediaFixture(name: string, color: string, seconds: number): string {
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du04-media-"));
  const file = join(directory, name);
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", `color=c=${color}:s=320x180:r=30:d=${seconds}`,
    "-f", "lavfi", "-i", `sine=frequency=1000:sample_rate=48000:duration=${seconds}`,
    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", file,
  ], { stdio: "pipe" });
  return file;
}

function audioFixture(): string {
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du04-music-"));
  const file = join(directory, "edit-music.wav");
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", "sine=frequency=320:sample_rate=44100:duration=1", file,
  ], { stdio: "pipe" });
  return file;
}

async function workspace(page: Page) {
  const projectId = /\/projects\/([^/]+)\//.exec(page.url())![1];
  const response = await page.request.get(`/api/projects/${projectId}/workspace`);
  expect(response.status()).toBe(200);
  return await response.json() as any;
}

async function exportAndDecode(page: Page, label: string, testInfo: TestInfo, outputDir: string) {
  const before = await workspace(page);
  const oldJobs = new Set(before.jobs.map((job: any) => job.job_id));
  const timelineRevision = before.timeline.revision as number;
  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  let completed: any;
  await expect.poll(async () => {
    const current = await workspace(page);
    completed = current.jobs.find((job: any) => job.type === "timeline_export" && !oldJobs.has(job.job_id));
    return completed?.status;
  }, { timeout: 45_000, intervals: [250, 500, 1000] }).toBe("succeeded");
  expect(completed.result.timeline_revision).toBe(timelineRevision);
  const current = await workspace(page);
  const artifact = current.artifacts.find((item: any) => item.job_id === completed.job_id && item.current);
  expect(artifact).toBeTruthy();
  const downloaded = await page.request.get(artifact.download_url);
  expect(downloaded.status()).toBe(200);
  const bytes = await downloaded.body();
  expect(createHash("sha256").update(bytes).digest("hex")).toBe(artifact.content_hash);
  const media = join(outputDir, `${label}-r${timelineRevision}.mp4`);
  writeFileSync(media, bytes);
  const probe = JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", media,
  ], { encoding: "utf8" }));
  execFileSync("ffmpeg", ["-v", "error", "-xerror", "-i", media, "-f", "null", "-"], { stdio: "pipe" });
  const video = probe.streams.find((stream: any) => stream.codec_type === "video");
  const audio = probe.streams.find((stream: any) => stream.codec_type === "audio");
  expect(video.codec_name).toBe("h264");
  expect(video.pix_fmt).toBe("yuv420p");
  expect([video.width, video.height, video.r_frame_rate]).toEqual([1280, 720, "30/1"]);
  expect(Number(video.nb_read_frames)).toBeGreaterThan(0);
  const expectedFrames = Math.max(...before.timeline.tracks.flatMap((track: any) =>
    track.clips.map((clip: any) => Math.max(
      Math.round(clip.timeline_start * 30 / 1_000_000) + 1,
      Math.round((clip.timeline_start + clip.duration_us) * 30 / 1_000_000),
    )),
  ));
  expect(Number(video.nb_read_frames)).toBe(expectedFrames);
  // Inspect actual output pixels after every GUI edit, including the black
  // intervals left by trim/delete/move. Read above the subtitle baseline.
  const videos = before.timeline.tracks.find((track: any) => track.kind === "video").clips;
  const probeTimes = new Set<number>([0.1]);
  for (const clip of videos) probeTimes.add((clip.timeline_start + clip.duration_us / 2) / 1_000_000);
  for (let frame = 3; frame < expectedFrames; frame += 15) probeTimes.add(frame / 30);
  for (const seconds of probeTimes) {
    if (seconds >= expectedFrames / 30) continue;
    const pixels = execFileSync("ffmpeg", [
      "-v", "error", "-ss", String(seconds), "-i", media, "-frames:v", "1",
      "-vf", "crop=16:16:100:100", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
    ]);
    expect(pixels.length).toBe(16 * 16 * 3);
    const means = [0, 1, 2].map((channel) => {
      let sum = 0;
      for (let index = channel; index < pixels.length; index += 3) sum += pixels[index];
      return sum / (16 * 16);
    });
    const frameTime = Math.round(seconds * 30) / 30;
    const clip = videos.find((item: any) => item.timeline_start / 1_000_000 <= frameTime &&
      frameTime < (item.timeline_start + item.duration_us) / 1_000_000);
    const asset = before.assets.find((item: any) => item.asset_id === clip?.asset_id);
    if (!clip) expect(Math.max(...means)).toBeLessThan(8);
    else if (asset.display_name.includes("red")) {
      expect(means[0]).toBeGreaterThan(180);
      expect(means[2]).toBeLessThan(15);
    } else {
      expect(asset.display_name).toContain("blue");
      expect(means[2]).toBeGreaterThan(180);
      expect(means[0]).toBeLessThan(15);
    }
  }
  expect([audio.codec_name, audio.sample_rate, audio.channels]).toEqual(["aac", "48000", 2]);
  if (label === "06-music-move" || label === "07-original-volume") {
    const pcm = execFileSync("ffmpeg", [
      "-v", "error", "-i", media, "-ac", "1", "-ar", "48000", "-f", "s16le", "-",
    ]);
    function toneAmplitude(start: number, duration: number, frequency: number) {
      let real = 0;
      let imaginary = 0;
      const count = Math.round(duration * 48000);
      const first = Math.round(start * 48000);
      for (let index = 0; index < count; index += 1) {
        const sample = pcm.readInt16LE((first + index) * 2);
        const angle = 2 * Math.PI * frequency * index / 48000;
        real += sample * Math.cos(angle);
        imaginary += sample * Math.sin(angle);
      }
      return 2 * Math.hypot(real, imaginary) / count;
    }
    const musicDuring = toneAmplitude(0.3, 0.1, 320);
    expect(musicDuring).toBeGreaterThan(1000);
    expect(toneAmplitude(0.05, 0.1, 320)).toBeLessThan(musicDuring * 0.05);
    expect(toneAmplitude(0.85, 0.1, 320)).toBeLessThan(musicDuring * 0.05);
    if (label === "07-original-volume") {
      const quiet = toneAmplitude(0.05, 0.1, 1000);
      const unchanged = toneAmplitude(2.05, 0.1, 1000);
      expect(quiet / unchanged).toBeGreaterThan(0.2);
      expect(quiet / unchanged).toBeLessThan(0.3);
    }
  }
  expect(completed.result.subtitles_vtt ?? "").toContain(label === "04-subtitle" ? "字幕已修改" : "");
  await testInfo.attach(`du04-${label}`, { path: media, contentType: "video/mp4" });
  return { media, probe, artifact, job: completed };
}

test("Chromium edits each Timeline operation with immediate preview and real FFmpeg export", async ({ page }, testInfo) => {
  test.setTimeout(300_000);
  const red = mediaFixture("edit-red.mp4", "red", 2);
  const blue = mediaFixture("edit-blue.mp4", "blue", 1);
  const music = audioFixture();
  const outputDir = mkdtempSync(join(tmpdir(), "aiclip-du04-outputs-"));
  const exportRequests: string[] = [];
  page.on("request", (request) => { if (/\/export-jobs$/.test(request.url())) exportRequests.push(request.url()); });

  await registerUser(page, `du04-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "DU04 多轨手动编辑", "assets");
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(red);
  await expect(page.getByRole("button", { name: /edit-red\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(blue);
  await expect(page.getByRole("button", { name: /edit-blue\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("上传配乐/音频", { exact: true }).setInputFiles(music);
  await expect(page.getByRole("button", { name: /edit-music\.wav/ })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  await expect(page.getByLabel("选择素材")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".timeline-toolbar").getByText(/Timeline revision 1/)).toBeVisible();

  await page.getByLabel("选择素材").selectOption({ label: "edit-red.mp4（视频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await expect(page.getByRole("button", { name: /视频 V1 edit-red\.mp4 0\.000秒/ })).toBeVisible();
  expect(exportRequests).toHaveLength(0);
  await exportAndDecode(page, "01-add", testInfo, outputDir);

  await page.getByLabel("选择素材").selectOption({ label: "edit-red.mp4（视频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await expect(page.getByRole("button", { name: /视频 V1 edit-red\.mp4 2\.000秒/ })).toBeVisible();
  await page.getByLabel("选择素材").selectOption({ label: "edit-blue.mp4（视频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await expect(page.getByRole("button", { name: /视频 V1 edit-blue\.mp4 4\.000秒/ })).toBeVisible();
  expect(exportRequests).toHaveLength(1);

  await page.getByRole("button", { name: /视频 V1 edit-red\.mp4 0\.000秒/ }).click();
  await page.getByLabel("到（秒）").fill("0.5");
  await page.getByRole("button", { name: "保存裁切" }).click();
  await expect(page.getByRole("button", { name: /视频 V1 edit-red\.mp4 0\.000秒/ })).toContainText("0.500s");
  await exportAndDecode(page, "02-trim", testInfo, outputDir);

  await page.getByLabel("新字幕", { exact: true }).fill("字幕待修改");
  await page.getByLabel("新字幕开始秒").fill("0.1");
  await page.getByLabel("新字幕结束秒").fill("0.4");
  await page.getByRole("button", { name: "添加字幕" }).click();
  await page.getByRole("button", { name: /字幕 S1 字幕待修改/ }).click();
  await page.getByLabel("字幕文字").fill("字幕已修改");
  await page.getByLabel("字幕开始（秒）").fill("0.05");
  await page.getByLabel("字幕结束（秒）").fill("0.35");
  await page.getByRole("button", { name: /保存字幕/ }).click();
  await expect(page.getByRole("button", { name: /字幕 S1 字幕已修改/ })).toBeVisible();
  await page.getByLabel("时间轴播放位置").fill("100000");
  await expect(page.locator(".subtitle-overlay")).toContainText("字幕已修改");
  expect(exportRequests).toHaveLength(2);
  await exportAndDecode(page, "04-subtitle", testInfo, outputDir);

  await page.getByLabel("选择素材").selectOption({ label: "edit-music.wav（音频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await page.getByRole("button", { name: /音乐 M1 edit-music\.wav/ }).click();
  await page.getByLabel("到（秒）").fill("0.5");
  await page.getByRole("button", { name: "保存裁切" }).click();
  await expect(page.getByRole("button", { name: /音乐 M1 edit-music\.wav/ })).toContainText("0.500s");
  await exportAndDecode(page, "05-music-length", testInfo, outputDir);

  await page.getByLabel("成片位置（秒）").fill("0.25");
  await page.getByRole("button", { name: "保存位置" }).click();
  await expect(page.getByRole("button", { name: /音乐 M1 edit-music\.wav 0\.250秒/ })).toBeVisible();
  await exportAndDecode(page, "06-music-move", testInfo, outputDir);

  await page.getByRole("button", { name: /原声 A1 edit-red\.mp4 0\.000秒/ }).click();
  await page.getByLabel("音量（0–4）").fill("0.25");
  const beforeVolume = (await workspace(page)).timeline.revision;
  await page.getByRole("button", { name: "保存声音" }).click();
  await expect(page.locator(".timeline-toolbar")).toContainText(`Timeline revision ${beforeVolume + 1} ·`);
  expect((await workspace(page)).timeline.revision).toBe(beforeVolume + 1);
  await exportAndDecode(page, "07-original-volume", testInfo, outputDir);

  await page.getByRole("button", { name: /视频 V1 edit-red\.mp4 2\.000秒/ }).click();
  await page.getByRole("button", { name: "前移片段" }).click();
  await expect(page.getByRole("button", { name: /视频 V1 edit-blue\.mp4 2\.500秒/ })).toBeVisible();
  await exportAndDecode(page, "08-reorder", testInfo, outputDir);

  await page.getByRole("button", { name: /视频 V1 edit-blue\.mp4 2\.500秒/ }).click();
  await page.getByLabel("替换为").selectOption({ label: "edit-red.mp4" });
  await page.getByRole("button", { name: "替换片段" }).click();
  await expect(page.getByRole("button", { name: /视频 V1 edit-red\.mp4 2\.500秒/ })).toBeVisible();
  await exportAndDecode(page, "09-replace", testInfo, outputDir);

  await page.getByRole("button", { name: /视频 V1 edit-red\.mp4 2\.000秒/ }).click();
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "删除片段" }).click();
  await expect(page.getByRole("button", { name: /视频 V1 edit-red\.mp4 2\.000秒/ })).toHaveCount(0);
  await exportAndDecode(page, "10-delete-leaves-gap", testInfo, outputDir);

  await page.getByRole("button", { name: /视频 V1 edit-red\.mp4 0\.000秒/ }).click();
  await page.getByLabel("成片位置（秒）").fill("0.25");
  await page.getByRole("button", { name: "保存位置" }).click();
  // Wait for the actual edit acknowledgement before freezing the export
  // expectation; clicking export itself waits until the save lock releases.
  await expect(page.getByRole("button", { name: /视频 V1 edit-red\.mp4 0\.250秒/ })).toBeVisible();
  const final = await exportAndDecode(page, "11-video-move", testInfo, outputDir);
  expect(exportRequests).toHaveLength(10);
  const finalWorkspace = await workspace(page);
  expect(finalWorkspace.timeline_ref.hash).toBeTruthy();
  expect(finalWorkspace.jobs.filter((job: any) => job.type === "timeline_export" && job.status === "succeeded")).toHaveLength(10);
  await page.reload();
  await expect(page.locator(".timeline-toolbar").getByText(/Timeline revision/)).toBeVisible();
  await expect(page.getByRole("button", { name: /字幕 S1 字幕已修改/ })).toBeVisible();
  const screenshot = join(outputDir, "du04-timeline-final.png");
  await page.screenshot({ path: screenshot, fullPage: true });
  await testInfo.attach("du04-timeline-final-screenshot", { path: screenshot, contentType: "image/png" });
  const probePath = join(outputDir, "du04-final-probe.json");
  writeFileSync(probePath, JSON.stringify(final.probe, null, 2));
  await testInfo.attach("du04-final-probe", { path: probePath, contentType: "application/json" });
  const irPath = join(outputDir, "du04-final-ir.json");
  writeFileSync(irPath, JSON.stringify({
    timeline: finalWorkspace.timeline, timeline_ref: finalWorkspace.timeline_ref,
    exports: finalWorkspace.jobs.filter((job: any) => job.type === "timeline_export").map((job: any) => ({
      job_id: job.job_id, status: job.status, input_hash: job.input_hash,
      timeline_revision: job.result?.timeline_revision, artifact_id: job.result?.artifact_id,
      warnings: job.result?.warnings, effects: job.result?.effects,
    })),
  }, null, 2));
  await testInfo.attach("du04-final-ir", { path: irPath, contentType: "application/json" });
});

test("Timeline playback error switches to a real proxy without an export job", async ({ page }) => {
  const source = mediaFixture("proxy-browser.mp4", "green", 0.5);
  await registerUser(page, `du04proxy-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "DU04 代理回退", "assets");
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(source);
  await expect(page.getByRole("button", { name: /proxy-browser\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  let exports = 0;
  page.on("request", (request) => { if (/\/export-jobs$/.test(request.url())) exports += 1; });
  // Install the failure before the first media preload, not after a cached original may exist.
  await page.route(/\/api\/projects\/[^/]+\/assets\/[^/]+\/media$/, (route) => route.abort("failed"));
  await page.getByLabel("选择素材").selectOption({ label: "proxy-browser.mp4（视频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await expect(page.getByLabel("Timeline即时预览", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "播放时间轴" }).click();
  await expect(page.getByLabel("Timeline即时预览", { exact: true })).toHaveAttribute("src", /proxy=1/, { timeout: 30_000 });
  await expect(page.getByText(/代理即时预览/)).toBeVisible();
  expect(exports).toBe(0);
});
