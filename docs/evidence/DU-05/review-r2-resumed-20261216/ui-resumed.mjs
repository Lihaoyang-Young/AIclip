// E7 UI impact check, not a production Provider acceptance run.
// Real React/FastAPI/worker/SQLite/loopback HTTP; inject exactly one mixed
// workspace response shaped like the independently confirmed backend race.
import { spawn, spawnSync } from "node:child_process";
import { createServer as httpServer } from "node:http";
import { createServer as netServer } from "node:net";
import { mkdirSync, openSync, closeSync, readFileSync, writeFileSync } from "node:fs";
import { resolve, join } from "node:path";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const ROOT = resolve(fileURLToPath(new URL("../../../../", import.meta.url)));
const OUT = fileURLToPath(new URL(".", import.meta.url));
const { chromium, expect } = createRequire(join(ROOT, "web/package.json"))("@playwright/test");
const RUN = join(ROOT, "runtime/u");
mkdirSync(RUN, { recursive: true });
const env = { ...process.env };
for (const k of Object.keys(env)) if (k.startsWith("AICLIP_") || k === "DASHSCOPE_API_KEY") delete env[k];
const port = await new Promise((ok) => {
  const s = netServer(); s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => ok(p)); });
});
const base = `http://127.0.0.1:${port}`;
let commands = [];
const provider = httpServer((req, res) => {
  req.resume();
  req.on("end", () => {
    const body = JSON.stringify({ choices: [{ message: { content: JSON.stringify({ summary: "E7 UI", commands }) } }] });
    res.writeHead(200, { "Content-Type": "application/json" }); res.end(body);
  });
});
await new Promise((ok) => provider.listen(0, "127.0.0.1", ok));
Object.assign(env, {
  AICLIP_DATA_DIR: join(RUN, "data"), AICLIP_SECURE_COOKIES: "0",
  AICLIP_PROVIDER_ALLOW_LOOPBACK: "1", DASHSCOPE_API_KEY: "resumed-dummy",
  AICLIP_API_URL: `http://127.0.0.1:${provider.address().port}/analysis`,
  AICLIP_WORKER_POLL_SECONDS: "0.05", PYTHONUTF8: "1", PYTHONDONTWRITEBYTECODE: "1",
});
const children = [], fds = [];
function start(name, args) {
  const fd = openSync(join(RUN, name + ".log"), "w"); fds.push(fd);
  const p = spawn("C:/Users/lpp/AppData/Local/Temp/opencode/AIclip-phase3-du05/.venv/Scripts/python.exe", args, { cwd: ROOT, env, stdio: ["ignore", fd, fd] });
  children.push(p); return p;
}
start("server", ["-m", "uvicorn", "server.app:app", "--host", "127.0.0.1", "--port", String(port), "--log-level", "warning"]);
let browser;
try {
  await expect.poll(async () => { try { return (await fetch(base + "/api/health")).status; } catch { return 0; } }, { timeout: 15000 }).toBe(200);
  browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const r = await ctx.request.post(base + "/api/auth/register", {
    headers: { Origin: base }, data: { username: "reviewe7", password: "Correct-horse-12345" },
  });
  expect(r.status()).toBe(201);
  const csrf = (await ctx.cookies()).find((c) => c.name === "aiclip_csrf").value;
  const headers = { Origin: base, "X-CSRF-Token": csrf };
  const post = async (url, data) => {
    const r = await ctx.request.post(base + url, { headers, data }); expect(r.ok()).toBeTruthy(); return r.json();
  };
  let project = await post("/api/projects", { name: "E7 snapshot", start_mode: "assets", idempotency_key: "p" });
  const pid = project.project_id, prefix = `/api/projects/${pid}`;
  const video = join(RUN, "red.mp4");
  const ff = spawnSync("ffmpeg", ["-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=320x180:r=30:d=2",
    "-c:v", "libx264", "-pix_fmt", "yuv420p", video]);
  expect(ff.status).toBe(0);
  const upload = await ctx.request.post(base + prefix + "/assets", { headers, multipart: {
    expected_revision: String(project.project_revision), idempotency_key: "up",
    file: { name: "red.mp4", mimeType: "video/mp4", buffer: readFileSync(video) },
  } });
  expect(upload.status()).toBe(201);
  const asset = await upload.json();
  project = await (await ctx.request.get(base + prefix)).json();
  const patch = await ctx.request.patch(base + prefix, { headers, data: {
    active_stage: "editing", expected_revision: project.project_revision,
  } });
  expect(patch.status()).toBe(200);
  let timeline = (await (await ctx.request.get(base + prefix + "/timeline")).json()).timeline;
  timeline = (await post(prefix + "/commands", { timeline_id: timeline.id, expected_revision: timeline.revision,
    idempotency_key: "add", commands: [{ type: "add_clip", asset_id: asset.asset_id, track_id: "video-v1" }] })).timeline;
  const clip = timeline.tracks.find((t) => t.role === "video").clips[0];
  commands = [{ type: "trim_clip", clip_id: clip.id, source_out: 500000, link_mode: "current" }];
  const page = await ctx.newPage();
  const errors = []; page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto(base + `/projects/${pid}/workspace/editing`);
  await expect(page.locator(".timeline-toolbar")).toContainText("Timeline revision 2");
  await expect(page.getByLabel("告诉 AI 想怎么改")).toBeEnabled();
  await page.getByRole("button", { name: /视频 V1 red\.mp4/ }).click();
  await page.getByLabel("到（秒）").fill("1.25");
  let releaseFresh;
  const freshGate = new Promise((resolve) => { releaseFresh = resolve; });
  let injected = false, enabled = false, workspaceReads = 0, mixed, fresh;
  await page.route("**/workspace", async (route) => {
    workspaceReads++;
    if (!enabled) return route.continue();
    if (injected) { await freshGate; return route.continue(); }
    injected = true;
    const old = await (await route.fetch()).json();
    const jid = old.jobs.find((j) => j.type === "agent_edit").job_id;
    start("worker", ["-m", "server.worker"]);
    await expect.poll(async () => (await (await ctx.request.get(base + prefix + `/jobs/${jid}`)).json()).status,
      { timeout: 15000 }).toBe("succeeded");
    fresh = await (await ctx.request.get(base + prefix + "/workspace")).json();
    mixed = { ...fresh, timeline: old.timeline, timeline_ref: old.timeline_ref };
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(mixed) });
  });
  enabled = true;
  await page.getByLabel("告诉 AI 想怎么改").fill("E7 UI polling impact");
  await page.getByRole("button", { name: "发送给 AI" }).click();
  await expect.poll(() => injected).toBe(true);
  await expect(page.getByRole("alert").filter({ hasText: /快照未同步|拒绝陈旧快照/ })).toBeVisible();
  await expect(page.getByLabel("到（秒）")).toHaveValue("1.25");
  releaseFresh();
  await expect(page.locator(".preview-mode")).toContainText("Timeline revision 3", { timeout: 15000 });
  await expect(page.locator(".timeline-toolbar")).toContainText("Timeline revision 3");
  await expect(page.getByLabel("到（秒）")).toHaveValue("1.25");
  await page.screenshot({ path: join(OUT, "e7-ui-resumed.png"), fullPage: true });
  const result = { injection: "one transport-shaped mixed workspace, actual worker succeeds",
    mixedTimeline: mixed.timeline.revision, mixedJobRevision: mixed.jobs.find((j) => j.type === "agent_edit").result.new_revision,
    freshTimeline: fresh.timeline.revision, workspaceReadsAfterInitialLoad: workspaceReads,
    preview: await page.locator(".preview-mode").innerText(),
    toolbar: await page.locator(".timeline-toolbar").innerText(), pageErrors: errors,
    conclusion: "Visible mismatch guard, immediate resync, latest revision3 and unsaved 1.25 draft verified", runtime: RUN };
  console.log(JSON.stringify(result, null, 2));
  writeFileSync(join(OUT, "e7-ui-resumed.json"), JSON.stringify(result, null, 2));
  expect(errors).toEqual([]);
} finally {
  if (browser) await browser.close();
  for (const p of children) if (p.pid) spawnSync("taskkill", ["/PID", String(p.pid), "/T", "/F"], { stdio: "ignore" });
  for (const fd of fds) closeSync(fd);
  await new Promise((ok) => provider.close(ok));
}
