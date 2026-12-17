import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { createProject, registerUser } from "./helpers";

function makeBrowserVideo(name = "browser-sample.mp4") {
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du03-media-"));
  const file = join(directory, name);
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=1",
    "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:duration=1",
    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264",
    "-pix_fmt", "yuv420p", "-c:a", "aac", file,
  ], { stdio: "pipe" });
  const bytes = readFileSync(file);
  return { file, bytes, sha256: createHash("sha256").update(bytes).digest("hex") };
}

function makeBrowserAudio(name = "browser-music.wav") {
  const directory = mkdtempSync(join(tmpdir(), "aiclip-du03-audio-"));
  const file = join(directory, name);
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=1",
    file,
  ], { stdio: "pipe" });
  return { file, bytes: readFileSync(file) };
}

test("upload a real MP4, preview it and recover the Asset after refresh", async ({ page }, testInfo) => {
  const { file, bytes, sha256 } = makeBrowserVideo();

  await registerUser(page);
  let markStaleReady!: () => void;
  const staleReady = new Promise<void>((resolve) => { markStaleReady = resolve; });
  let releaseStale!: () => void;
  const staleRelease = new Promise<void>((resolve) => { releaseStale = resolve; });
  let firstList = true;
  await page.route(/\/api\/projects\/[^/]+\/assets$/, async (route) => {
    if (firstList && route.request().method() === "GET") {
      firstList = false;
      const stale = await route.fetch();
      markStaleReady();
      await staleRelease;
      await route.fulfill({ response: stale });
      return;
    }
    await route.continue();
  });
  const projectId = await createProject(page, "DU03 真实上传", "assets");
  await staleReady;
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(file);
  await expect(page.locator(".upload-progress-item.is-done")).toBeVisible({ timeout: 30_000 });
  // Deliberately deliver the pre-upload empty list after the successful upload.
  releaseStale();
  const card = page.getByRole("button", { name: /browser-sample\.mp4/ });
  await expect(card).toBeVisible({ timeout: 30_000 });
  await expect(card).toContainText(`SHA-256 ${sha256.slice(0, 12)}`);
  await expect(page.locator(".upload-progress-item.is-done")).toContainText("完成");
  const video = page.getByLabel("原片预览 browser-sample.mp4");
  await expect(video).toBeVisible();
  const mediaUrl = await video.getAttribute("src");
  expect(mediaUrl).toContain(`/api/projects/${projectId}/assets/`);

  const full = await page.request.get(mediaUrl!);
  expect(full.status()).toBe(200);
  expect(full.headers()["accept-ranges"]).toBe("bytes");
  expect(await full.body()).toEqual(bytes);
  const range = await page.request.get(mediaUrl!, { headers: { Range: "bytes=0-99" } });
  expect(range.status()).toBe(206);
  expect(await range.body()).toEqual(bytes.subarray(0, 100));
  const head = await page.request.head(mediaUrl!);
  expect(head.status()).toBe(200);
  expect(head.headers()["content-length"]).toBe(String(bytes.length));

  await page.reload();
  await expect(card).toBeVisible();
  await card.click();
  await expect(video).toBeVisible();
  await testInfo.attach("du03-asset-workspace", {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });
});

test("local audio uploads, previews and reaches assessment only as selected music", async ({ page }) => {
  const video = makeBrowserVideo("music-video.mp4");
  const music = makeBrowserAudio();
  await registerUser(page);
  await createProject(page, "DU03 本地配乐", "assets");
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(video.file);
  await expect(page.getByRole("button", { name: /music-video\.mp4/ })).toBeVisible({ timeout: 30_000 });
  await page.getByLabel("上传配乐/音频", { exact: true }).setInputFiles(music.file);
  const musicCard = page.getByRole("button", { name: /browser-music\.wav/ });
  await expect(musicCard).toBeVisible({ timeout: 30_000 });
  await musicCard.click();
  await expect(page.getByLabel("音频预览 browser-music.wav")).toBeVisible();
  await page.getByLabel("本地配乐").selectOption({ label: "browser-music.wav" });
  await page.getByLabel("剪辑目标").fill("用1秒视频验证本地配乐选择");
  await page.getByLabel("目标时长（秒）").fill("1");
  await page.getByRole("button", { name: "开始素材评估" }).click();
  // Reaching this server-side milestone also proves the audio ID was not sent as video input.
  await expect(page.getByRole("button", { name: "确认创作计划" })).toBeVisible({ timeout: 30_000 });
});

test("a lost successful upload response retries with the same key without duplication", async ({ page }) => {
  const { file } = makeBrowserVideo("lost-response.mp4");
  await registerUser(page);
  await createProject(page, "DU03 断线重试", "assets");
  let first = true;
  let firstKey: string | null = null;
  const statuses: number[] = [];
  await page.route(/\/api\/projects\/[^/]+\/assets$/, async (route) => {
    const original = route.request().postDataBuffer() ?? Buffer.alloc(0);
    const body = original.toString("latin1");
    const key = /name="idempotency_key"\r\n\r\n([^\r\n]+)/.exec(body)?.[1];
    const revision = /name="expected_revision"\r\n\r\n([^\r\n]+)/.exec(body)?.[1];
    const contentType = route.request().headers()["content-type"];
    const boundary = /boundary=(.+)$/.exec(contentType)?.[1];
    expect(key).toBeTruthy();
    expect(revision).toBeTruthy();
    expect(boundary).toBeTruthy();
    if (firstKey === null) firstKey = key!;
    else expect(key).toBe(firstKey);
    // Playwright's multipart postData may omit file bytes. Rebuild the equivalent
    // form with the original boundary and the real local file for route.fetch.
    const fileBytes = readFileSync(file);
    const multipart = Buffer.concat([
      Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="expected_revision"\r\n\r\n${revision}\r\n`, "latin1"),
      Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="idempotency_key"\r\n\r\n${key}\r\n`, "latin1"),
      Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="file"; filename="lost-response.mp4"\r\nContent-Type: video/mp4\r\n\r\n`, "latin1"),
      fileBytes,
      Buffer.from(`\r\n--${boundary}--\r\n`, "latin1"),
    ]);
    const response = await route.fetch({
      postData: multipart,
      headers: {
        ...route.request().headers(),
        "content-length": String(multipart.length),
      },
    });
    statuses.push(response.status());
    if (first) {
      first = false;
      // The server committed 201, but the browser receives a network failure.
      await route.abort("failed");
      return;
    }
    await route.fulfill({ response });
  });

  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(file);
  const retry = page.getByRole("button", { name: "重试上传" });
  await expect(retry).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".asset-card")).toHaveCount(0);
  expect(statuses).toEqual([201]);
  await retry.click();
  const card = page.getByRole("button", { name: /lost-response\.mp4/ });
  await expect(card).toBeVisible({ timeout: 30_000 });
  await expect(page.locator(".asset-card")).toHaveCount(1);
  expect(statuses).toEqual([201, 200]);
  await expect(page.locator(".save-state")).toContainText("已保存 · revision 2");
});

test("Chromium completes assessment, approvals, real Worker FFmpeg render and download", async ({ page }, testInfo) => {
  test.setTimeout(90_000);
  const { file } = makeBrowserVideo("workflow.mp4");
  await registerUser(page);
  await createProject(page, "DU03 完整粗剪", "assets");
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(file);
  await expect(page.getByRole("button", { name: /workflow\.mp4/ })).toBeVisible({ timeout: 30_000 });
  // The upload list updates before the workflow receives its workspace snapshot.
  await expect(page.getByText("1 个真实素材", { exact: true })).toBeVisible();
  await page.getByLabel("剪辑目标").fill("用1秒完整展示测试事件");
  await page.getByLabel("目标时长（秒）").fill("1");
  await expect(page.getByLabel("剪辑目标")).toHaveValue("用1秒完整展示测试事件");
  await expect(page.getByRole('button', { name: '开始素材评估' })).toBeEnabled({ timeout: 10_000 }).catch(async (cause) => {
    const state = await page.locator('.assessment-form').getAttribute('data-disabled-reason');
    console.log('Assessment readiness:', state);
    await testInfo.attach('assessment-readiness', { body: state ?? 'form missing', contentType: 'text/plain' });
    throw cause;
  });
  await page.getByRole("button", { name: "开始素材评估" }).click();

  await expect(page.getByRole("button", { name: "确认创作计划" })).toBeVisible({ timeout: 30_000 });
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  await expect(page.getByText("已识别开场、活动经过和结果")).toBeVisible();
  await expect(page.getByText("场地与人物已入场")).toBeVisible();
  await page.getByRole("button", { name: "确认创作计划" }).click();
  await expect(page.getByText("保留完整测试动作")).toBeVisible({ timeout: 30_000 });
  await page.getByRole("button", { name: "确认开剪" }).click();

  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /成片交付/ }).click();
  const artifactVideo = page.getByLabel("当前成功成片");
  await expect(artifactVideo).toBeVisible({ timeout: 30_000 });
  const download = page.getByRole("link", { name: /下载 MP4/ });
  const href = await download.getAttribute("href");
  expect(href).toContain("/api/projects/");
  const full = await page.request.get(href!);
  expect(full.status()).toBe(200);
  expect((await full.body()).length).toBeGreaterThan(1000);
  const partial = await page.request.get(href!, { headers: { Range: "bytes=0-99" } });
  expect(partial.status()).toBe(206);
  await testInfo.attach("du03-real-worker-workflow", {
    body: await page.screenshot({ fullPage: true }),
    contentType: "image/png",
  });
});
