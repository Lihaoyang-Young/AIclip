#!/usr/bin/env node
/* DU-03 explicit real-provider browser acceptance. Never reads Provider credentials. */
import { createHash, randomUUID } from "node:crypto";
import { execFileSync } from "node:child_process";
import { appendFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { isAbsolute, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const BASE_URL = process.env.AICLIP_REAL_WEB_URL || "http://127.0.0.1:5173";
const SAMPLE_ROOT = process.env.AICLIP_REAL_SAMPLE_ROOT
  || "D:\\dev\\projects\\AIclip\\samples\\public-acceptance";
const mode = process.argv[2] || "s1";
if (!["s1", "s2"].includes(mode)) throw new Error("Usage: node scripts/du03_real_acceptance.mjs s1|s2 <run-directory>");
const runDirectory = resolve(process.argv[3] || `runtime/du03-real-acceptance/${mode}-${Date.now()}`);
const repository = fileURLToPath(new URL("..", import.meta.url));
const runtimeRoot = resolve(repository, "runtime");
const runRelative = relative(runtimeRoot, runDirectory);
if (!runRelative || runRelative.startsWith("..") || isAbsolute(runRelative)) {
  throw new Error("Real acceptance output must be a subdirectory of the ignored repository runtime/");
}
const base = new URL(BASE_URL);
if (!["127.0.0.1", "localhost", "::1"].includes(base.hostname) || base.protocol !== "http:") {
  throw new Error("Real acceptance is restricted to a local HTTP development entry");
}
// Keep argument and safety validation independent of browser dependency loading.
const { chromium } = await import("../web/node_modules/playwright/index.mjs");
mkdirSync(runDirectory, { recursive: true });
const eventsPath = resolve(runDirectory, "browser-events.jsonl");
const startedAt = new Date().toISOString();
const commit = execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim();
const password = `Local-${randomUUID()}-Safe9`;
const username = `real-${mode}-${randomUUID().replaceAll("-", "").slice(0, 12)}`;
let browser;
let page;
let projectId;
let currentJobId;

function writeJson(name, value) {
  writeFileSync(resolve(runDirectory, name), `${JSON.stringify(value, null, 2)}\n`, "utf8");
}
function log(event, detail = {}) {
  const row = { at: new Date().toISOString(), event, ...detail };
  appendFileSync(eventsPath, `${JSON.stringify(row)}\n`, "utf8");
  console.log(JSON.stringify(row));
}
function sha256(bytes) {
  return createHash("sha256").update(bytes).digest("hex");
}
async function workspace() {
  const response = await page.request.get(`/api/projects/${projectId}/workspace`);
  if (response.status() !== 200) throw new Error(`Workspace HTTP ${response.status()}`);
  return await response.json();
}
async function saveWorkspace(name) {
  const value = await workspace();
  writeJson(name, value);
  return value;
}
async function waitForJob(jobId, expected, timeoutMs = 900_000) {
  const deadline = Date.now() + timeoutMs;
  let last = "";
  while (Date.now() < deadline) {
    const state = await workspace();
    const job = state.jobs.find((item) => item.job_id === jobId);
    if (!job) throw new Error(`Job ${jobId} is not visible in its owning project`);
    const marker = `${job.status}/${job.progress}/${job.error_code || ""}`;
    if (marker !== last) {
      last = marker;
      log("job", { jobId, type: job.type, status: job.status, progress: job.progress, errorCode: job.error_code });
    }
    if (job.status === expected) return { job, workspace: state };
    if (["failed", "cancelled", "interrupted"].includes(job.status)) {
      writeJson(`failure-${job.type}-${job.job_id}.json`, state);
      throw new Error(`${job.type} ${job.status}: ${job.error_code || "unknown"}: ${job.error_message || ""}`);
    }
    if (expected === "succeeded" && job.status === "waiting_approval") {
      throw new Error(`${job.type} unexpectedly requires another approval`);
    }
    await page.waitForTimeout(2000);
  }
  throw new Error(`Timed out waiting for ${jobId} to become ${expected}`);
}
async function stage(name) {
  const labels = { assets: /素材准备/, editing: /智能剪辑/, delivery: /成片交付/ };
  await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: labels[name] }).click();
  await page.waitForURL(new RegExp(`/workspace/${name}$`));
  await page.locator(".save-state").filter({ hasText: "已保存" }).waitFor({ timeout: 30_000 });
}
async function screenshot(name) {
  await page.screenshot({ path: resolve(runDirectory, name), fullPage: true });
}
async function submitAssessment() {
  const responsePromise = page.waitForResponse((response) => (
    response.url().includes(`/api/projects/${projectId}/assessment-jobs`) && response.request().method() === "POST"
  ));
  const button = page.locator(".assessment-form button[type=submit]");
  await button.click();
  const response = await responsePromise;
  if (response.status() !== 201) throw new Error(`Assessment creation HTTP ${response.status()}`);
  const payload = await response.json();
  if (!payload.created) throw new Error("A new assessment key unexpectedly replayed an old Job");
  currentJobId = payload.job.job_id;
  log("assessment_submitted", { jobId: currentJobId });
  return payload.job;
}
async function registerAndCreate(projectName) {
  await page.goto("/register");
  await page.getByLabel("用户名", { exact: true }).fill(username);
  await page.getByLabel("密码", { exact: true }).fill(password);
  await page.getByRole("button", { name: "注册并登录" }).click();
  await page.getByRole("heading", { name: /把零散的素材/ }).waitFor({ timeout: 30_000 });
  await page.getByLabel("素材项目名称", { exact: true }).fill(projectName);
  await page.getByRole("button", { name: /整理素材/ }).click();
  await page.waitForURL(/\/projects\/[^/]+\/workspace\/assets$/);
  projectId = /\/projects\/([^/]+)\/workspace\//.exec(page.url())[1];
  await page.locator(".save-state").filter({ hasText: "已保存" }).waitFor({ timeout: 30_000 });
  log("project_created", { projectId, username });
}
async function uploadVideos(relativePaths) {
  const paths = relativePaths.map((name) => resolve(SAMPLE_ROOT, name));
  const expected = paths.map((path) => {
    const bytes = readFileSync(path);
    return { path, name: path.split(/[\\/]/).at(-1), bytes: bytes.length, sha256: sha256(bytes) };
  });
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(paths);
  await page.locator(".asset-card").nth(paths.length - 1).waitFor({ timeout: 180_000 });
  await page.locator(".upload-progress-item.is-done").nth(paths.length - 1).waitFor({ timeout: 180_000 });
  const state = await saveWorkspace(`assets-${paths.length}.json`);
  const videos = state.assets.filter((asset) => asset.media_type === "video");
  if (videos.length !== paths.length) throw new Error(`Expected ${paths.length} videos, got ${videos.length}`);
  for (let index = 0; index < paths.length; index += 1) {
    const asset = videos[index];
    if (asset.display_name !== expected[index].name || asset.content_hash !== expected[index].sha256
      || asset.size_bytes !== expected[index].bytes) {
      throw new Error(`Asset identity mismatch at index ${index}`);
    }
    const media = await page.request.get(asset.media_url);
    const downloaded = await media.body();
    if (media.status() !== 200 || sha256(downloaded) !== expected[index].sha256) {
      throw new Error(`Original media round-trip failed at index ${index}`);
    }
    const range = await page.request.get(asset.media_url, { headers: { Range: "bytes=0-99" } });
    if (range.status() !== 206 || !Buffer.from(await range.body()).equals(readFileSync(paths[index]).subarray(0, 100))) {
      throw new Error(`Original media Range failed at index ${index}`);
    }
  }
  log("assets_verified", { projectId, assets: videos.map((asset) => ({
    assetId: asset.asset_id, name: asset.display_name, hash: asset.content_hash, bytes: asset.size_bytes,
  })) });
  return { state, expected };
}

async function runS1() {
  const prompt = "Use video_01 from 19 seconds onward as venue setup, then video_02 for the match and video_03 for the result. Keep original audio and exclude the earlier award.";
  const goal = "制作38秒机器人比赛短片：先交代场地/现场，再展示机器人比赛过程，最后呈现可见最终比分或结果；保留原声并烧录真实识别字幕。";
  await registerAndCreate(`DU-03 真实验收 S1 ${startedAt.slice(0, 10)}`);
  const uploaded = await uploadVideos(["S1/01-context.mp4", "S1/02-match.mp4", "S1/03-result.mp4"]);
  await page.getByLabel("剪辑目标", { exact: true }).fill(goal);
  await page.getByLabel("自定义提示词（可选）", { exact: true }).fill(prompt);
  await page.getByLabel("目标时长（秒）", { exact: true }).fill("38");
  await page.locator(".workflow-form-grid select").selectOption("collaborative");
  await page.getByLabel("烧录字幕", { exact: true }).check();
  await page.getByLabel("保留原声", { exact: true }).check();
  await page.getByLabel("基础淡黑", { exact: true }).uncheck();
  writeJson("frozen-s1-request.json", {
    commit, startedAt, baseUrl: BASE_URL, projectId, goal, targetSeconds: 38,
    prompt, promptSha256: sha256(Buffer.from(prompt)), skillId: "campus", mode: "collaborative",
    renderOptions: { subtitles: true, keepOriginal: true, fade: false, music: null },
    inputs: uploaded.expected.map(({ path, ...item }) => item),
  });
  await screenshot("00-s1-uploaded.png");

  const first = await submitAssessment();
  const firstResult = await waitForJob(first.job_id, "waiting_approval");
  if (firstResult.job.result?.provider_calls !== 1 || firstResult.job.result?.cached !== false) {
    throw new Error(`First real assessment did not record exactly one uncached call: ${JSON.stringify(firstResult.job.result)}`);
  }
  writeJson("s1-assessment-first.json", firstResult.workspace);
  log("real_assessment_completed", { jobId: first.job_id, result: firstResult.job.result });

  // Reopen the same persisted project and repeat the still-active request. The
  // contract deduplicates this as the same Job; this is not mislabelled as a
  // cache lookup. It must add neither a Job nor a real Provider call.
  await page.reload();
  await page.locator(".assessment-form").waitFor({ timeout: 30_000 });
  const replayResponsePromise = page.waitForResponse((response) => (
    response.url().includes(`/api/projects/${projectId}/assessment-jobs`) && response.request().method() === "POST"
  ));
  await page.locator(".assessment-form button[type=submit]").click();
  const replayResponse = await replayResponsePromise;
  if (replayResponse.status() !== 200) throw new Error(`Active assessment replay HTTP ${replayResponse.status()}`);
  const replayPayload = await replayResponse.json();
  if (replayPayload.created !== false || replayPayload.job.job_id !== first.job_id) {
    throw new Error("Active same-input replay did not return the original assessment Job");
  }
  const secondResult = await waitForJob(first.job_id, "waiting_approval");
  if (secondResult.job.result?.provider_calls !== 1 || secondResult.job.result?.cached !== false
    || secondResult.workspace.jobs.filter((job) => job.type === "assessment").length !== 1) {
    throw new Error(`Active real replay added work or calls: ${JSON.stringify(secondResult.job.result)}`);
  }
  writeJson("s1-assessment-replay.json", secondResult.workspace);
  log("real_repeat_dedup_verified", { jobId: first.job_id, result: secondResult.job.result });

  await stage("editing");
  await page.locator(".creation-plan").waitFor({ timeout: 30_000 });
  await screenshot("01-s1-creation-plan.png");
  const approvalResponse = page.waitForResponse((response) => response.url().includes("/plan-approvals") && response.request().method() === "POST");
  await page.getByRole("button", { name: "确认创作计划", exact: true }).click();
  if ((await approvalResponse).status() !== 200) throw new Error("Creation approval failed");
  const selection = secondResult.workspace.jobs.find((job) => job.type === "selection");
  // The approval response creates the selection; refresh to obtain its persisted ID.
  const afterCreation = await workspace();
  const selectionJob = afterCreation.jobs.find((job) => job.type === "selection" && job.status !== "cancelled");
  if (!selectionJob) throw new Error("Creation approval did not queue selection");
  currentJobId = selectionJob.job_id;
  const selected = await waitForJob(selectionJob.job_id, "waiting_approval");
  if (selected.job.result?.cached !== false
    || !Number.isInteger(selected.job.result?.provider_calls)
    || selected.job.result.provider_calls < 1 || selected.job.result.provider_calls > 4) {
    throw new Error(`Real selection violated the inspect/assemble call contract: ${JSON.stringify(selected.job.result)}`);
  }
  if (!selected.workspace.edit_plan?.clips?.length) throw new Error("Real selection has no clips");
  writeJson("s1-selection.json", selected.workspace);
  await page.locator(".edit-plan").waitFor({ timeout: 30_000 });
  await screenshot("02-s1-edit-plan.png");

  const cutApproval = page.waitForResponse((response) => response.url().includes("/plan-approvals") && response.request().method() === "POST");
  await page.getByRole("button", { name: "确认开剪", exact: true }).click();
  if ((await cutApproval).status() !== 200) throw new Error("Cut approval failed");
  const renderJob = (await workspace()).jobs.find((job) => job.type === "render" && job.status !== "cancelled");
  if (!renderJob) throw new Error("Cut approval did not queue render");
  currentJobId = renderJob.job_id;
  const rendered = await waitForJob(renderJob.job_id, "succeeded", 1_200_000);
  const artifact = rendered.workspace.artifacts.find((item) => item.current)
    || rendered.workspace.artifacts.find((item) => item.artifact_id === rendered.workspace.last_success_artifact_id);
  if (!artifact || artifact.status !== "ready") throw new Error("No current ready real Artifact");
  writeJson("s1-rendered.json", rendered.workspace);
  await stage("delivery");
  await page.getByLabel("当前成功成片", { exact: true }).waitFor({ timeout: 30_000 });
  const videoMetadata = await page.getByLabel("当前成功成片", { exact: true }).evaluate(async (video) => {
    if (video.readyState < 1) await new Promise((resolve, reject) => {
      video.addEventListener("loadedmetadata", resolve, { once: true });
      video.addEventListener("error", () => reject(new Error("Browser video metadata failed")), { once: true });
    });
    return { duration: video.duration, videoWidth: video.videoWidth, videoHeight: video.videoHeight, readyState: video.readyState };
  });
  const download = await page.request.get(artifact.download_url);
  const bytes = await download.body();
  if (download.status() !== 200 || bytes.length !== artifact.size_bytes || sha256(bytes) !== artifact.content_hash) {
    throw new Error("Real Artifact full download/hash mismatch");
  }
  const outputPath = resolve(runDirectory, "S1-real.mp4");
  writeFileSync(outputPath, bytes);
  const partial = await page.request.get(artifact.download_url, { headers: { Range: "bytes=0-99" } });
  if (partial.status() !== 206 || !Buffer.from(await partial.body()).equals(bytes.subarray(0, 100))) {
    throw new Error("Real Artifact Range download mismatch");
  }
  await screenshot("03-s1-delivery.png");

  // The first assessment has completed after its approval, so an identical new
  // request now exercises the persisted parsed-result cache rather than active
  // Job deduplication. It must not call Qwen or damage the last good Artifact.
  await stage("assets");
  const cached = await submitAssessment();
  const cachedResult = await waitForJob(cached.job_id, "waiting_approval");
  if (cachedResult.job.result?.cached !== true || cachedResult.job.result?.provider_calls !== 0) {
    throw new Error(`Completed real assessment was not served from cache: ${JSON.stringify(cachedResult.job.result)}`);
  }
  if (cached.job_id === first.job_id) throw new Error("Completed-input cache check reused the old Job");
  const cachedArtifact = cachedResult.workspace.artifacts.find((item) => item.artifact_id === artifact.artifact_id);
  if (!cachedArtifact || cachedArtifact.status !== "ready"
    || cachedResult.workspace.last_success_artifact_id !== artifact.artifact_id) {
    throw new Error("Real cache check damaged the last successful Artifact");
  }
  const cachedDownload = await page.request.get(artifact.download_url);
  if (cachedDownload.status() !== 200 || sha256(await cachedDownload.body()) !== artifact.content_hash) {
    throw new Error("Last successful Artifact changed after the cache check");
  }
  writeJson("s1-assessment-cache-after-success.json", cachedResult.workspace);
  log("real_completed_cache_verified", { jobId: cached.job_id, result: cachedResult.job.result });
  await stage("delivery");
  await page.getByLabel("当前成功成片", { exact: true }).waitFor({ timeout: 30_000 });
  await screenshot("04-s1-delivery-after-cache.png");

  const summary = {
    status: "browser_path_complete_pending_media_and_human_review",
    mode, commit, startedAt, finishedAt: new Date().toISOString(), projectId,
    jobs: { assessment: first.job_id, cachedAssessment: cached.job_id, selection: selectionJob.job_id, render: renderJob.job_id },
    artifact: { ...artifact, localFile: "S1-real.mp4" },
    videoMetadata,
    providerCallsRecordedByJobs: {
      assessment: firstResult.job.result.provider_calls,
      selection: selected.job.result.provider_calls,
    },
    renderResult: rendered.job.result,
  };
  writeJson("s1-summary.json", summary);
  log("s1_complete", { projectId, artifactId: artifact.artifact_id, bytes: bytes.length, sha256: artifact.content_hash });
}

async function runS2() {
  const goal = "制作30秒机器人活动纪录，交代采访与场馆，并展示机器人抓取或搬运等实际操作近景及同期声；缺少的操作特写必须明确标为缺口，不得虚构。";
  await registerAndCreate(`DU-03 真实验收 S2 ${startedAt.slice(0, 10)}`);
  const firstUpload = await uploadVideos(["S2/01-interview.mp4", "S2/02-venue.mp4"]);
  const firstIds = firstUpload.state.assets.filter((asset) => asset.media_type === "video").map((asset) => ({
    assetId: asset.asset_id, hash: asset.content_hash,
  }));
  await page.getByLabel("剪辑目标", { exact: true }).fill(goal);
  await page.getByLabel("目标时长（秒）", { exact: true }).fill("30");
  await page.locator(".workflow-form-grid select").selectOption("collaborative");
  await page.getByLabel("烧录字幕", { exact: true }).uncheck();
  await page.getByLabel("保留原声", { exact: true }).check();
  await page.getByLabel("基础淡黑", { exact: true }).uncheck();
  writeJson("frozen-s2-request.json", {
    commit, startedAt, baseUrl: BASE_URL, projectId, goal, targetSeconds: 30,
    prompt: null, skillId: "campus", mode: "collaborative",
    renderOptions: { subtitles: false, keepOriginal: true, fade: false, music: null },
    firstInputs: firstUpload.expected.map(({ path, ...item }) => item),
  });
  const first = await submitAssessment();
  const firstResult = await waitForJob(first.job_id, "waiting_approval");
  if (firstResult.job.result?.provider_calls !== 1 || firstResult.job.result?.cached !== false) {
    throw new Error(`S2 first assessment did not record one real call: ${JSON.stringify(firstResult.job.result)}`);
  }
  writeJson("s2-before-pickup.json", firstResult.workspace);
  await stage("editing");
  await page.locator(".creation-plan").waitFor({ timeout: 30_000 });
  await screenshot("01-s2-before-pickup.png");
  await stage("assets");

  // Append only the pickup; existing Asset IDs and hashes must remain stable.
  await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(resolve(SAMPLE_ROOT, "S2/03-pickup.mp4"));
  await page.locator(".asset-card").nth(2).waitFor({ timeout: 180_000 });
  const withPickup = await saveWorkspace("s2-assets-after-pickup.json");
  const videos = withPickup.assets.filter((asset) => asset.media_type === "video");
  if (videos.length !== 3) throw new Error(`S2 expected three Assets after pickup, got ${videos.length}`);
  for (let index = 0; index < 2; index += 1) {
    if (videos[index].asset_id !== firstIds[index].assetId || videos[index].content_hash !== firstIds[index].hash) {
      throw new Error(`S2 existing Asset identity changed at ${index}`);
    }
  }
  const pickupBytes = readFileSync(resolve(SAMPLE_ROOT, "S2/03-pickup.mp4"));
  if (videos[2].content_hash !== sha256(pickupBytes) || videos[2].display_name !== "03-pickup.mp4") {
    throw new Error("S2 pickup Asset identity mismatch");
  }
  const second = await submitAssessment();
  const secondResult = await waitForJob(second.job_id, "waiting_approval");
  if (secondResult.job.result?.provider_calls !== 1 || secondResult.job.result?.cached !== false) {
    throw new Error(`S2 changed media did not invalidate cache: ${JSON.stringify(secondResult.job.result)}`);
  }
  const old = secondResult.workspace.jobs.find((job) => job.job_id === first.job_id);
  if (old?.status !== "cancelled" || old.error_code !== "superseded") {
    throw new Error("S2 first assessment was not superseded");
  }
  writeJson("s2-after-pickup.json", secondResult.workspace);
  await stage("editing");
  await page.locator(".creation-plan").waitFor({ timeout: 30_000 });
  await screenshot("02-s2-after-pickup.png");
  const summary = {
    status: "browser_assessments_complete_pending_gap_and_human_review",
    mode, commit, startedAt, finishedAt: new Date().toISOString(), projectId,
    jobs: { beforePickup: first.job_id, afterPickup: second.job_id },
    firstAssets: firstIds,
    afterAssets: videos.map((asset) => ({ assetId: asset.asset_id, hash: asset.content_hash, name: asset.display_name })),
    beforePlan: firstResult.workspace.creation_plan,
    afterPlan: secondResult.workspace.creation_plan,
    providerCallsRecordedByJobs: firstResult.job.result.provider_calls + secondResult.job.result.provider_calls,
  };
  writeJson("s2-summary.json", summary);
  log("s2_complete", { projectId, firstJobId: first.job_id, secondJobId: second.job_id });
}

try {
  browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ baseURL: BASE_URL, viewport: { width: 1440, height: 1000 } });
  page = await context.newPage();
  page.setDefaultTimeout(60_000);
  page.on("console", (message) => {
    if (message.type() === "error") log("browser_console_error", { text: message.text().slice(0, 1000) });
  });
  page.on("pageerror", (error) => log("browser_page_error", { message: error.message.slice(0, 1000) }));
  const health = await page.request.get("/api/health");
  if (health.status() !== 200) throw new Error(`API health HTTP ${health.status()}`);
  if (mode === "s1") await runS1();
  else await runS2();
} catch (error) {
  const detail = { message: error instanceof Error ? error.message : String(error), projectId, jobId: currentJobId };
  writeJson("failure.json", detail);
  if (page) {
    try { await screenshot("failure.png"); } catch { /* preserve original failure */ }
    try { if (projectId) await saveWorkspace("failure-workspace.json"); } catch { /* preserve original failure */ }
  }
  log("acceptance_failed", detail);
  console.error(`DU-03 real acceptance failed: ${detail.message}`);
  process.exitCode = 1;
} finally {
  if (browser) await browser.close();
}
