// Independent R-04 R2 Chromium UI probe for legacy subtitle recovery + conflict draft.
// Reviewer-owned script; uses temp data dir and local loopback delayed ASR stub only.
import { spawn, spawnSync, execFileSync } from "node:child_process";
import { createRequire } from "node:module";
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = fileURLToPath(new URL(".", import.meta.url));
const ROOT = fileURLToPath(new URL("../../../../", import.meta.url));
const requireWeb = createRequire(join(ROOT, "web", "package.json"));
const { chromium } = requireWeb("@playwright/test");

const PY = join(ROOT, ".venv", "Scripts", "python.exe");
const BASE = "http://127.0.0.1:18006";
const PROVIDER_HEALTH = "http://127.0.0.1:19092/health";
const dataDir = mkdtempSync(join(tmpdir(), "aiclip-reviewer-r2-ui-"));
const mediaDir = mkdtempSync(join(tmpdir(), "aiclip-reviewer-r2-ui-media-"));
const sourceVideo = join(mediaDir, "source.mp4");
const reportPath = join(HERE, "reviewer-r2-ui-report.json");
const outputMp4 = join(HERE, "reviewer-r2-ui-output.mp4");
const conflictPng = join(HERE, "reviewer-r2-ui-conflict.png");
const finalPng = join(HERE, "reviewer-r2-ui-final.png");

const report = {
  started_utc: new Date().toISOString(),
  base: BASE,
  sha: execFileSync("git", ["rev-parse", "HEAD"], { cwd: ROOT, encoding: "utf8" }).trim(),
  steps: {},
};
const logs = [];
const children = [];

function startChild(label, command, args, env = {}) {
  const child = spawn(command, args, {
    cwd: ROOT,
    env: { ...process.env, PYTHONIOENCODING: "utf-8", ...env },
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });
  children.push({ label, child });
  child.stdout.on("data", (chunk) => {
    const text = chunk.toString();
    logs.push(`[${label}:out] ${text}`);
    if (label === "worker" && text.includes("AIclip worker ready")) workerReady = true;
  });
  child.stderr.on("data", (chunk) => logs.push(`[${label}:err] ${chunk.toString()}`));
  child.on("exit", (code) => logs.push(`[${label}:exit] ${code}`));
  return child;
}

let workerReady = false;
function killTree(pid) {
  try {
    spawnSync("taskkill", ["/pid", String(pid), "/T", "/F"], { stdio: "ignore" });
  } catch {
    // best effort
  }
}

async function waitFor(check, timeoutMs, label, intervalMs = 200) {
  const deadline = Date.now() + timeoutMs;
  let lastError = null;
  while (Date.now() < deadline) {
    try {
      const value = await check();
      if (value) return value;
    } catch (error) {
      lastError = error;
    }
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
  throw new Error(`timeout waiting for ${label}${lastError ? `: ${lastError.message}` : ""}`);
}

async function ui(page, pid) {
  const response = await page.request.get(`${BASE}/api/projects/${pid}/workspace`);
  if (response.status() !== 200) throw new Error(`workspace ${response.status()}: ${await response.text()}`);
  return await response.json();
}

async function main() {
  execFileSync("ffmpeg", [
    "-nostdin", "-v", "error", "-xerror", "-y",
    "-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=1",
    "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=48000:duration=1",
    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
    "-c:a", "aac", sourceVideo,
  ], { stdio: "pipe" });

  startChild("provider", process.execPath, [join(HERE, "reviewer-r2-ui-provider.mjs")]);
  await waitFor(async () => (await fetch(PROVIDER_HEALTH)).ok, 10000, "provider health");
  const env = {
    AICLIP_DATA_DIR: dataDir,
    AICLIP_SECURE_COOKIES: "0",
    AICLIP_BUILD_COMMIT: `reviewer-r2-${report.sha.slice(0, 7)}`,
    DASHSCOPE_API_KEY: "reviewer-offline-key",
    AICLIP_API_URL: "http://127.0.0.1:19092/analysis",
    AICLIP_ASR_API_URL: "http://127.0.0.1:19092/asr",
    AICLIP_PROVIDER_ALLOW_LOOPBACK: "1",
    AICLIP_JOB_HEARTBEAT_SECONDS: "0.1",
    AICLIP_JOB_LEASE_SECONDS: "10",
    AICLIP_WORKER_POLL_SECONDS: "0.05",
  };
  startChild("api", PY, [
    "-m", "uvicorn", "server.app:app", "--host", "127.0.0.1", "--port", "18006",
  ], env);
  await waitFor(async () => (await fetch(`${BASE}/api/health`)).ok, 20000, "API health");
  startChild("worker", PY, ["-m", "server.worker"], env);
  await waitFor(async () => workerReady, 10000, "worker ready");

  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  const page = await context.newPage();
  const pageErrors = [];
  page.on("pageerror", (error) => pageErrors.push(String(error)));
  try {
    const username = `r2ui-${crypto.randomUUID().slice(0, 8)}`;
    await page.goto(`${BASE}/register`);
    await page.getByLabel("用户名", { exact: true }).fill(username);
    await page.getByLabel("密码", { exact: true }).fill("aiclipE2E2026safe");
    await page.getByRole("button", { name: "注册并登录" }).click();
    await page.getByRole("heading", { name: /把零散的素材/ }).waitFor({ timeout: 15000 });

    await page.getByLabel("素材项目名称", { exact: true }).fill("R2 字幕恢复真实UI探针");
    await page.getByRole("button", { name: /整理素材/ }).click();
    await page.waitForURL(/\/projects\/[^/]+\/workspace\/assets$/, { timeout: 15000 });
    const pid = /\/projects\/([^/]+)\/workspace\//.exec(page.url())[1];
    await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(sourceVideo);
    await page.getByRole("button", { name: /source\.mp4/ }).waitFor({ timeout: 30000 });
    const wsBefore = await ui(page, pid);
    const video = wsBefore.assets.find((asset) => asset.media_type === "video");
    if (!video) throw new Error("uploaded video asset missing");

    const seedOutput = execFileSync(PY, [
      join(HERE, "reviewer-r2-ui-seed.py"), dataDir, pid, video.asset_id, video.content_hash,
    ], { cwd: ROOT, encoding: "utf8" });
    report.steps.seed = JSON.parse(seedOutput.trim().split(/\r?\n/).at(-1));

    // Deep-link into editing: stage reconcile + timeline lazy migration must serialize.
    await page.goto(`${BASE}/projects/${pid}/workspace/editing`);
    await page.getByRole("heading", { name: "智能剪辑", level: 1 }).waitFor({ timeout: 15000 });
    await page.getByRole("heading", { name: "多轨时间轴" }).waitFor({ timeout: 15000 });
    const recoveryRegion = page.getByRole("region", { name: "旧计划字幕恢复" });
    await recoveryRegion.waitFor({ timeout: 15000 });
    const exportButton = page.getByRole("button", { name: /导出当前 Timeline/ });
    const recoveryButton = recoveryRegion.getByRole("button", { name: "恢复旧计划字幕" });
    await waitFor(async () => !(await exportButton.isDisabled()), 1, "initial disabled check").catch(() => null);
    report.steps.pending_ui = {
      region_visible: await recoveryRegion.isVisible(),
      export_disabled: await exportButton.isDisabled(),
      export_title: await exportButton.getAttribute("title"),
      text: (await recoveryRegion.innerText()).replace(/\s+/g, " ").trim(),
      save_error_count: await page.locator(".save-error").count(),
      workflow_error_count: await page.locator(".workflow-error").count(),
    };

    // Draft edit then click recovery before cut approval -> explicit 409 + draft preserved.
    await page.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }).click();
    const endInput = page.getByLabel("到（秒）");
    await endInput.fill("0.5");
    await recoveryButton.click();
    await page.getByRole("alert").filter({ hasText: "请先在素材准备确认开剪" }).waitFor({ timeout: 10000 });
    const alertText = (await page.getByRole("alert").first().innerText()).replace(/\s+/g, " ").trim();
    report.steps.unapproved_409 = {
      alert: alertText,
      draft_value: await endInput.inputValue(),
      region_still_visible: await recoveryRegion.isVisible(),
      export_disabled: await exportButton.isDisabled(),
    };

    // Approve cut (starts real delayed ASR job), then save the trim while ASR runs -> conflict.
    await page.getByRole("button", { name: "确认开剪" }).click();
    const saveTrim = page.getByRole("button", { name: "保存裁切" });
    await waitFor(async () => !(await saveTrim.isDisabled()), 10000, "save trim enabled after approve");
    await saveTrim.click();
    await page.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }).filter({ hasText: "0.500s" }).waitFor({ timeout: 15000 });
    const failed = await waitFor(async () => {
      const ws = await ui(page, pid);
      const job = ws.jobs.find((item) => item.type === "timeline_subtitles" && item.status === "failed");
      return job && job.error_code === "timeline_conflict" ? { timeline: ws.timeline, job } : null;
    }, 15000, "original subtitle job timeline_conflict");
    const conflictState = {
      job_status: failed.job.status,
      job_error: failed.job.error_code,
      timeline_revision: failed.timeline.revision,
      pending: failed.timeline.metadata?.legacy_subtitles_pending,
      video_clip: failed.timeline.tracks.find((t) => t.role === "video").clips[0],
      subtitle_count: failed.timeline.tracks.find((t) => t.role === "subtitle").clips.length,
    };
    await page.screenshot({ path: conflictPng, fullPage: true });
    await page.waitForTimeout(1300); // let UI poll reflect failure state
    report.steps.conflict_ui = {
      ...conflictState,
      region_visible: await recoveryRegion.isVisible(),
      export_disabled: await exportButton.isDisabled(),
      recovery_enabled: !(await recoveryButton.isDisabled()),
      save_error_count: await page.locator(".save-error").count(),
      subtitle_clip_present_ui: await page.getByRole("button", { name: /字幕 S1 UI recovered dialogue/ }).count(),
    };

    // Explicit UI recovery against current revision 2.
    await recoveryButton.click();
    await page.getByRole("status").filter({ hasText: "已排队恢复旧计划字幕任务" }).waitFor({ timeout: 10000 });
    await waitFor(async () => (await recoveryRegion.count()) === 0 && !(await exportButton.isDisabled()), 20000, "UI recovery completion", 300);
    const wsRecovered = await ui(page, pid);
    report.steps.recovered_ui = {
      timeline_revision: wsRecovered.timeline.revision,
      pending: wsRecovered.timeline.metadata?.legacy_subtitles_pending,
      video_clip: {
        source_in: wsRecovered.timeline.tracks.find((t) => t.role === "video").clips[0].source_in,
        source_out: wsRecovered.timeline.tracks.find((t) => t.role === "video").clips[0].source_out,
        duration_us: wsRecovered.timeline.tracks.find((t) => t.role === "video").clips[0].duration_us,
      },
      subtitles: wsRecovered.timeline.tracks.find((t) => t.role === "subtitle").clips.map((c) => ({ text: c.text, start: c.timeline_start, dur: c.duration_us })),
      recovery_region_count: await recoveryRegion.count(),
      export_disabled: await exportButton.isDisabled(),
      ui_subtitle_button: await page.getByRole("button", { name: /字幕 S1 UI recovered dialogue/ }).count(),
      ui_trimmed_label: (await page.getByRole("button", { name: /视频 V1 source\.mp4 0\.000秒/ }).innerText()).replace(/\s+/g, " ").trim(),
      save_error_count: await page.locator(".save-error").count(),
      workflow_error_count: await page.locator(".workflow-error").count(),
      stage_nav_enabled: !(await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /素材准备/ }).isDisabled()),
    };

    // Wait auto continuation render/recovery jobs to settle, then explicit manual export.
    await waitFor(async () => {
      const ws = await ui(page, pid);
      return ws.jobs.filter((j) => j.type === "timeline_subtitles" || j.type === "render").every((j) => !["queued", "running"].includes(j.status));
    }, 30000, "continuation jobs settled");
    const beforeExport = await ui(page, pid);
    const oldJobs = new Set(beforeExport.jobs.map((j) => j.job_id));
    await exportButton.click();
    const exported = await waitFor(async () => {
      const ws = await ui(page, pid);
      const job = ws.jobs.find((j) => j.type === "timeline_export" && !oldJobs.has(j.job_id));
      if (!job) return null;
      if (job.status === "failed") throw new Error(`timeline export failed: ${job.error_code}`);
      return job.status === "succeeded" ? { ws, job } : null;
    }, 45000, "manual timeline_export succeeded", 400);
    const artifact = exported.ws.artifacts.find((a) => a.job_id === exported.job.job_id && a.current);
    if (!artifact) throw new Error("current artifact missing");
    const download = await page.request.get(`${BASE}${artifact.download_url}`);
    if (download.status() !== 200) throw new Error(`download ${download.status()}`);
    const bytes = await download.body();
    writeFileSync(outputMp4, bytes);
    const probe = JSON.parse(execFileSync("ffprobe", [
      "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", outputMp4,
    ], { encoding: "utf8" }));
    execFileSync("ffmpeg", ["-v", "error", "-xerror", "-i", outputMp4, "-f", "null", "-"], { stdio: "pipe" });
    const v = probe.streams.find((s) => s.codec_type === "video");
    const a = probe.streams.find((s) => s.codec_type === "audio");
    await page.screenshot({ path: finalPng, fullPage: true });
    report.steps.export = {
      job_status: exported.job.status,
      timeline_revision: exported.job.result?.timeline_revision,
      vtt: exported.job.result?.subtitles_vtt,
      artifact_current: artifact.current,
      download_status: download.status(),
      size_bytes: bytes.length,
      video: { codec: v.codec_name, pix_fmt: v.pix_fmt, width: v.width, height: v.height, fps: v.r_frame_rate, frames: v.nb_read_frames, duration: v.duration },
      audio: { codec: a.codec_name, sample_rate: a.sample_rate, channels: a.channels, duration: a.duration },
      decode_ok: true,
      output_file: outputMp4,
      screenshot: finalPng,
    };
    report.steps.final_ui = {
      recovery_region_count: await recoveryRegion.count(),
      export_enabled: !(await exportButton.isDisabled()),
      save_error_count: await page.locator(".save-error").count(),
      workflow_error_count: await page.locator(".workflow-error").count(),
      page_errors: pageErrors,
      url: page.url(),
    };
    report.result = "passed";
  } catch (error) {
    report.result = "failed";
    report.error = String(error?.stack || error);
    try { await page.screenshot({ path: join(HERE, "reviewer-r2-ui-failure.png"), fullPage: true }); } catch {}
  } finally {
    await browser.close().catch(() => undefined);
    for (const { child } of children.reverse()) {
      if (child.pid) killTree(child.pid);
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
    try { rmSync(dataDir, { recursive: true, force: true }); } catch {}
    try { rmSync(mediaDir, { recursive: true, force: true }); } catch {}
    report.ended_utc = new Date().toISOString();
    report.logs = report.result === "failed" ? logs.slice(-80) : undefined;
    writeFileSync(reportPath, JSON.stringify(report, null, 2), "utf8");
    console.log(JSON.stringify(report, null, 2));
  }
}

await main();
