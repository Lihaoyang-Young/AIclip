# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: du07-hc07.spec.ts >> DU07 HC07 failure retry + wide/narrow consent + dynamic 12s media + old artifact safety
- Location: e2e\du07-hc07.spec.ts:147:1

# Error details

```
Error: expect(received).toBeLessThanOrEqual(expected)

Expected: <= 80
Received:    108
```

```
Error: failure details must not overlap reconfiguration

expect(received).toBe(expected) // Object.is equality

Expected: false
Received: true
```

```
Error: expect(locator).toBeVisible() failed

Locator:  locator('.rendered-preview').locator(':scope > p').last()
Expected: visible
Received: hidden
Timeout:  5000ms

Call log:
  - Expect "toBeVisible" locator('.rendered-preview').locator(':scope > p').last() with timeout 5000ms
  - waiting for locator('.rendered-preview').locator(':scope > p').last()
    14 × locator resolved to <p>线性增益不足以达到登记响度/峰值目标，未开启动态限幅；请显式查看风险并单次授权后重试</p>
       - unexpected value "hidden"

```

```yaml
- link "跳到工作区":
  - /url: "#workspace-main"
- banner:
  - link "返回 AIclip 项目首页":
    - /url: /
    - text: AIclip
  - link "返回项目首页":
    - /url: /
  - strong: DU07 HC07 动态归一化复验
  - status: 已保存 · revision 10
  - text: 3.0.0-du06
  - button "退出登录": 退出
  - button "收起素材栏" [expanded]
  - button "收起 AI 助手" [expanded]
- navigation "创作阶段":
  - button "01 拍摄规划"
  - button "02 素材准备"
  - button "03 智能剪辑"
  - button "04 成片交付"
- main:
  - complementary "素材库":
    - heading "素材库" [level=2]
    - text: 2 上传真实 MP4
    - button "上传真实 MP4"
    - paragraph: 逐文件校验并保留原始素材；同名文件不会互相覆盖。
    - text: 上传配乐/音频
    - button "上传配乐/音频"
    - text: dialogue-video-12s.mp4 完成
    - progressbar "dialogue-video-12s.mp4 上传进度"
    - text: high-crest-music-12s.wav 完成
    - progressbar "high-crest-music-12s.wav 上传进度"
    - list "已上传素材":
      - listitem:
        - button "dialogue-video-12s.mp4 12.00 秒 · 11 KB 无音轨，将使用合法静音 SHA-256 6dcfb859f0e7…":
          - strong: dialogue-video-12s.mp4
          - text: 12.00 秒 · 11 KB 无音轨，将使用合法静音
          - code: SHA-256 6dcfb859f0e7…
      - listitem:
        - button "high-crest-music-12s.wav 12.00 秒 · 2.2 MB 本地配乐/音频 SHA-256 b090b09dbbc9…":
          - strong: high-crest-music-12s.wav
          - text: 12.00 秒 · 2.2 MB 本地配乐/音频
          - code: SHA-256 b090b09dbbc9…
    - text: 原片只读保存；真实素材始终是作品的主体，AI补充素材会单独标记。
  - region "智能剪辑":
    - text: 当前阶段
    - heading "智能剪辑" [level=1]
    - text: 渲染预览 · Timeline revision 6
    - button "渲染低清预览（640×360）"
    - status: 渲染预览 · failed · revision 6
    - paragraph: 线性增益不足以达到登记响度/峰值目标，未开启动态限幅；请显式查看风险并单次授权后重试
    - button "配置本次归一化许可"
    - text: 渲染预览（避让/归一化以FFmpeg为准） · Timeline revision 6 · 精确音画请用上方低清渲染预览核对（避让/归一化以FFmpeg为准）
    - region "真实粗剪工作流":
      - paragraph: 已准备好手动剪辑。可在下方时间轴修改片段、字幕和配乐，完成后导出当前版本。
  - complementary "AI 剪辑助手":
    - heading "AI 剪辑助手" [level=2]
    - text: DU-06 当前上下文 项目 DU07 HC07 动态归一化复验 阶段 智能剪辑 Timeline revision 6 片段 high-crest-music-12s.wav
    - button "移除上下文：片段 high-crest-music-12s.wav"
    - text: 轨道 音乐 M1
    - button "移除上下文：轨道 音乐 M1"
    - text: 播放位置 00:00.000
    - button "移除上下文：播放位置"
    - text: 告诉 AI 想怎么改
    - textbox "告诉 AI 想怎么改":
      - /placeholder: 例如：把选中的片段缩短到 0.5 秒
    - button "发送给 AI" [disabled]
    - paragraph: AI 只能使用与 GUI 相同的受控编辑命令；不直接写文件、数据库或调用 FFmpeg。
  - region "多轨时间轴":
    - heading "多轨时间轴" [level=2]
    - text: 2 个片段 · Timeline revision 6 · 已保存
    - button "撤销"
    - button "重做" [disabled]
    - button "载入最新"
    - button "导出当前 Timeline"
    - button "响度归一化开关": 响度归一化：开启
    - status: 已更新完整混音响度归一化设置
    - status: 响度归一化作用于完整最终混音：默认仅线性安全增益；线性不足时不会偷偷开启动态，必须在预览/导出时查看范围并单次确认；开启/关闭本身可被撤销，Agent 覆盖需授权。
    - text: 选择素材
    - combobox "选择素材":
      - option "请选择视频或音频"
      - option "dialogue-video-12s.mp4（视频）"
      - option "high-crest-music-12s.wav（音频）" [selected]
    - button "加入时间轴"
    - text: 联动规则
    - combobox "联动规则":
      - option "保持音画/源字幕联动" [selected]
      - option "仅编辑当前轨"
    - text: 删除保留空隙；排序紧密重排；独立音乐和改时字幕不被暗中推动。 轨 / Clip 视频 V1 原声 A1 音乐 M1 字幕 S1 00:00.000 00:03.000 00:06.000 00:09.000 00:12.000
    - button "视频 V1 dialogue-video-12s.mp4 0.000秒": dialogue-video-12s.mp4 00:00.000 · 12.000s
    - button "音乐 M1 high-crest-music-12s.wav 0.000秒" [pressed]: high-crest-music-12s.wav 00:00.000 · 12.000s
    - strong: 音乐 M1 · high-crest-music-12s.wav
    - code: clip-37114c17565240b2a6649b55
    - group: 画面效果与关键帧（音量）
    - text: 保留原片从（秒）
    - spinbutton "保留原片从（秒）": "0.000"
    - text: 到（秒）
    - spinbutton "到（秒）": "12.000"
    - button "保存裁切"
    - text: 成片位置（秒）
    - spinbutton "成片位置（秒）": "0.000"
    - button "保存位置"
    - text: 音量（0–4）
    - spinbutton "音量（0–4）": "2"
    - checkbox "静音此片段"
    - text: 静音此片段
    - button "保存声音"
    - text: 音频淡入（秒）
    - spinbutton "音频淡入（秒）": "0.000"
    - text: 音频淡出（秒）
    - spinbutton "音频淡出（秒）": "0.000"
    - button "保存音频淡入淡出"
    - text: 交叉淡化（秒）
    - spinbutton "交叉淡化（秒）"
    - button "与下一段交叉淡化" [disabled]
    - paragraph: J/L Cut：把“联动规则”设为“仅编辑当前轨”，再用上方成片位置/裁切提前或延后当前音频、延展音尾；画面与字幕不变，音频不得超过素材源区间。
    - strong: 音乐自动避让（仅影响音乐；检测处理后原声能量/间隙，不识别语义对白，纯静音原声不降低音乐）
    - checkbox "自动避让开关" [checked]
    - text: 启用自动避让 阈值 dBFS
    - spinbutton "自动避让阈值": "-30"
    - text: 比率
    - spinbutton "自动避让比率": "4"
    - text: 起音 ms
    - spinbutton "自动避让起音": "20"
    - text: 释放 ms
    - spinbutton "自动避让释放": "250"
    - text: 最大衰减 dB
    - spinbutton "自动避让最大衰减": "12"
    - button "保存自动避让"
    - paragraph: 关闭仍保留效果记录与保护；Agent 改参数/删除或改原声侧链需精确授权。
    - text: 替换为
    - combobox "替换为":
      - option "选择同类素材" [selected]
      - option "high-crest-music-12s.wav"
    - button "替换片段" [disabled]
    - button "删除片段"
    - text: 新字幕
    - textbox "新字幕":
      - /placeholder: 输入一句要显示的文字
    - text: 开始秒
    - spinbutton "新字幕开始秒": "0.000"
    - text: 结束秒
    - spinbutton "新字幕结束秒": "1.000"
    - button "添加字幕" [disabled]
- contentinfo: 多轨编辑 · 预览与导出 版本 3.0.0-du06 · 构建 du06-e2e
```

# Test source

```ts
  27  |   wav.write("RIFF", 0); wav.writeUInt32LE(36 + dataBytes, 4); wav.write("WAVE", 8);
  28  |   wav.write("fmt ", 12); wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20);
  29  |   wav.writeUInt16LE(2, 22); wav.writeUInt32LE(SAMPLE_RATE, 24);
  30  |   wav.writeUInt32LE(SAMPLE_RATE * 4, 28); wav.writeUInt16LE(4, 32); wav.writeUInt16LE(16, 34);
  31  |   wav.write("data", 36); wav.writeUInt32LE(dataBytes, 40);
  32  |   for (let index = 0; index < frames; index++) {
  33  |     const t = index / SAMPLE_RATE;
  34  |     const phase = t % 2;
  35  |     const burst = phase >= 1 && phase < 1.002 ? 1 : 0;
  36  |     // Volume=2 in the UI makes the effective mix identical to the audited
  37  |     // 0.005/0.8 dynamic vector without changing any normalization target.
  38  |     const value = 0.0025 * Math.sin(2 * Math.PI * 440 * t)
  39  |       + 0.4 * Math.sin(2 * Math.PI * 11000 * t) * burst;
  40  |     const sample = Math.max(-32768, Math.min(32767, Math.round(value * 32767)));
  41  |     wav.writeInt16LE(sample, 44 + index * 4);
  42  |     wav.writeInt16LE(sample, 46 + index * 4);
  43  |   }
  44  |   writeFileSync(path, wav);
  45  |   return path;
  46  | }
  47  | 
  48  | async function workspace(page: Page, pid: string): Promise<any> {
  49  |   const response = await page.request.get(`/api/projects/${pid}/workspace`);
  50  |   expect(response.status()).toBe(200);
  51  |   return response.json();
  52  | }
  53  | 
  54  | function audioPcm(path: string): Float32Array {
  55  |   const raw = execFileSync("ffmpeg", [
  56  |     "-v", "error", "-xerror", "-i", path, "-vn", "-ac", "2", "-ar", "48000", "-f", "f32le", "pipe:1",
  57  |   ], { maxBuffer: 64 * 1024 * 1024 });
  58  |   return new Float32Array(raw.buffer, raw.byteOffset, Math.floor(raw.byteLength / 4));
  59  | }
  60  | 
  61  | function assertExactAacPackets(path: string): Record<string, unknown> {
  62  |   const packets = JSON.parse(execFileSync("ffprobe", [
  63  |     "-v", "error", "-select_streams", "a:0", "-show_packets",
  64  |     "-show_entries", "packet=pts,duration:packet_side_data=skip_samples,discard_padding",
  65  |     "-of", "json", path,
  66  |   ], { encoding: "utf8" })).packets as Array<Record<string, any>>;
  67  |   const dataPackets = Math.ceil(EXPECTED_SAMPLES / 1024);
  68  |   const expectedDiscard = dataPackets * 1024 - EXPECTED_SAMPLES;
  69  |   expect(packets).toHaveLength(dataPackets + 1);
  70  |   expect(Number(packets[0].pts)).toBe(-1024);
  71  |   expect(Number(packets[0].duration)).toBe(1024);
  72  |   expect(Number((packets[0].side_data_list?.[0] ?? {}).skip_samples ?? 0)).toBe(1024);
  73  |   for (let index = 1; index < packets.length; index++) {
  74  |     expect(Number(packets[index].pts)).toBe((index - 1) * 1024);
  75  |     if (index < packets.length - 1) expect(Number(packets[index].duration)).toBe(1024);
  76  |     const side = packets[index].side_data_list?.[0] ?? {};
  77  |     expect(Number(side.skip_samples ?? 0)).toBe(0);
  78  |     expect(Number(side.discard_padding ?? 0)).toBe(index === packets.length - 1 ? expectedDiscard : 0);
  79  |   }
  80  |   const last = packets[packets.length - 1];
  81  |   const lastDuration = Number(last.duration);
  82  |   expect([1024, 1024 - expectedDiscard]).toContain(lastDuration);
  83  |   const presentedEnd = Number(last.pts) + lastDuration - (lastDuration === 1024 ? expectedDiscard : 0);
  84  |   expect(presentedEnd).toBe(EXPECTED_SAMPLES);
  85  |   return { packetCount: packets.length, firstPts: Number(packets[0].pts), lastPts: Number(last.pts),
  86  |     lastDuration, expectedDiscard, presentedEnd };
  87  | }
  88  | 
  89  | async function expectConsentUsable(page: Page, dialog: Locator, screenshot: string): Promise<void> {
  90  |   await expect(dialog).toBeVisible();
  91  |   await dialog.evaluate((element) => element.scrollIntoView({ block: "start" }));
  92  |   await expect(dialog).toHaveCSS("color", "rgb(30, 41, 59)");
  93  |   const box = await dialog.boundingBox();
  94  |   const viewport = page.viewportSize()!;
  95  |   expect(box).not.toBeNull();
  96  |   expect(box!.x).toBeGreaterThanOrEqual(0);
  97  |   expect(box!.x + box!.width).toBeLessThanOrEqual(viewport.width + 1);
  98  |   expect(box!.y).toBeGreaterThanOrEqual(0);
  99  |   expect(box!.y + box!.height).toBeLessThanOrEqual(viewport.height + 1);
  100 |   const horizontal = await dialog.evaluate((element) => ({
  101 |     clientWidth: element.clientWidth, scrollWidth: element.scrollWidth,
  102 |   }));
  103 |   expect(horizontal.scrollWidth).toBeLessThanOrEqual(horizontal.clientWidth + 1);
  104 |   const body = dialog.locator(".normalization-consent-body");
  105 |   const bodyBox = await body.boundingBox();
  106 |   expect.soft(bodyBox!.height, "consent body must retain readable height").toBeGreaterThanOrEqual(96);
  107 |   const dynamic = dialog.getByLabel("允许本次动态限幅");
  108 |   await dynamic.scrollIntoViewIfNeeded();
  109 |   await expect.soft(dynamic, "dynamic checkbox must be reachable inside the consent body").toBeInViewport();
  110 |   const actions = dialog.locator(".clip-command-row");
  111 |   await expect(actions).toBeInViewport();
  112 |   for (const button of await dialog.getByRole("button").all()) {
  113 |     await expect(button).toBeInViewport();
  114 |     const rect = await button.boundingBox();
  115 |     expect(rect!.width).toBeGreaterThanOrEqual(80);
  116 |     expect(rect!.height).toBeLessThanOrEqual(80);
  117 |     await expect(button).toHaveCSS("writing-mode", "horizontal-tb");
  118 |   }
  119 |   await page.screenshot({ path: screenshot });
  120 | }
  121 | 
  122 | async function expectFailureLayoutUsable(page: Page, rendered: Locator, metricsPath: string): Promise<void> {
  123 |   const configure = rendered.getByRole("button", { name: "配置本次归一化许可" });
  124 |   const status = rendered.getByRole("status");
  125 |   const message = rendered.locator(":scope > p").last();
  126 |   await expect(configure).toBeVisible();
> 127 |   await expect(message).toBeVisible();
      |                         ^ Error: expect(locator).toBeVisible() failed
  128 |   await configure.scrollIntoViewIfNeeded();
  129 |   const boxes = {
  130 |     status: await status.boundingBox(),
  131 |     message: await message.boundingBox(),
  132 |     configure: await configure.boundingBox(),
  133 |   };
  134 |   writeFileSync(metricsPath, JSON.stringify({ viewport: page.viewportSize(), boxes }, null, 2));
  135 |   expect.soft(boxes.status!.width, "failed status must not collapse to a vertical strip").toBeGreaterThanOrEqual(200);
  136 |   expect.soft(boxes.configure!.width, "reconfiguration action must not collapse to a vertical strip").toBeGreaterThanOrEqual(200);
  137 |   expect.soft(boxes.configure!.height).toBeLessThanOrEqual(80);
  138 |   expect.soft(boxes.message!.width, "failure details must retain usable width").toBeGreaterThanOrEqual(200);
  139 |   const overlaps = (left: { y: number; height: number }, right: { y: number; height: number }) =>
  140 |     left.y < right.y + right.height && right.y < left.y + left.height;
  141 |   expect.soft(overlaps(boxes.message!, boxes.configure!), "failure details must not overlap reconfiguration").toBe(false);
  142 |   expect.soft(overlaps(boxes.status!, boxes.configure!), "failed status must not overlap reconfiguration").toBe(false);
  143 |   await expect(configure).toBeInViewport();
  144 |   await expect(configure).toHaveCSS("writing-mode", "horizontal-tb");
  145 | }
  146 | 
  147 | test("DU07 HC07 failure retry + wide/narrow consent + dynamic 12s media + old artifact safety", async ({ page }, testInfo) => {
  148 |   test.setTimeout(420_000);
  149 |   await page.setViewportSize({ width: 1440, height: 700 });
  150 |   const directory = mkdtempSync(join(tmpdir(), "aiclip-du07-hc07-e2e-"));
  151 |   const mediaDirectory = process.env.AICLIP_DU07_E2E_MEDIA_DIR ?? join(directory, "media");
  152 |   mkdirSync(mediaDirectory, { recursive: true });
  153 |   const video = videoFixture(directory);
  154 |   const music = highCrestWav(directory);
  155 |   await registerUser(page, `du07hc07-${crypto.randomUUID().slice(0, 8)}`);
  156 |   await createProject(page, "DU07 HC07 动态归一化复验", "assets");
  157 |   const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  158 |   await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(video);
  159 |   await expect(page.getByRole("button", { name: /dialogue-video-12s\.mp4/ })).toBeVisible({ timeout: 30_000 });
  160 |   await page.getByLabel("上传配乐/音频", { exact: true }).setInputFiles(music);
  161 |   await expect(page.getByRole("button", { name: /high-crest-music-12s\.wav/ })).toBeVisible({ timeout: 30_000 });
  162 |   await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  163 |   for (const [label, revision] of [["dialogue-video-12s.mp4（视频）", 2], ["high-crest-music-12s.wav（音频）", 3]] as const) {
  164 |     await page.getByLabel("选择素材").selectOption({ label });
  165 |     await page.getByRole("button", { name: "加入时间轴" }).click();
  166 |     await expect(page.locator(".timeline-toolbar")).toContainText(`Timeline revision ${revision}`);
  167 |   }
  168 |   await page.getByRole("button", { name: /音乐 M1 high-crest-music-12s\.wav/ }).click();
  169 |   await page.getByLabel("音量（0–4）").fill("2");
  170 |   await page.getByRole("button", { name: "保存声音" }).click();
  171 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  172 |   await page.getByLabel("自动避让开关").check();
  173 |   await page.getByRole("button", { name: "保存自动避让" }).click();
  174 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(5);
  175 |   const musicClip = (await workspace(page, pid)).timeline.tracks.find((t: any) => t.role === "music").clips[0];
  176 |   await page.getByRole("button", { name: "响度归一化开关" }).click();
  177 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(6);
  178 | 
  179 |   // Reproduce the intentional linear-only denial and measure every reported
  180 |   // failure-layout viewport before attempting a direct, no-reload retry.
  181 |   await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  182 |   let dialog = page.getByRole("dialog", { name: "归一化单次许可范围" });
  183 |   await expect(dialog).toBeVisible();
  184 |   await dialog.locator(".clip-command-row").getByRole("button", { name: /确认/ }).click();
  185 |   await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_preview")?.status,
  186 |     { timeout: 120_000 }).toBe("failed");
  187 |   let state = await workspace(page, pid);
  188 |   const deniedPreview = state.jobs.find((j: any) => j.type === "timeline_preview");
  189 |   expect(deniedPreview.error_code).toBe("normalization_dynamic_authorization_required");
  190 |   const deniedPreviewId = deniedPreview.job_id as string;
  191 |   const rendered = page.locator(".rendered-preview");
  192 |   for (const [name, width, height] of [["wide-1440", 1440, 700], ["wide-1100", 1100, 700], ["narrow-360", 360, 640]] as const) {
  193 |     await page.setViewportSize({ width, height });
  194 |     await expectFailureLayoutUsable(page, rendered, join(mediaDirectory, `du07-hc07-failure-layout-${name}.json`));
  195 |     await page.screenshot({ path: join(mediaDirectory, `du07-hc07-failed-${name}.png`) });
  196 |   }
  197 | 
  198 |   // HC07 specifically requires the primary render action to recover directly;
  199 |   // do not use the separate configure shortcut or reload the page here.
  200 |   await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  201 |   dialog = page.getByRole("dialog", { name: "归一化单次许可范围" });
  202 |   await expect(dialog).toBeVisible();
  203 |   await expect(dialog.getByRole("button", { name: /确认/ })).toBeEnabled();
  204 |   await dialog.getByLabel("允许本次动态限幅").check();
  205 |   await expect(dialog).toContainText(musicClip.id);
  206 |   await expect(dialog).toContainText("volume");
  207 |   await expect(dialog).toContainText("effects.ducking.enabled");
  208 |   await expect(dialog.getByRole("button", { name: "确认范围并授权本次处理" })).toBeEnabled();
  209 |   await expectConsentUsable(page, dialog, join(mediaDirectory, "du07-hc07-preview-consent-narrow.png"));
  210 |   const protectedScope = dialog.getByRole("alert").filter({ hasText: "受保护音频片段" });
  211 |   await protectedScope.scrollIntoViewIfNeeded();
  212 |   await expect(protectedScope).toBeInViewport();
  213 |   await expect(dialog.getByRole("button", { name: "确认范围并授权本次处理" })).toBeInViewport();
  214 |   await page.screenshot({ path: join(mediaDirectory, "du07-hc07-preview-protected-scope-narrow.png") });
  215 |   await dialog.getByRole("button", { name: "确认范围并授权本次处理" }).click();
  216 |   await expect.poll(async () => (await workspace(page, pid)).jobs
  217 |     .find((j: any) => j.type === "timeline_preview" && j.job_id !== deniedPreviewId)?.status, { timeout: 120_000 })
  218 |     .toMatch(/^(succeeded|failed|cancelled|interrupted)$/);
  219 |   state = await workspace(page, pid);
  220 |   const previewJob = state.jobs.find((j: any) => j.type === "timeline_preview" && j.job_id !== deniedPreviewId);
  221 |   expect(previewJob.status).toBe("succeeded");
  222 |   await expect(page.getByLabel("FFmpeg低清渲染预览")).toBeVisible({ timeout: 5_000 });
  223 |   expect(previewJob.result.normalization.mode).toBe("bounded_dynamic_crest");
  224 |   expect(previewJob.result.normalization.final_validation.decoded_samples).toBe(EXPECTED_SAMPLES);
  225 |   expect(previewJob.result.normalization.final_validation.presented_end_samples).toBe(EXPECTED_SAMPLES);
  226 |   expect([512, 1024]).toContain(previewJob.result.normalization.final_validation.last_packet_duration);
  227 |   const previewArtifact = state.preview_artifacts.find((a: any) => a.job_id === previewJob.job_id);
```