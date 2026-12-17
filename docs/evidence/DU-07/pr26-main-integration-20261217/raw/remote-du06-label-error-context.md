# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: du06.spec.ts >> DU06 GUI transition preflight + loopback Agent curves + real low-res preview/export + one undo
- Location: e2e/du06.spec.ts:35:1

# Error details

```
Error: expect(locator).toContainText(expected) failed

Locator: locator('.preview-revision')
Expected substring: "近似预览（关键帧）"
Received string:    "近似预览（关键帧/音频淡化） · Timeline revision 5 · 渲染预览/精确音画请用上方低清渲染预览核对（避让/归一化以FFmpeg为准）"
Timeout: 5000ms

Call log:
  - Expect "toContainText" locator('.preview-revision') with timeout 5000ms
  - waiting for locator('.preview-revision')
    14 × locator resolved to <span class="preview-revision">近似预览（关键帧/音频淡化） · Timeline revision 5 · 渲染预览/精确音画请…</span>
       - unexpected value "近似预览（关键帧/音频淡化） · Timeline revision 5 · 渲染预览/精确音画请用上方低清渲染预览核对（避让/归一化以FFmpeg为准）"

```

```yaml
- text: 近似预览（关键帧/音频淡化） · Timeline revision 5 · 渲染预览/精确音画请用上方低清渲染预览核对（避让/归一化以FFmpeg为准）
```

# Test source

```ts
  1   | import { execFileSync } from "node:child_process";
  2   | import { createHash } from "node:crypto";
  3   | import { mkdtempSync, writeFileSync } from "node:fs";
  4   | import { tmpdir } from "node:os";
  5   | import { join } from "node:path";
  6   | import { expect, test, type Page } from "@playwright/test";
  7   | import { createProject, registerUser } from "./helpers";
  8   | import { PROVIDER_ORIGIN } from "./server";
  9   | 
  10  | function mediaFixture(color: string, seconds: number, directory: string): string {
  11  |   const path = join(directory, `${color}.mp4`);
  12  |   execFileSync("ffmpeg", ["-nostdin", "-v", "error", "-xerror", "-y", "-f", "lavfi", "-i",
  13  |     `color=c=${color}:s=320x180:r=30:d=${seconds}`, "-f", "lavfi", "-i",
  14  |     `sine=frequency=${color === "red" ? 440 : 880}:sample_rate=48000:duration=${seconds}`,
  15  |     "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", path], { stdio: "pipe" });
  16  |   return path;
  17  | }
  18  | async function workspace(page: Page, pid: string): Promise<any> {
  19  |   const response = await page.request.get(`/api/projects/${pid}/workspace`);
  20  |   expect(response.status()).toBe(200);
  21  |   return response.json();
  22  | }
  23  | async function seek(page: Page, microseconds: number) {
  24  |   await page.getByLabel("时间轴播放位置").evaluate((element, value) => {
  25  |     const input = element as HTMLInputElement;
  26  |     Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, String(value));
  27  |     input.dispatchEvent(new Event("input", { bubbles: true }));
  28  |   }, microseconds);
  29  | }
  30  | function pixel(path: string, seconds: number): number[] {
  31  |   return [...execFileSync("ffmpeg", ["-v", "error", "-ss", String(seconds), "-i", path,
  32  |     "-frames:v", "1", "-vf", "crop=2:2:300:200,scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])];
  33  | }
  34  | 
  35  | test("DU06 GUI transition preflight + loopback Agent curves + real low-res preview/export + one undo", async ({ page }, testInfo) => {
  36  |   test.setTimeout(300_000);
  37  |   const directory = mkdtempSync(join(tmpdir(), "aiclip-du06-e2e-"));
  38  |   const red = mediaFixture("red", 5, directory), blue = mediaFixture("blue", 6, directory);
  39  |   await registerUser(page, `du06-${crypto.randomUUID().slice(0, 8)}`);
  40  |   await createProject(page, "DU06 交叉溶解与推近", "assets");
  41  |   const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  42  |   for (const media of [red, blue]) {
  43  |     await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(media);
  44  |     await expect(page.getByRole("button", { name: new RegExp(media === red ? "red\\.mp4" : "blue\\.mp4") })).toBeVisible({ timeout: 30_000 });
  45  |   }
  46  |   await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  47  |   for (const color of ["red", "blue"]) {
  48  |     await page.getByLabel("选择素材").selectOption({ label: `${color}.mp4（视频）` });
  49  |     await page.getByRole("button", { name: "加入时间轴" }).click();
  50  |     await expect(page.locator(".timeline-toolbar")).toContainText(`Timeline revision ${color === "red" ? 2 : 3}`);
  51  |   }
  52  |   await page.getByRole("button", { name: /视频 V1 red\.mp4 0\.000秒/ }).click();
  53  |   await page.getByText("画面效果与关键帧", { exact: true }).click();
  54  |   await expect(page.getByLabel("效果缩放")).toBeVisible();
  55  |   await page.getByLabel("转场", { exact: true }).selectOption("cross_dissolve");
  56  |   await page.getByLabel("转场时长秒", { exact: true }).fill("1");
  57  |   await page.getByRole("button", { name: "预检转场与时间变化" }).click();
  58  |   const preflight = page.getByRole("region", { name: "提交前效果变化" });
  59  |   await expect(preflight).toContainText("11.000s → 10.000s");
  60  |   await expect(preflight).toContainText("独立音频/字幕保持原位");
  61  |   expect((await workspace(page, pid)).timeline.revision).toBe(3);
  62  |   await page.getByRole("button", { name: "应用已预检效果" }).click();
  63  |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  64  |   await expect(page.getByRole("button", { name: /视频 V1 blue\.mp4 4\.000秒/ })).toBeVisible();
  65  |   const assistant = page.getByRole("complementary", { name: "AI 剪辑助手" });
  66  |   await assistant.getByLabel("告诉 AI 想怎么改").fill("E2E_DU06_EFFECTS 给当前镜头推近和透明度变化");
  67  |   await assistant.getByRole("button", { name: "发送给 AI" }).click();
  68  |   // Manual transition protection also covers opacity represented as a curve.
  69  |   // Do not bypass that policy or wait for an unauthorized revision advance.
  70  |   await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "agent_edit")?.status,
  71  |     { timeout: 25_000 }).toBe("waiting_approval");
  72  |   const pending = await workspace(page, pid);
  73  |   const proposal = pending.jobs.find((j: any) => j.type === "agent_edit");
  74  |   expect(pending.timeline.revision).toBe(4);
  75  |   const protectedClip = pending.timeline.tracks.find((t: any) => t.kind === "video").clips.find((c: any) => c.timeline_start === 0);
  76  |   expect(proposal.result.conflicts.map((c: any) => ({ clip_id: c.clip_id, property: c.property }))).toEqual([
  77  |     { clip_id: protectedClip.id, property: "visual_opacity_policy" },
  78  |   ]);
  79  |   await expect(assistant.getByRole("checkbox")).toHaveCount(1);
  80  |   await expect(assistant.getByRole("checkbox")).toBeChecked();
  81  |   await assistant.getByRole("button", { name: "允许本次覆盖" }).click();
  82  |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision, { timeout: 25_000 }).toBe(5);
  83  |   let state = await workspace(page, pid);
  84  |   const agent = state.jobs.find((j: any) => j.type === "agent_edit");
  85  |   expect(agent.status).toBe("succeeded");
  86  |   expect(agent.result.authorization_ids).toHaveLength(1);
  87  |   const authorizationResponse = await page.request.get(`/api/projects/${pid}/authorizations`);
  88  |   expect(authorizationResponse.status()).toBe(200);
  89  |   const authorization = (await authorizationResponse.json()).authorizations;
  90  |   expect(authorization).toHaveLength(1);
  91  |   expect(authorization[0]).toMatchObject({
  92  |     clip_id: protectedClip.id, property: "visual_opacity_policy", status: "consumed", consumed_revision: 5,
  93  |   });
  94  |   const first = state.timeline.tracks.find((t: any) => t.kind === "video").clips.find((c: any) => c.timeline_start === 0);
  95  |   expect(first.effects[0].keyframes).toHaveLength(6);
> 96  |   await expect(page.locator(".preview-revision")).toContainText("近似预览（关键帧）");
      |                                                   ^ Error: expect(locator).toContainText(expected) failed
  97  |   const provider = await (await page.request.get(`${PROVIDER_ORIGIN}/requests`)).json();
  98  |   expect(provider.requests.at(-1).messages[1].content).toContain('"version":"du07.1"');
  99  |   await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  100 |   await expect(page.getByLabel("FFmpeg低清渲染预览")).toBeVisible({ timeout: 60_000 });
  101 |   state = await workspace(page, pid);
  102 |   const preview = state.jobs.find((j: any) => j.type === "timeline_preview");
  103 |   expect(preview.status).toBe("succeeded");
  104 |   expect(state.effect_registry.version).toBe("du07.1");
  105 |   expect(state.preview_artifacts.map((a: any) => a.artifact_id)).toContain(preview.result.artifact_id);
  106 |   expect(preview.result.config).toMatchObject({ width: 640, height: 360 });
  107 |   expect(state.artifacts).toHaveLength(0);
  108 |   const previewUrl = await page.getByLabel("FFmpeg低清渲染预览").getAttribute("src");
  109 |   const previewFile = join(directory, "preview.mp4");
  110 |   writeFileSync(previewFile, await (await page.request.get(previewUrl!)).body());
  111 |   const lowProbe = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-count_frames", "-show_streams", "-of", "json", previewFile], { encoding: "utf8" }));
  112 |   expect(lowProbe.streams.find((stream: any) => stream.codec_type === "video")).toMatchObject({ width: 640, height: 360, nb_read_frames: "300" });
  113 |   await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  114 |   await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_export")?.status,
  115 |     { timeout: 60_000 }).toBe("succeeded");
  116 |   state = await workspace(page, pid);
  117 |   const artifact = state.artifacts[0];
  118 |   const output = join(directory, "final.mp4");
  119 |   const bytes = await (await page.request.get(artifact.download_url)).body();
  120 |   writeFileSync(output, bytes);
  121 |   expect(createHash("sha256").update(bytes).digest("hex")).toBe(artifact.content_hash);
  122 |   const probe = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", output], { encoding: "utf8" }));
  123 |   expect(probe.streams.find((stream: any) => stream.codec_type === "video")).toMatchObject({ codec_name: "h264", pix_fmt: "yuv420p", width: 1280, height: 720, nb_read_frames: "300" });
  124 |   expect(Number(probe.format.duration)).toBeCloseTo(10, 1);
  125 |   execFileSync("ffmpeg", ["-v", "error", "-xerror", "-i", output, "-f", "null", "-"], { stdio: "pipe" });
  126 |   const samples = [0, 1.25, 2.5].map((time) => ({ time, rgb: pixel(output, time), expected: 253 * (time === 0 ? 0.2 : time === 1.25 ? 0.4 : 0.6) }));
  127 |   for (const sample of samples) expect(Math.abs(sample.rgb[0] - sample.expected)).toBeLessThanOrEqual(12);
  128 |   await testInfo.attach("du06-ir", { body: JSON.stringify(state.timeline, null, 2), contentType: "application/json" });
  129 |   await testInfo.attach("du06-media-metrics", { body: JSON.stringify({ probe, samples, lowProbe, sha256: artifact.content_hash }), contentType: "application/json" });
  130 |   await page.screenshot({ path: testInfo.outputPath("du06-effects.png"), fullPage: true });
  131 |   await page.getByRole("button", { name: "撤销", exact: true }).click();
  132 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(6);
  133 |   state = await workspace(page, pid);
  134 |   expect(state.timeline.transitions).toHaveLength(1); // GUI transition remains
  135 |   expect(state.timeline.tracks.find((t: any) => t.kind === "video").clips.find((c: any) => c.timeline_start === 0).effects).toEqual([]);
  136 |   expect((await page.request.get(artifact.download_url)).status()).toBe(200);
  137 |   await expect(page.getByLabel("FFmpeg低清渲染预览")).toHaveCount(0); // stale preview cannot persist after undo
  138 |   // Remove the GUI transition, then have the same loopback Agent command
  139 |   // service create both endpoints + curves in one batch from visible chips.
  140 |   await page.getByRole("button", { name: "撤销", exact: true }).click();
  141 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(7);
  142 |   await page.getByRole("button", { name: /视频 V1 red\.mp4 0\.000秒/ }).click();
  143 |   await assistant.getByRole("button", { name: "附加下一镜上下文（两镜头转场）" }).click();
  144 |   await expect(assistant.getByText(/下一镜 blue\.mp4/)).toBeVisible();
  145 |   await assistant.getByLabel("告诉 AI 想怎么改").fill("E2E_DU06_EFFECTS WITH_TRANSITION 两镜交叉溶解与推近透明度");
  146 |   await assistant.getByRole("button", { name: "发送给 AI" }).click();
  147 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision, { timeout: 25_000 }).toBe(8);
  148 |   state = await workspace(page, pid);
  149 |   expect(state.timeline.duration_us).toBe(10_000_000);
  150 |   expect(state.timeline.transitions[0].type).toBe("cross_dissolve");
  151 |   // The API poll can see the commit before the editor's independent workspace
  152 |   // poll. Exercise undo from the visibly updated UI, not a stale r7 control.
  153 |   await expect(page.locator(".timeline-toolbar")).toContainText("Timeline revision 8");
  154 |   await expect(assistant.getByRole("region", { name: "AI 任务状态" })).toContainText("revision 8");
  155 |   await page.getByRole("button", { name: "撤销", exact: true }).click();
  156 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(9);
  157 |   state = await workspace(page, pid);
  158 |   expect(state.timeline.duration_us).toBe(11_000_000);
  159 |   expect(state.timeline.transitions).toEqual([]);
  160 |   expect(state.timeline.tracks.find((t: any) => t.kind === "video").clips.every((c: any) => c.effects.length === 0)).toBe(true);
  161 | });
  162 | 
  163 | test("DU06 fixed browser/FFmpeg opacity vectors and Chinese subtitle timing", async ({ page }, testInfo) => {
  164 |   test.setTimeout(180_000);
  165 |   const directory = mkdtempSync(join(tmpdir(), "aiclip-du06-samples-"));
  166 |   const media = mediaFixture("red", 5, directory);
  167 |   await registerUser(page, `du06rgb-${crypto.randomUUID().slice(0, 8)}`);
  168 |   await createProject(page, "DU06 预览一致性", "assets");
  169 |   const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  170 |   await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(media);
  171 |   await expect(page.getByRole("button", { name: /red\.mp4/ })).toBeVisible({ timeout: 30_000 });
  172 |   await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  173 |   await page.getByLabel("选择素材").selectOption({ label: "red.mp4（视频）" });
  174 |   await page.getByRole("button", { name: "加入时间轴" }).click();
  175 |   await page.getByRole("button", { name: /视频 V1 red\.mp4 0\.000秒/ }).click();
  176 |   await page.getByText("画面效果与关键帧", { exact: true }).click();
  177 |   await page.getByRole("button", { name: "透明度淡入预设" }).click();
  178 |   await expect(page.getByRole("region", { name: "提交前效果变化" })).toBeVisible();
  179 |   await page.getByRole("button", { name: "应用已预检效果" }).click();
  180 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(3);
  181 |   await page.getByLabel("新字幕", { exact: true }).fill("中文字幕固定采样");
  182 |   await page.getByLabel("新字幕开始秒").fill("1");
  183 |   await page.getByLabel("新字幕结束秒").fill("3");
  184 |   await page.getByRole("button", { name: "添加字幕", exact: true }).click();
  185 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  186 |   await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  187 |   await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_export")?.status,
  188 |     { timeout: 60_000 }).toBe("succeeded");
  189 |   const state = await workspace(page, pid), artifact = state.artifacts[0];
  190 |   const output = join(directory, "opacity-subtitle.mp4");
  191 |   writeFileSync(output, await (await page.request.get(artifact.download_url)).body());
  192 |   const vector = [];
  193 |   for (const time of [0, 1.25, 2.5, 3.75, 4.9]) {
  194 |     await seek(page, Math.round(time * 1e6));
  195 |     const video = page.getByLabel("Timeline即时预览", { exact: true });
  196 |     await expect.poll(() => video.evaluate((el) => (el as HTMLVideoElement).readyState)).toBeGreaterThanOrEqual(2);
```