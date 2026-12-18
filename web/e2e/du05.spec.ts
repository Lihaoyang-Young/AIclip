import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { createProject, registerUser } from "./helpers";
import { PROVIDER_ORIGIN } from "./server";

function videoFixture(): string {
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du05-media-"));
  const file = join(directory, "human-agent-red.mp4");
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=2",
    "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:duration=2",
    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", file,
  ], { stdio: "pipe" });
  return file;
}

function projectIdFromUrl(page: Page): string {
  return /\/projects\/([^/]+)\//.exec(page.url())![1];
}

async function workspace(page: Page) {
  const projectId = projectIdFromUrl(page);
  const response = await page.request.get(`/api/projects/${projectId}/workspace`);
  expect(response.status()).toBe(200);
  return await response.json() as any;
}

type ProviderRequest = { messages?: { content?: string }[] };

async function providerRequests(page: Page): Promise<{ count: number; requests: ProviderRequest[] }> {
  const response = await page.request.get(`${PROVIDER_ORIGIN}/requests`);
  expect(response.status()).toBe(200);
  return await response.json() as { count: number; requests: ProviderRequest[] };
}

function promptOf(request: ProviderRequest): string {
  return (request.messages ?? []).find((message) =>
    typeof message.content === "string" && message.content.includes("AGENT_CONTEXT_JSON:",
    ))?.content ?? "";
}

async function waitAgentJob(
  page: Page, previousIds: Set<string>, predicate: (job: any) => boolean,
): Promise<any> {
  let matched: any = null;
  await expect.poll(async () => {
    const current = await workspace(page);
    const jobs = current.jobs.filter((job: any) => job.type === "agent_edit" && !previousIds.has(job.job_id));
    matched = jobs.length ? jobs[jobs.length - 1] : null;
    return Boolean(matched && predicate(matched));
  }, { timeout: 25_000, intervals: [150, 300, 600] }).toBe(true);
  return matched;
}

function toneAmplitude(pcm: Buffer, startSeconds: number, durationSeconds: number, frequency: number): number {
  const count = Math.round(durationSeconds * 48_000);
  const first = Math.round(startSeconds * 48_000);
  let real = 0;
  let imaginary = 0;
  for (let index = 0; index < count; index += 1) {
    if ((first + index) * 2 + 1 >= pcm.length) break;
    const sample = pcm.readInt16LE((first + index) * 2);
    const angle = 2 * Math.PI * frequency * index / 48_000;
    real += sample * Math.cos(angle);
    imaginary += sample * Math.sin(angle);
  }
  return 2 * Math.hypot(real, imaginary) / Math.max(1, count);
}

test("Chromium DU-05 human-AI transaction, protected volume approval, undo/redo, chips, conflict and real export", async ({ page }) => {
  test.setTimeout(300_000);
  const video = videoFixture();
  const exportRequests: string[] = [];
  page.on("request", (request) => { if (/\/export-jobs$/.test(request.url())) exportRequests.push(request.url()); });
  await registerUser(page, `du05-${crypto.randomUUID().slice(0, 8)}`);
  await createProject(page, "DU05 人机事务", "assets");
  const projectId = projectIdFromUrl(page);
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(video);
  await expect(page.getByRole("button", { name: /human-agent-red\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  await expect(page.getByLabel("选择素材")).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".timeline-toolbar").getByText(/Timeline revision 1/)).toBeVisible();

  // GUI add clip -> rev 2; manual volume edit -> rev 3 protects only volume.
  await page.getByLabel("选择素材").selectOption({ label: "human-agent-red.mp4（视频）" });
  await page.getByRole("button", { name: "加入时间轴" }).click();
  await expect(page.getByRole("button", { name: /视频 V1 human-agent-red\.mp4 0\.000秒/ })).toBeVisible();
  let current = await workspace(page);
  expect(current.timeline.revision).toBe(2);
  const videoClip = current.timeline.tracks.find((track: any) => track.role === "video").clips[0];
  const audioClip = current.timeline.tracks.find((track: any) => track.role === "original").clips[0];
  expect(videoClip.protected_properties).toEqual([]);

  await page.getByRole("button", { name: /原声 A1 human-agent-red\.mp4 0\.000秒/ }).click();
  await page.getByLabel("音量（0–4）").fill("0.4");
  await page.getByRole("button", { name: "保存声音" }).click();
  await expect.poll(async () => (await workspace(page)).timeline.revision).toBe(3);
  current = await workspace(page);
  const protectedAudio = current.timeline.tracks.find((track: any) => track.role === "original").clips[0];
  expect(protectedAudio.volume).toBe(0.4);
  expect(protectedAudio.protected_properties).toEqual(["volume"]);

  // Playhead chip is visible and removable-derived context; set slider to 1s.
  await page.getByLabel("时间轴播放位置").evaluate((element) => {
    const input = element as HTMLInputElement;
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")?.set;
    if (!setter) throw new Error("range value setter missing");
    setter.call(input, "1000000");
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  const assistant = page.getByRole("complementary", { name: "AI 剪辑助手" });
  await expect(assistant.getByText(/播放位置 00:01\.000/)).toBeVisible();
  await page.getByRole("button", { name: /视频 V1 human-agent-red\.mp4 0\.000秒/ }).click();
  await expect(assistant.getByText(/片段 human-agent-red\.mp4/)).toBeVisible();
  await expect(assistant.getByText("Timeline revision 3")).toBeVisible();

  // Agent 1: trims selected video clip only; provider receives visible context and no hidden audio clip id.
  const jobsBeforeTrim = new Set<string>((await workspace(page)).jobs.map((job: any) => String(job.job_id)));
  await assistant.getByLabel("告诉 AI 想怎么改").fill("E2E_AGENT_TRIM 把选中片段缩短");
  await assistant.getByRole("button", { name: "发送给 AI" }).click();
  const trimJob = await waitAgentJob(page, jobsBeforeTrim, (job) => job.status === "succeeded");
  expect(trimJob.result.status).toBe("applied");
  expect(trimJob.result.new_revision).toBe(4);
  current = await workspace(page);
  expect(current.timeline.revision).toBe(4);
  let trimmedVideo = current.timeline.tracks.find((track: any) => track.role === "video").clips[0];
  let trimmedAudio = current.timeline.tracks.find((track: any) => track.role === "original").clips[0];
  expect([trimmedVideo.source_out, trimmedVideo.duration_us]).toEqual([500_000, 500_000]);
  expect(trimmedAudio.volume).toBe(0.4);
  expect(trimmedAudio.protected_properties).toEqual(["volume"]);
  const providerAfterTrim = await providerRequests(page);
  const trimPrompt = promptOf(providerAfterTrim.requests[providerAfterTrim.requests.length - 1]);
  expect(trimPrompt).toContain(videoClip.id);
  expect(trimPrompt).not.toContain(audioClip.id);
  expect(trimPrompt).toContain('"timeline_revision":3');
  expect(trimPrompt).toContain('"playhead_us":1000000');
  expect(trimPrompt).toContain('"active_stage":"editing"');
  await expect(assistant.getByText(/AI 已整批应用/)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("button", { name: /视频 V1 human-agent-red\.mp4 0\.000秒/ })).toContainText("0.500s");

  // One undo reverses the whole Agent batch; redo creates new revisions.
  await expect(page.getByRole("button", { name: "撤销" })).toBeEnabled({ timeout: 15_000 });
  await page.getByRole("button", { name: "撤销" }).click();
  await expect.poll(async () => (await workspace(page)).timeline.revision).toBe(5);
  current = await workspace(page);
  expect(current.timeline.tracks.find((track: any) => track.role === "video").clips[0].source_out).toBe(2_000_000);
  expect(current.timeline.tracks.find((track: any) => track.role === "original").clips[0].volume).toBe(0.4);
  await expect(page.getByRole("button", { name: "重做" })).toBeEnabled({ timeout: 15_000 });
  await page.getByRole("button", { name: "重做" }).click();
  await expect.poll(async () => (await workspace(page)).timeline.revision).toBe(6);
  current = await workspace(page);
  expect(current.timeline.tracks.find((track: any) => track.role === "video").clips[0].source_out).toBe(500_000);

  // Agent 2: protected volume change waits for explicit per-field approval.
  await page.getByRole("button", { name: /原声 A1 human-agent-red\.mp4 0\.000秒/ }).click();
  await expect(assistant.getByText(/片段 human-agent-red\.mp4/)).toBeVisible();
  const jobsBeforeVolume = new Set<string>((await workspace(page)).jobs.map((job: any) => String(job.job_id)));
  await assistant.getByLabel("告诉 AI 想怎么改").fill("E2E_AGENT_VOLUME 把音量降到 0.2");
  await assistant.getByRole("button", { name: "发送给 AI" }).click();
  const proposalJob = await waitAgentJob(page, jobsBeforeVolume, (job) => job.status === "waiting_approval");
  expect(proposalJob.result.conflicts[0].property).toBe("volume");
  expect((await workspace(page)).timeline.revision).toBe(6);
  await expect(assistant.getByText("受保护的手动属性需要确认")).toBeVisible({ timeout: 15_000 });
  await expect(assistant.getByText(/音量：0\.4 → 0\.2/)).toBeVisible();
  await assistant.getByRole("button", { name: "允许本次覆盖" }).click();
  await expect.poll(async () => {
    const latest = await waitAgentJob(page, jobsBeforeVolume, (job) => job.status === "succeeded");
    return latest.result.new_revision;
  }, { timeout: 15_000 }).toBe(7);
  current = await workspace(page);
  expect(current.timeline.revision).toBe(7);
  expect(current.timeline.tracks.find((track: any) => track.role === "original").clips[0].volume).toBe(0.2);
  const authorizations = await (await page.request.get(`/api/projects/${projectId}/authorizations`)).json() as any;
  expect(authorizations.authorizations).toHaveLength(1);
  expect(authorizations.authorizations[0]).toMatchObject({
    status: "consumed", base_revision: 6, consumed_revision: 7, clip_id: audioClip.id, property: "volume",
  });
  // One-step undo/redo of the approved Agent batch.
  await expect(page.getByRole("button", { name: "撤销" })).toBeEnabled({ timeout: 15_000 });
  await page.getByRole("button", { name: "撤销" }).click();
  await expect.poll(async () => (await workspace(page)).timeline.revision).toBe(8);
  expect((await workspace(page)).timeline.tracks.find((track: any) => track.role === "original").clips[0].volume).toBe(0.4);
  await expect(page.getByRole("button", { name: "重做" })).toBeEnabled({ timeout: 15_000 });
  await page.getByRole("button", { name: "重做" }).click();
  await expect.poll(async () => (await workspace(page)).timeline.revision).toBe(9);
  expect((await workspace(page)).timeline.tracks.find((track: any) => track.role === "original").clips[0].volume).toBe(0.2);

  // Reopen the page: committed revision + persisted history restore; undo still works.
  await page.reload();
  await expect(page.getByRole("button", { name: /原声 A1 human-agent-red\.mp4 0\.000秒/ })).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".timeline-toolbar").getByText(/Timeline revision 9/)).toBeVisible();
  await expect(page.getByRole("button", { name: "撤销" })).toBeEnabled({ timeout: 15_000 });
  await page.getByRole("button", { name: "撤销" }).click();
  await expect.poll(async () => (await workspace(page)).timeline.revision).toBe(10);
  expect((await workspace(page)).timeline.tracks.find((track: any) => track.role === "original").clips[0].volume).toBe(0.4);

  // Remove selected clip chip: later request must not silently carry the removed clip id.
  await page.getByRole("button", { name: /视频 V1 human-agent-red\.mp4 0\.000秒/ }).click();
  const assistantAfterReload = page.getByRole("complementary", { name: "AI 剪辑助手" });
  await expect(assistantAfterReload.getByText(/片段 human-agent-red\.mp4/)).toBeVisible();
  await assistantAfterReload.getByRole("button", { name: "移除上下文：片段 human-agent-red.mp4" }).click();
  await expect(assistantAfterReload.getByText(/片段引用已移除/)).toBeVisible();
  const requestsBeforeRemoved = (await providerRequests(page)).count;
  const jobsBeforeRemoved = new Set<string>((await workspace(page)).jobs.map((job: any) => String(job.job_id)));
  await assistantAfterReload.getByLabel("告诉 AI 想怎么改").fill("E2E_AGENT_AFTER_REMOVE 移除上下文后请求");
  await assistantAfterReload.getByRole("button", { name: "发送给 AI" }).click();
  const removedJob = await waitAgentJob(page, jobsBeforeRemoved, (job) => ["failed", "waiting_approval", "succeeded"].includes(job.status));
  expect(["failed", "waiting_approval", "succeeded"]).toContain(removedJob.status);
  await expect.poll(async () => (await providerRequests(page)).count).toBe(requestsBeforeRemoved + 1);
  const afterRemoval = await providerRequests(page);
  const removedPrompt = promptOf(afterRemoval.requests[afterRemoval.requests.length - 1]);
  expect(removedPrompt).not.toContain(videoClip.id);
  expect(removedPrompt).not.toContain('"selected_clips"');
  await expect(assistantAfterReload.getByRole("button", { name: "恢复已移除的上下文" })).toBeVisible();
  await assistantAfterReload.getByRole("button", { name: "恢复已移除的上下文" }).click();
  await expect(assistantAfterReload.getByText(/片段 human-agent-red\.mp4/)).toBeVisible();

  // Slow Agent call does not freeze manual editing; manual edit wins, late Agent result conflicts.
  await page.getByRole("button", { name: /视频 V1 human-agent-red\.mp4 0\.000秒/ }).click();
  await expect(page.getByLabel("到（秒）")).toBeVisible();
  const jobsBeforeDelay = new Set<string>((await workspace(page)).jobs.map((job: any) => String(job.job_id)));
  await assistantAfterReload.getByLabel("告诉 AI 想怎么改").fill("E2E_AGENT_DELAY 延迟中手动编辑");
  await assistantAfterReload.getByRole("button", { name: "发送给 AI" }).click();
  await expect.poll(async () => {
    const w = await workspace(page);
    const queued = w.jobs.find((job: any) => job.type === "agent_edit" && !jobsBeforeDelay.has(job.job_id));
    return queued?.status;
  }, { timeout: 10_000, intervals: [30, 60, 100] }).toMatch(/queued|running/);
  await page.getByLabel("到（秒）").fill("1.5");
  await page.getByRole("button", { name: "保存裁切" }).click();
  await expect.poll(async () => {
    const w = await workspace(page);
    const clip = w.timeline.tracks.find((track: any) => track.role === "video").clips[0];
    return clip.source_out;
  }, { timeout: 10_000 }).toBe(1_500_000);
  const delayedJob = await waitAgentJob(page, jobsBeforeDelay, (job) => job.status === "failed");
  expect(delayedJob.error_code).toBe("revision_conflict");
  await expect(assistantAfterReload.getByText(/迟到结果未覆盖/)).toBeVisible({ timeout: 15_000 });
  current = await workspace(page);
  const manualVideo = current.timeline.tracks.find((track: any) => track.role === "video").clips[0];
  expect(manualVideo.source_out).toBe(1_500_000);
  const finalRevision = current.timeline.revision;
  expect(exportRequests).toHaveLength(0);

  // Real FFmpeg export of the final mixed GUI/Agent revision, verified with FFprobe and full decode.
  await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  let exportJob: any = null;
  await expect.poll(async () => {
    const w = await workspace(page);
    exportJob = w.jobs.find((job: any) => job.type === "timeline_export" && job.status !== "queued" && job.status !== "running");
    return exportJob?.status;
  }, { timeout: 60_000, intervals: [300, 600, 1000] }).toBe("succeeded");
  expect(exportJob.result.timeline_revision).toBe(finalRevision);
  current = await workspace(page);
  const artifact = current.artifacts.find((item: any) => item.job_id === exportJob.job_id && item.status === "ready");
  expect(artifact).toBeTruthy();
  const download = await page.request.get(artifact.download_url);
  expect(download.status()).toBe(200);
  const bytes = await download.body();
  expect(createHash("sha256").update(bytes).digest("hex")).toBe(artifact.content_hash);
  const outputDir = mkdtempSync(join(tmpdir(), "aiclip-du05-output-"));
  const media = join(outputDir, `du05-final-r${finalRevision}.mp4`);
  writeFileSync(media, bytes);
  const probe = JSON.parse(execFileSync("ffprobe", [
    "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", media,
  ], { encoding: "utf8" }));
  execFileSync("ffmpeg", ["-v", "error", "-xerror", "-i", media, "-f", "null", "-"], { stdio: "pipe" });
  const videoStream = probe.streams.find((stream: any) => stream.codec_type === "video");
  const audioStream = probe.streams.find((stream: any) => stream.codec_type === "audio");
  expect([videoStream.codec_name, videoStream.pix_fmt, videoStream.width, videoStream.height]).toEqual(["h264", "yuv420p", 1280, 720]);
  expect(Number(videoStream.nb_read_frames)).toBe(45);
  expect([audioStream.codec_name, audioStream.sample_rate, audioStream.channels]).toEqual(["aac", "48000", 2]);
  const pixels = execFileSync("ffmpeg", [
    "-v", "error", "-ss", "0.2", "-i", media, "-frames:v", "1", "-vf", "crop=16:16:100:100",
    "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
  ]);
  const means = [0, 1, 2].map((channel) => {
    let sum = 0;
    for (let index = channel; index < pixels.length; index += 3) sum += pixels[index];
    return sum / (16 * 16);
  });
  expect(means[0]).toBeGreaterThan(180);
  expect(means[2]).toBeLessThan(20);
  const pcm = execFileSync("ffmpeg", ["-v", "error", "-i", media, "-ac", "1", "-ar", "48000", "-f", "s16le", "-"]);
  const amplitude = toneAmplitude(pcm, 0.2, 0.4, 1000);
  expect(amplitude).toBeGreaterThan(250);
  expect(exportRequests).toHaveLength(1);
});
