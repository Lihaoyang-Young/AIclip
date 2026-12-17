# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: no-helper-scroll.spec.ts >> DU07 HC07 failure retry + wide/narrow consent + dynamic 12s media + old artifact safety
- Location: e2e\du07-hc07.spec.ts:153:1

# Error details

```
Error: expect(received).toBeLessThanOrEqual(expected)

Expected: <= 701
Received:    759
```

# Page snapshot

```yaml
- generic [ref=e3]:
  - link "跳到工作区" [ref=e4] [cursor=pointer]:
    - /url: "#workspace-main"
  - banner [ref=e5]:
    - generic [ref=e6]:
      - link "返回 AIclip 项目首页" [ref=e7] [cursor=pointer]:
        - /url: /
        - generic [ref=e14]: AIclip
      - link "返回项目首页" [ref=e16] [cursor=pointer]:
        - /url: /
      - generic [ref=e19]:
        - strong [ref=e20]: DU07 HC07 动态归一化复验
        - status [ref=e21]: 已保存 · revision 10
    - generic [ref=e22]:
      - generic [ref=e23]: 3.0.0-du06
      - button "退出登录" [ref=e27] [cursor=pointer]: 退出
      - button "收起素材栏" [expanded] [ref=e31] [cursor=pointer]
      - button "收起 AI 助手" [expanded] [ref=e35] [cursor=pointer]
  - navigation "创作阶段" [ref=e39]:
    - button "01 拍摄规划" [ref=e40] [cursor=pointer]:
      - generic [ref=e41]: "01"
      - generic [ref=e42]: 拍摄规划
    - button "02 素材准备" [ref=e43] [cursor=pointer]:
      - generic [ref=e44]: "02"
      - generic [ref=e45]: 素材准备
    - button "03 智能剪辑" [ref=e46] [cursor=pointer]:
      - generic [ref=e47]: "03"
      - generic [ref=e48]: 智能剪辑
    - button "04 成片交付" [ref=e49] [cursor=pointer]:
      - generic [ref=e50]: "04"
      - generic [ref=e51]: 成片交付
  - main [ref=e52]:
    - complementary "素材库" [ref=e53]:
      - generic [ref=e54]:
        - heading "素材库" [level=2] [ref=e58]
        - generic [ref=e59]: "2"
      - generic [ref=e60]:
        - generic [ref=e61]: 上传真实 MP4
        - button "上传真实 MP4" [ref=e62]
        - paragraph [ref=e63]: 逐文件校验并保留原始素材；同名文件不会互相覆盖。
        - generic [ref=e64]: 上传配乐/音频
        - button "上传配乐/音频" [ref=e65]
      - generic "上传进度" [ref=e66]:
        - generic [ref=e67]:
          - generic [ref=e68]:
            - generic "dialogue-video-12s.mp4" [ref=e72]
            - generic [ref=e73]: 完成
          - progressbar "dialogue-video-12s.mp4 上传进度" [ref=e74]
        - generic [ref=e75]:
          - generic [ref=e76]:
            - generic "high-crest-music-12s.wav" [ref=e80]
            - generic [ref=e81]: 完成
          - progressbar "high-crest-music-12s.wav 上传进度" [ref=e82]
      - list "已上传素材" [ref=e83]:
        - listitem [ref=e84]:
          - button "dialogue-video-12s.mp4 12.00 秒 · 11 KB 无音轨，将使用合法静音 SHA-256 6dcfb859f0e7…" [ref=e85] [cursor=pointer]:
            - generic [ref=e90]:
              - strong [ref=e91]: dialogue-video-12s.mp4
              - generic [ref=e92]: 12.00 秒 · 11 KB
              - generic [ref=e93]: 无音轨，将使用合法静音
              - code [ref=e94]: SHA-256 6dcfb859f0e7…
        - listitem [ref=e95]:
          - button "high-crest-music-12s.wav 12.00 秒 · 2.2 MB 本地配乐/音频 SHA-256 b090b09dbbc9…" [ref=e96] [cursor=pointer]:
            - generic [ref=e101]:
              - strong [ref=e102]: high-crest-music-12s.wav
              - generic [ref=e103]: 12.00 秒 · 2.2 MB
              - generic [ref=e104]: 本地配乐/音频
              - code [ref=e105]: SHA-256 b090b09dbbc9…
      - generic [ref=e106]: 原片只读保存；真实素材始终是作品的主体，AI补充素材会单独标记。
    - region "智能剪辑" [ref=e111]:
      - generic [ref=e112]:
        - generic [ref=e113]:
          - generic [ref=e114]: 当前阶段
          - heading "智能剪辑" [level=1] [ref=e115]
        - generic [ref=e116]: 渲染预览 · Timeline revision 6
      - generic "Timeline即时预览区域" [ref=e119]:
        - generic "低清渲染预览" [ref=e120]:
          - generic [ref=e121]:
            - button "渲染低清预览（640×360）" [ref=e122] [cursor=pointer]
            - status [ref=e123]: 渲染预览 · succeeded · revision 6
          - generic "FFmpeg低清渲染预览" [ref=e124]
        - generic [ref=e125]: 渲染预览（避让/归一化以FFmpeg为准） · Timeline revision 6 · 精确音画请用上方低清渲染预览核对（避让/归一化以FFmpeg为准）
      - region "真实粗剪工作流" [ref=e126]:
        - paragraph [ref=e135]: 已准备好手动剪辑。可在下方时间轴修改片段、字幕和配乐，完成后导出当前版本。
    - complementary "AI 剪辑助手" [ref=e136]:
      - generic [ref=e137]:
        - generic [ref=e138]:
          - heading "AI 剪辑助手" [level=2] [ref=e143]
          - generic [ref=e144]: DU-06
        - generic "AI 上下文芯片" [ref=e145]:
          - generic [ref=e146]: 当前上下文
          - generic [ref=e147]:
            - generic [ref=e148]: 项目 DU07 HC07 动态归一化复验
            - generic [ref=e149]: 阶段 智能剪辑
            - generic [ref=e150]: Timeline revision 6
            - generic [ref=e151]:
              - text: 片段 high-crest-music-12s.wav
              - button "移除上下文：片段 high-crest-music-12s.wav" [ref=e152] [cursor=pointer]
            - generic [ref=e156]:
              - text: 轨道 音乐 M1
              - button "移除上下文：轨道 音乐 M1" [ref=e157] [cursor=pointer]
            - generic [ref=e161]:
              - text: 播放位置 00:00.000
              - button "移除上下文：播放位置" [ref=e162] [cursor=pointer]
        - generic [ref=e166]:
          - generic [ref=e167]: 告诉 AI 想怎么改
          - textbox "告诉 AI 想怎么改" [ref=e168]:
            - /placeholder: 例如：把选中的片段缩短到 0.5 秒
          - button "发送给 AI" [disabled] [ref=e169]
          - paragraph [ref=e173]: AI 只能使用与 GUI 相同的受控编辑命令；不直接写文件、数据库或调用 FFmpeg。
    - region "多轨时间轴" [ref=e174]:
      - generic [ref=e175]:
        - generic [ref=e176]:
          - heading "多轨时间轴" [level=2] [ref=e177]
          - generic [ref=e178]: 2 个片段 · Timeline revision 6 · 已保存
        - generic [ref=e179]:
          - button "撤销" [ref=e180] [cursor=pointer]
          - button "重做" [disabled] [ref=e184]
          - button "载入最新" [ref=e188] [cursor=pointer]
          - button "导出当前 Timeline" [active] [ref=e194] [cursor=pointer]
          - button "响度归一化开关" [ref=e198] [cursor=pointer]: 响度归一化：开启
          - generic [ref=e199]: 总时长 00:12.000
      - status [ref=e200]: 已更新完整混音响度归一化设置
      - status [ref=e201]: 响度归一化作用于完整最终混音：默认仅线性安全增益；线性不足时不会偷偷开启动态，必须在预览/导出时查看范围并单次确认；开启/关闭本身可被撤销，Agent 覆盖需授权。
      - dialog "归一化单次许可范围" [ref=e202]:
        - generic [ref=e203]:
          - strong [ref=e204]: 本次导出的响度归一化许可范围
          - paragraph [ref=e205]: 归一化作用于完整最终混音。默认仅线性安全增益；本地 FFmpeg 处理不调用付费 Provider，费用与技术许可分开；以下确认仅对当前 revision 与本次导出单次生效。
          - generic [ref=e206]:
            - checkbox "允许本次动态限幅" [ref=e207]
            - text: 允许本次动态限幅（线性不可行时可能使用显著压缩/限幅，最高约30dB衰减，非无损）
          - status [ref=e208]:
            - text: 范围摘要
            - code [ref=e209]: 1f68784a15e531f5060d485bc1f1e1ac498944d2cd96d6fd73da77eeaa0c3138
            - text: · Timeline revision 6 · 仅线性
          - alert [ref=e210]:
            - text: 本次归一化会改变以下受保护音频片段的有效输出（用户须明确同意此范围）：
            - list [ref=e211]:
              - listitem [ref=e212]:
                - code [ref=e213]: clip-5ee1a3c24cff4e25a4f004cc
                - text: ：effects.ducking.amount_db、effects.ducking.attack_ms、effects.ducking.enabled、effects.ducking.ratio、effects.ducking.release_ms、effects.ducking.threshold_db、volume
          - paragraph [ref=e214]: 忽略此授权不会开启动态处理。
          - paragraph [ref=e215]: 本次归一化会改变受保护音频片段的有效输出；请确认逐项范围。
        - generic [ref=e216]:
          - button "重新读取当前范围" [ref=e217] [cursor=pointer]
          - button "确认范围并授权本次处理" [ref=e218] [cursor=pointer]
          - button "取消" [ref=e219] [cursor=pointer]
      - generic [ref=e220]:
        - generic [ref=e221]:
          - text: 选择素材
          - combobox "选择素材" [ref=e222]:
            - option "请选择视频或音频"
            - option "dialogue-video-12s.mp4（视频）"
            - option "high-crest-music-12s.wav（音频）" [selected]
        - button "加入时间轴" [ref=e223] [cursor=pointer]
        - generic [ref=e225]:
          - text: 联动规则
          - combobox "联动规则" [ref=e226]:
            - option "保持音画/源字幕联动" [selected]
            - option "仅编辑当前轨"
        - generic [ref=e227]: 删除保留空隙；排序紧密重排；独立音乐和改时字幕不被暗中推动。
      - generic [ref=e228]:
        - generic [ref=e229]:
          - generic [ref=e230]: 轨 / Clip
          - generic [ref=e231]: 视频 V1
          - generic [ref=e236]: 原声 A1
          - generic [ref=e241]: 音乐 M1
          - generic [ref=e246]: 字幕 S1
        - generic [ref=e251]:
          - generic [ref=e252]:
            - generic [ref=e253]: 00:00.000
            - generic [ref=e254]: 00:03.000
            - generic [ref=e255]: 00:06.000
            - generic [ref=e256]: 00:09.000
            - generic [ref=e257]: 00:12.000
          - button "视频 V1 dialogue-video-12s.mp4 0.000秒" [ref=e259]:
            - generic [ref=e260]: dialogue-video-12s.mp4
            - generic [ref=e261]: 00:00.000 · 12.000s
          - button "音乐 M1 high-crest-music-12s.wav 0.000秒" [pressed] [ref=e264]:
            - generic [ref=e265]: high-crest-music-12s.wav
            - generic [ref=e266]: 00:00.000 · 12.000s
      - generic [ref=e268]:
        - generic [ref=e269]:
          - strong [ref=e276]: 音乐 M1 · high-crest-music-12s.wav
          - code [ref=e277]: clip-5ee1a3c24cff4e25a4f004cc
        - group [ref=e278]:
          - generic "画面效果与关键帧（音量）" [ref=e279] [cursor=pointer]
          - option "音量倍率" [selected]
        - generic [ref=e280]:
          - generic [ref=e281]:
            - text: 保留原片从（秒）
            - spinbutton "保留原片从（秒）" [ref=e282]: "0.000"
          - generic [ref=e283]:
            - text: 到（秒）
            - spinbutton "到（秒）" [ref=e284]: "12.000"
          - button "保存裁切" [ref=e285] [cursor=pointer]
          - generic [ref=e286]:
            - text: 成片位置（秒）
            - spinbutton "成片位置（秒）" [ref=e287]: "0.000"
          - button "保存位置" [ref=e288] [cursor=pointer]
        - generic [ref=e289]:
          - generic [ref=e290]:
            - text: 音量（0–4）
            - spinbutton "音量（0–4）" [ref=e291]: "2"
          - generic [ref=e292]:
            - checkbox "静音此片段" [ref=e293]
            - text: 静音此片段
          - button "保存声音" [ref=e294] [cursor=pointer]
          - generic [ref=e295]:
            - text: 音频淡入（秒）
            - spinbutton "音频淡入（秒）" [ref=e296]: "0.000"
          - generic [ref=e297]:
            - text: 音频淡出（秒）
            - spinbutton "音频淡出（秒）" [ref=e298]: "0.000"
          - button "保存音频淡入淡出" [ref=e299] [cursor=pointer]
          - generic [ref=e300]:
            - text: 交叉淡化（秒）
            - spinbutton "交叉淡化（秒）" [ref=e301]
          - button "与下一段交叉淡化" [disabled] [ref=e302]
          - paragraph [ref=e303]: J/L Cut：把“联动规则”设为“仅编辑当前轨”，再用上方成片位置/裁切提前或延后当前音频、延展音尾；画面与字幕不变，音频不得超过素材源区间。
          - generic [ref=e304]:
            - strong [ref=e305]: 音乐自动避让（仅影响音乐；检测处理后原声能量/间隙，不识别语义对白，纯静音原声不降低音乐）
            - generic [ref=e306]:
              - checkbox "自动避让开关" [checked] [ref=e307]
              - text: 启用自动避让
            - generic [ref=e308]:
              - text: 阈值 dBFS
              - spinbutton "自动避让阈值" [ref=e309]: "-30"
            - generic [ref=e310]:
              - text: 比率
              - spinbutton "自动避让比率" [ref=e311]: "4"
            - generic [ref=e312]:
              - text: 起音 ms
              - spinbutton "自动避让起音" [ref=e313]: "20"
            - generic [ref=e314]:
              - text: 释放 ms
              - spinbutton "自动避让释放" [ref=e315]: "250"
            - generic [ref=e316]:
              - text: 最大衰减 dB
              - spinbutton "自动避让最大衰减" [ref=e317]: "12"
            - button "保存自动避让" [ref=e318] [cursor=pointer]
            - paragraph [ref=e319]: 关闭仍保留效果记录与保护；Agent 改参数/删除或改原声侧链需精确授权。
        - generic [ref=e320]:
          - generic [ref=e321]:
            - text: 替换为
            - combobox "替换为" [ref=e322]:
              - option "选择同类素材" [selected]
              - option "high-crest-music-12s.wav"
          - button "替换片段" [disabled] [ref=e323]
          - button "删除片段" [ref=e324] [cursor=pointer]
      - generic [ref=e328]:
        - generic [ref=e332]:
          - text: 新字幕
          - textbox "新字幕" [ref=e333]:
            - /placeholder: 输入一句要显示的文字
        - generic [ref=e334]:
          - text: 开始秒
          - spinbutton "新字幕开始秒" [ref=e335]: "0.000"
        - generic [ref=e336]:
          - text: 结束秒
          - spinbutton "新字幕结束秒" [ref=e337]: "1.000"
        - button "添加字幕" [disabled] [ref=e338]
  - contentinfo [ref=e339]:
    - generic [ref=e340]: 多轨编辑 · 预览与导出
    - generic [ref=e341]: 版本 3.0.0-du06 · 构建 du06-e2e
```

# Test source

```ts
  1   | import { execFileSync } from "node:child_process";
  2   | import { mkdirSync, mkdtempSync, readFileSync, writeFileSync } from "node:fs";
  3   | import { tmpdir } from "node:os";
  4   | import { join } from "node:path";
  5   | import { expect, test, type Locator, type Page } from "@playwright/test";
  6   | import { createProject, registerUser } from "./helpers";
  7   | 
  8   | const SAMPLE_RATE = 48_000;
  9   | const SECONDS = 12;
  10  | const EXPECTED_SAMPLES = SAMPLE_RATE * SECONDS;
  11  | 
  12  | function videoFixture(directory: string): string {
  13  |   const path = join(directory, "dialogue-video-12s.mp4");
  14  |   execFileSync("ffmpeg", [
  15  |     "-nostdin", "-v", "error", "-xerror", "-y",
  16  |     "-f", "lavfi", "-i", `color=c=blue:s=320x180:r=30:d=${SECONDS}`,
  17  |     "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", path,
  18  |   ], { stdio: "pipe" });
  19  |   return path;
  20  | }
  21  | 
  22  | function highCrestWav(directory: string): string {
  23  |   const path = join(directory, "high-crest-music-12s.wav");
  24  |   const frames = EXPECTED_SAMPLES;
  25  |   const dataBytes = frames * 4;
  26  |   const wav = Buffer.alloc(44 + dataBytes);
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
> 99  |   expect(box!.y + box!.height).toBeLessThanOrEqual(viewport.height + 1);
      |                                ^ Error: expect(received).toBeLessThanOrEqual(expected)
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
  112 |   writeFileSync(screenshot.replace(/\.png$/, ".json"), JSON.stringify({
  113 |     viewport, dialog: box, body: bodyBox, actions: await actions.boundingBox(),
  114 |     dynamic: await dynamic.boundingBox(), horizontal,
  115 |   }, null, 2));
  116 |   for (const button of await dialog.getByRole("button").all()) {
  117 |     await expect(button).toBeInViewport();
  118 |     const rect = await button.boundingBox();
  119 |     expect(rect!.width).toBeGreaterThanOrEqual(80);
  120 |     expect(rect!.height).toBeLessThanOrEqual(80);
  121 |     await expect(button).toHaveCSS("writing-mode", "horizontal-tb");
  122 |   }
  123 |   await page.screenshot({ path: screenshot });
  124 | }
  125 | 
  126 | async function expectFailureLayoutUsable(page: Page, rendered: Locator, metricsPath: string): Promise<void> {
  127 |   const configure = rendered.getByRole("button", { name: "配置本次归一化许可" });
  128 |   const status = rendered.getByRole("status");
  129 |   const message = rendered.locator(".rendered-preview-feedback p").last();
  130 |   await expect(configure).toBeVisible();
  131 |   await expect(message).toBeVisible();
  132 |   await configure.scrollIntoViewIfNeeded();
  133 |   const boxes = {
  134 |     status: await status.boundingBox(),
  135 |     message: await message.boundingBox(),
  136 |     configure: await configure.boundingBox(),
  137 |   };
  138 |   writeFileSync(metricsPath, JSON.stringify({ viewport: page.viewportSize(), boxes }, null, 2));
  139 |   expect.soft(boxes.status!.width, "failed status must not collapse to a vertical strip").toBeGreaterThanOrEqual(200);
  140 |   expect.soft(boxes.configure!.width, "reconfiguration action must not collapse to a vertical strip").toBeGreaterThanOrEqual(200);
  141 |   expect.soft(boxes.configure!.height).toBeLessThanOrEqual(80);
  142 |   expect.soft(boxes.message!.width, "failure details must retain usable width").toBeGreaterThanOrEqual(200);
  143 |   const overlaps = (left: { x: number; y: number; width: number; height: number },
  144 |     right: { x: number; y: number; width: number; height: number }) =>
  145 |     left.x < right.x + right.width && right.x < left.x + left.width
  146 |     && left.y < right.y + right.height && right.y < left.y + left.height;
  147 |   expect.soft(overlaps(boxes.message!, boxes.configure!), "failure details must not overlap reconfiguration").toBe(false);
  148 |   expect.soft(overlaps(boxes.status!, boxes.configure!), "failed status must not overlap reconfiguration").toBe(false);
  149 |   await expect(configure).toBeInViewport();
  150 |   await expect(configure).toHaveCSS("writing-mode", "horizontal-tb");
  151 | }
  152 | 
  153 | test("DU07 HC07 failure retry + wide/narrow consent + dynamic 12s media + old artifact safety", async ({ page }, testInfo) => {
  154 |   test.setTimeout(420_000);
  155 |   await page.setViewportSize({ width: 1440, height: 700 });
  156 |   const directory = mkdtempSync(join(tmpdir(), "aiclip-du07-hc07-e2e-"));
  157 |   const mediaDirectory = process.env.AICLIP_DU07_E2E_MEDIA_DIR ?? join(directory, "media");
  158 |   mkdirSync(mediaDirectory, { recursive: true });
  159 |   const video = videoFixture(directory);
  160 |   const music = highCrestWav(directory);
  161 |   await registerUser(page, `du07hc07-${crypto.randomUUID().slice(0, 8)}`);
  162 |   await createProject(page, "DU07 HC07 动态归一化复验", "assets");
  163 |   const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  164 |   await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(video);
  165 |   await expect(page.getByRole("button", { name: /dialogue-video-12s\.mp4/ })).toBeVisible({ timeout: 30_000 });
  166 |   await page.getByLabel("上传配乐/音频", { exact: true }).setInputFiles(music);
  167 |   await expect(page.getByRole("button", { name: /high-crest-music-12s\.wav/ })).toBeVisible({ timeout: 30_000 });
  168 |   await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  169 |   for (const [label, revision] of [["dialogue-video-12s.mp4（视频）", 2], ["high-crest-music-12s.wav（音频）", 3]] as const) {
  170 |     await page.getByLabel("选择素材").selectOption({ label });
  171 |     await page.getByRole("button", { name: "加入时间轴" }).click();
  172 |     await expect(page.locator(".timeline-toolbar")).toContainText(`Timeline revision ${revision}`);
  173 |   }
  174 |   await page.getByRole("button", { name: /音乐 M1 high-crest-music-12s\.wav/ }).click();
  175 |   await page.getByLabel("音量（0–4）").fill("2");
  176 |   await page.getByRole("button", { name: "保存声音" }).click();
  177 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  178 |   await page.getByLabel("自动避让开关").check();
  179 |   await page.getByRole("button", { name: "保存自动避让" }).click();
  180 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(5);
  181 |   const musicClip = (await workspace(page, pid)).timeline.tracks.find((t: any) => t.role === "music").clips[0];
  182 |   await page.getByRole("button", { name: "响度归一化开关" }).click();
  183 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(6);
  184 | 
  185 |   // Reproduce the intentional linear-only denial and measure every reported
  186 |   // failure-layout viewport before attempting a direct, no-reload retry.
  187 |   await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  188 |   let dialog = page.getByRole("dialog", { name: "归一化单次许可范围" });
  189 |   await expect(dialog).toBeVisible();
  190 |   await dialog.locator(".clip-command-row").getByRole("button", { name: /确认/ }).click();
  191 |   await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_preview")?.status,
  192 |     { timeout: 120_000 }).toBe("failed");
  193 |   let state = await workspace(page, pid);
  194 |   const deniedPreview = state.jobs.find((j: any) => j.type === "timeline_preview");
  195 |   expect(deniedPreview.error_code).toBe("normalization_dynamic_authorization_required");
  196 |   const deniedPreviewId = deniedPreview.job_id as string;
  197 |   const rendered = page.locator(".rendered-preview");
  198 |   for (const [name, width, height] of [["wide-1440", 1440, 700], ["wide-1100", 1100, 700], ["narrow-360", 360, 640]] as const) {
  199 |     await page.setViewportSize({ width, height });
```