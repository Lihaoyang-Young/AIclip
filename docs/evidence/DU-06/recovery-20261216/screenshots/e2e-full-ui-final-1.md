# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: du04.spec.ts >> Chromium edits each Timeline operation with immediate preview and real FFmpeg export
- Location: e2e\du04.spec.ts:142:1

# Error details

```
Error: expect(received).toBe(expected) // Object.is equality

Expected: 14
Received: 15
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
        - strong [ref=e20]: DU04 多轨手动编辑
        - status [ref=e21]: 已保存 · revision 40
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
        - generic [ref=e59]: "3"
      - generic [ref=e60]:
        - generic [ref=e61]: 上传真实 MP4
        - button "上传真实 MP4" [ref=e62]
        - paragraph [ref=e63]: 逐文件校验并保留原始素材；同名文件不会互相覆盖。
        - generic [ref=e64]: 上传配乐/音频
        - button "上传配乐/音频" [ref=e65]
      - generic "上传进度" [ref=e66]:
        - generic [ref=e67]:
          - generic [ref=e68]:
            - generic "edit-red.mp4" [ref=e72]
            - generic [ref=e73]: 完成
          - progressbar "edit-red.mp4 上传进度" [ref=e74]
        - generic [ref=e75]:
          - generic [ref=e76]:
            - generic "edit-blue.mp4" [ref=e80]
            - generic [ref=e81]: 完成
          - progressbar "edit-blue.mp4 上传进度" [ref=e82]
        - generic [ref=e83]:
          - generic [ref=e84]:
            - generic "edit-music.wav" [ref=e88]
            - generic [ref=e89]: 完成
          - progressbar "edit-music.wav 上传进度" [ref=e90]
      - list "已上传素材" [ref=e91]:
        - listitem [ref=e92]:
          - button "edit-red.mp4 2.00 秒 · 22 KB 含原声 SHA-256 9ca73c9dc5b9…" [ref=e93] [cursor=pointer]:
            - generic [ref=e98]:
              - strong [ref=e99]: edit-red.mp4
              - generic [ref=e100]: 2.00 秒 · 22 KB
              - generic [ref=e101]: 含原声
              - code [ref=e102]: SHA-256 9ca73c9dc5b9…
        - listitem [ref=e103]:
          - button "edit-blue.mp4 1.00 秒 · 12 KB 含原声 SHA-256 b45676e968ff…" [ref=e104] [cursor=pointer]:
            - generic [ref=e109]:
              - strong [ref=e110]: edit-blue.mp4
              - generic [ref=e111]: 1.00 秒 · 12 KB
              - generic [ref=e112]: 含原声
              - code [ref=e113]: SHA-256 b45676e968ff…
        - listitem [ref=e114]:
          - button "edit-music.wav 1.00 秒 · 86 KB 本地配乐/音频 SHA-256 85db1728a84f…" [ref=e115] [cursor=pointer]:
            - generic [ref=e120]:
              - strong [ref=e121]: edit-music.wav
              - generic [ref=e122]: 1.00 秒 · 86 KB
              - generic [ref=e123]: 本地配乐/音频
              - code [ref=e124]: SHA-256 85db1728a84f…
      - generic [ref=e125]: 原片只读保存；真实素材始终是作品的主体，AI补充素材会单独标记。
    - region "智能剪辑" [ref=e130]:
      - generic [ref=e131]:
        - generic [ref=e132]:
          - generic [ref=e133]: 当前阶段
          - heading "智能剪辑" [level=1] [ref=e134]
        - generic [ref=e135]: 即时预览 · Timeline revision 15
      - generic "Timeline即时预览区域" [ref=e138]:
        - generic [ref=e139]: 无视频区间 · 黑色背景
        - generic:
          - paragraph: 字幕已修改
        - generic [ref=e140]:
          - button "播放时间轴" [ref=e141] [cursor=pointer]
          - slider "时间轴播放位置" [ref=e144]: "100000"
          - generic [ref=e145]: 00:00.100 / 00:03.500
        - generic [ref=e146]: 即时预览 · Timeline revision 15 · 不触发全片渲染
      - region "真实粗剪工作流" [ref=e147]:
        - paragraph [ref=e156]: 已准备好手动剪辑。可在下方时间轴修改片段、字幕和配乐，完成后导出当前版本。
        - generic "任务状态" [ref=e157]:
          - generic [ref=e158]:
            - generic [ref=e159]:
              - strong [ref=e160]: Timeline 手动编辑导出
              - generic [ref=e161]: 已完成 · attempt 1
            - progressbar "Timeline 手动编辑导出进度" [ref=e162]
          - generic [ref=e163]:
            - generic [ref=e164]:
              - strong [ref=e165]: Timeline 手动编辑导出
              - generic [ref=e166]: 已完成 · attempt 1
            - progressbar "Timeline 手动编辑导出进度" [ref=e167]
          - generic [ref=e168]:
            - generic [ref=e169]:
              - strong [ref=e170]: Timeline 手动编辑导出
              - generic [ref=e171]: 已完成 · attempt 1
            - progressbar "Timeline 手动编辑导出进度" [ref=e172]
          - generic [ref=e173]:
            - generic [ref=e174]:
              - strong [ref=e175]: Timeline 手动编辑导出
              - generic [ref=e176]: 已完成 · attempt 1
            - progressbar "Timeline 手动编辑导出进度" [ref=e177]
    - complementary "AI 剪辑助手" [ref=e178]:
      - generic [ref=e179]:
        - generic [ref=e180]:
          - heading "AI 剪辑助手" [level=2] [ref=e185]
          - generic [ref=e186]: DU-06
        - generic "AI 上下文芯片" [ref=e187]:
          - generic [ref=e188]: 当前上下文
          - generic [ref=e189]:
            - generic [ref=e190]: 项目 DU04 多轨手动编辑
            - generic [ref=e191]: 阶段 智能剪辑
            - generic [ref=e192]: Timeline revision 15
            - generic [ref=e193]:
              - text: 片段 edit-red.mp4
              - button "移除上下文：片段 edit-red.mp4" [ref=e194] [cursor=pointer]
            - button "附加下一镜上下文（两镜头转场）" [ref=e198] [cursor=pointer]
            - generic [ref=e199]:
              - text: 轨道 视频 V1
              - button "移除上下文：轨道 视频 V1" [ref=e200] [cursor=pointer]
            - generic [ref=e204]:
              - text: 播放位置 00:00.100
              - button "移除上下文：播放位置" [ref=e205] [cursor=pointer]
        - generic [ref=e209]:
          - generic [ref=e210]: 告诉 AI 想怎么改
          - textbox "告诉 AI 想怎么改" [ref=e211]:
            - /placeholder: 例如：把选中的片段缩短到 0.5 秒
          - button "发送给 AI" [disabled] [ref=e212]
          - paragraph [ref=e216]: AI 只能使用与 GUI 相同的受控编辑命令；不直接写文件、数据库或调用 FFmpeg。
    - region "多轨时间轴" [ref=e217]:
      - generic [ref=e218]:
        - generic [ref=e219]:
          - heading "多轨时间轴" [level=2] [ref=e220]
          - generic [ref=e221]: 6 个片段 · Timeline revision 15 · 已保存
        - generic [ref=e222]:
          - button "撤销" [ref=e223] [cursor=pointer]
          - button "重做" [disabled] [ref=e227]
          - button "载入最新" [ref=e231] [cursor=pointer]
          - button "导出当前 Timeline" [ref=e237] [cursor=pointer]
          - generic [ref=e241]: 总时长 00:03.500
      - status [ref=e242]: 已创建 revision 15 的真实 FFmpeg 导出任务。
      - generic [ref=e243]:
        - generic [ref=e244]:
          - text: 选择素材
          - combobox "选择素材" [ref=e245]:
            - option "请选择视频或音频"
            - option "edit-red.mp4（视频）"
            - option "edit-blue.mp4（视频）"
            - option "edit-music.wav（音频）" [selected]
        - button "加入时间轴" [ref=e246] [cursor=pointer]
        - generic [ref=e248]:
          - text: 联动规则
          - combobox "联动规则" [ref=e249]:
            - option "保持音画/源字幕联动" [selected]
            - option "仅编辑当前轨"
        - generic [ref=e250]: 删除保留空隙；排序紧密重排；独立音乐和改时字幕不被暗中推动。
      - generic [ref=e251]:
        - generic [ref=e252]:
          - generic [ref=e253]: 轨 / Clip
          - generic [ref=e254]: 视频 V1
          - generic [ref=e259]: 原声 A1
          - generic [ref=e264]: 音乐 M1
          - generic [ref=e269]: 字幕 S1
        - generic [ref=e274]:
          - generic [ref=e275]:
            - generic [ref=e276]: 00:00.000
            - generic [ref=e277]: 00:00.875
            - generic [ref=e278]: 00:01.750
            - generic [ref=e279]: 00:02.625
            - generic [ref=e280]: 00:03.500
          - generic [ref=e281]:
            - button "视频 V1 edit-red.mp4 0.250秒" [pressed] [ref=e282]:
              - generic [ref=e283]: edit-red.mp4
              - generic [ref=e284]: 00:00.250 · 2.000s
            - button "视频 V1 edit-red.mp4 2.500秒" [ref=e285]:
              - generic [ref=e286]: edit-red.mp4
              - generic [ref=e287]: 00:02.500 · 1.000s
          - generic [ref=e288]:
            - button "原声 A1 edit-red.mp4 0.250秒" [ref=e289]:
              - generic [ref=e290]: edit-red.mp4
              - generic [ref=e291]: 00:00.250 · 2.000s
            - button "原声 A1 edit-red.mp4 2.500秒" [ref=e292]:
              - generic [ref=e293]: edit-red.mp4
              - generic [ref=e294]: 00:02.500 · 1.000s
          - button "音乐 M1 edit-music.wav 0.250秒" [ref=e296]:
            - generic [ref=e297]: edit-music.wav
            - generic [ref=e298]: 00:00.250 · 0.500s
          - button "字幕 S1 字幕已修改 0.050秒" [ref=e300]:
            - generic [ref=e301]: 字幕已修改
            - generic [ref=e302]: 00:00.050 · 0.300s
      - generic [ref=e303]:
        - generic [ref=e304]:
          - strong [ref=e311]: 视频 V1 · edit-red.mp4
          - code [ref=e312]: clip-05ac3e12c2bf4788b67422da
        - group [ref=e313]:
          - generic "画面效果与关键帧" [ref=e314] [cursor=pointer]
          - option "缩放" [selected]
          - option "水平位置"
          - option "垂直位置"
          - option "透明度"
          - option "左裁切"
          - option "右裁切"
          - option "上裁切"
          - option "下裁切"
          - option "硬切"
          - option "渐明"
          - option "渐暗"
          - option "淡黑"
          - option "交叉溶解" [selected]
          - option "视频及联动原声/源字幕；独立轨不动" [selected]
          - option "包括下游独立音频/字幕"
        - generic [ref=e315]:
          - generic [ref=e316]:
            - text: 保留原片从（秒）
            - spinbutton "保留原片从（秒）" [ref=e317]: "0.000"
          - generic [ref=e318]:
            - text: 到（秒）
            - spinbutton "到（秒）" [ref=e319]: "2.000"
          - button "保存裁切" [ref=e320] [cursor=pointer]
          - generic [ref=e321]:
            - text: 成片位置（秒）
            - spinbutton "成片位置（秒）" [ref=e322]: "0.250"
          - button "保存位置" [ref=e323] [cursor=pointer]
        - generic [ref=e324]:
          - button "前移片段" [disabled] [ref=e325]: 前移
          - button "后移片段" [ref=e328] [cursor=pointer]: 后移
          - generic [ref=e331]:
            - text: 替换为
            - combobox "替换为" [ref=e332]:
              - option "选择同类素材" [selected]
              - option "edit-red.mp4"
              - option "edit-blue.mp4"
          - button "替换片段" [disabled] [ref=e333]
          - button "删除片段" [ref=e334] [cursor=pointer]
      - generic [ref=e338]:
        - generic [ref=e342]:
          - text: 新字幕
          - textbox "新字幕" [ref=e343]:
            - /placeholder: 输入一句要显示的文字
        - generic [ref=e344]:
          - text: 开始秒
          - spinbutton "新字幕开始秒" [ref=e345]: "0.1"
        - generic [ref=e346]:
          - text: 结束秒
          - spinbutton "新字幕结束秒" [ref=e347]: "0.4"
        - button "添加字幕" [disabled] [ref=e348]
  - contentinfo [ref=e349]:
    - generic [ref=e350]: 多轨编辑 · 预览与导出
    - generic [ref=e351]: 版本 3.0.0-du06 · 构建 du06-e2e
```

# Test source

```ts
  1   | import { execFileSync } from "node:child_process";
  2   | import { createHash } from "node:crypto";
  3   | import { mkdtempSync, writeFileSync } from "node:fs";
  4   | import { tmpdir } from "node:os";
  5   | import { join } from "node:path";
  6   | import { expect, test, type Page, type TestInfo } from "@playwright/test";
  7   | import { createProject, registerUser } from "./helpers";
  8   | 
  9   | function mediaFixture(name: string, color: string, seconds: number): string {
  10  |   const directory = mkdtempSync(join(tmpdir(), "aiclip-du04-media-"));
  11  |   const file = join(directory, name);
  12  |   execFileSync("ffmpeg", [
  13  |     "-nostdin", "-v", "error", "-xerror", "-y",
  14  |     "-f", "lavfi", "-i", `color=c=${color}:s=320x180:r=30:d=${seconds}`,
  15  |     "-f", "lavfi", "-i", `sine=frequency=1000:sample_rate=48000:duration=${seconds}`,
  16  |     "-map", "0:v:0", "-map", "1:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", file,
  17  |   ], { stdio: "pipe" });
  18  |   return file;
  19  | }
  20  | 
  21  | function audioFixture(): string {
  22  |   const directory = mkdtempSync(join(tmpdir(), "aiclip-du04-music-"));
  23  |   const file = join(directory, "edit-music.wav");
  24  |   execFileSync("ffmpeg", [
  25  |     "-nostdin", "-v", "error", "-xerror", "-y",
  26  |     "-f", "lavfi", "-i", "sine=frequency=320:sample_rate=44100:duration=1", file,
  27  |   ], { stdio: "pipe" });
  28  |   return file;
  29  | }
  30  | 
  31  | async function workspace(page: Page) {
  32  |   const projectId = /\/projects\/([^/]+)\//.exec(page.url())![1];
  33  |   const response = await page.request.get(`/api/projects/${projectId}/workspace`);
  34  |   expect(response.status()).toBe(200);
  35  |   return await response.json() as any;
  36  | }
  37  | 
  38  | async function exportAndDecode(page: Page, label: string, testInfo: TestInfo, outputDir: string) {
  39  |   const before = await workspace(page);
  40  |   const oldJobs = new Set(before.jobs.map((job: any) => job.job_id));
  41  |   const timelineRevision = before.timeline.revision as number;
  42  |   await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  43  |   let completed: any;
  44  |   await expect.poll(async () => {
  45  |     const current = await workspace(page);
  46  |     completed = current.jobs.find((job: any) => job.type === "timeline_export" && !oldJobs.has(job.job_id));
  47  |     return completed?.status;
  48  |   }, { timeout: 45_000, intervals: [250, 500, 1000] }).toBe("succeeded");
> 49  |   expect(completed.result.timeline_revision).toBe(timelineRevision);
      |                                              ^ Error: expect(received).toBe(expected) // Object.is equality
  50  |   const current = await workspace(page);
  51  |   const artifact = current.artifacts.find((item: any) => item.job_id === completed.job_id && item.current);
  52  |   expect(artifact).toBeTruthy();
  53  |   const downloaded = await page.request.get(artifact.download_url);
  54  |   expect(downloaded.status()).toBe(200);
  55  |   const bytes = await downloaded.body();
  56  |   expect(createHash("sha256").update(bytes).digest("hex")).toBe(artifact.content_hash);
  57  |   const media = join(outputDir, `${label}-r${timelineRevision}.mp4`);
  58  |   writeFileSync(media, bytes);
  59  |   const probe = JSON.parse(execFileSync("ffprobe", [
  60  |     "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", media,
  61  |   ], { encoding: "utf8" }));
  62  |   execFileSync("ffmpeg", ["-v", "error", "-xerror", "-i", media, "-f", "null", "-"], { stdio: "pipe" });
  63  |   const video = probe.streams.find((stream: any) => stream.codec_type === "video");
  64  |   const audio = probe.streams.find((stream: any) => stream.codec_type === "audio");
  65  |   expect(video.codec_name).toBe("h264");
  66  |   expect(video.pix_fmt).toBe("yuv420p");
  67  |   expect([video.width, video.height, video.r_frame_rate]).toEqual([1280, 720, "30/1"]);
  68  |   expect(Number(video.nb_read_frames)).toBeGreaterThan(0);
  69  |   const expectedFrames = Math.max(...before.timeline.tracks.flatMap((track: any) =>
  70  |     track.clips.map((clip: any) => Math.max(
  71  |       Math.round(clip.timeline_start * 30 / 1_000_000) + 1,
  72  |       Math.round((clip.timeline_start + clip.duration_us) * 30 / 1_000_000),
  73  |     )),
  74  |   ));
  75  |   expect(Number(video.nb_read_frames)).toBe(expectedFrames);
  76  |   // Inspect actual output pixels after every GUI edit, including the black
  77  |   // intervals left by trim/delete/move. Read above the subtitle baseline.
  78  |   const videos = before.timeline.tracks.find((track: any) => track.kind === "video").clips;
  79  |   const probeTimes = new Set<number>([0.1]);
  80  |   for (const clip of videos) probeTimes.add((clip.timeline_start + clip.duration_us / 2) / 1_000_000);
  81  |   for (let frame = 3; frame < expectedFrames; frame += 15) probeTimes.add(frame / 30);
  82  |   for (const seconds of probeTimes) {
  83  |     if (seconds >= expectedFrames / 30) continue;
  84  |     const pixels = execFileSync("ffmpeg", [
  85  |       "-v", "error", "-ss", String(seconds), "-i", media, "-frames:v", "1",
  86  |       "-vf", "crop=16:16:100:100", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
  87  |     ]);
  88  |     expect(pixels.length).toBe(16 * 16 * 3);
  89  |     const means = [0, 1, 2].map((channel) => {
  90  |       let sum = 0;
  91  |       for (let index = channel; index < pixels.length; index += 3) sum += pixels[index];
  92  |       return sum / (16 * 16);
  93  |     });
  94  |     const frameTime = Math.round(seconds * 30) / 30;
  95  |     const clip = videos.find((item: any) => item.timeline_start / 1_000_000 <= frameTime &&
  96  |       frameTime < (item.timeline_start + item.duration_us) / 1_000_000);
  97  |     const asset = before.assets.find((item: any) => item.asset_id === clip?.asset_id);
  98  |     if (!clip) expect(Math.max(...means)).toBeLessThan(8);
  99  |     else if (asset.display_name.includes("red")) {
  100 |       expect(means[0]).toBeGreaterThan(180);
  101 |       expect(means[2]).toBeLessThan(15);
  102 |     } else {
  103 |       expect(asset.display_name).toContain("blue");
  104 |       expect(means[2]).toBeGreaterThan(180);
  105 |       expect(means[0]).toBeLessThan(15);
  106 |     }
  107 |   }
  108 |   expect([audio.codec_name, audio.sample_rate, audio.channels]).toEqual(["aac", "48000", 2]);
  109 |   if (label === "06-music-move" || label === "07-original-volume") {
  110 |     const pcm = execFileSync("ffmpeg", [
  111 |       "-v", "error", "-i", media, "-ac", "1", "-ar", "48000", "-f", "s16le", "-",
  112 |     ]);
  113 |     function toneAmplitude(start: number, duration: number, frequency: number) {
  114 |       let real = 0;
  115 |       let imaginary = 0;
  116 |       const count = Math.round(duration * 48000);
  117 |       const first = Math.round(start * 48000);
  118 |       for (let index = 0; index < count; index += 1) {
  119 |         const sample = pcm.readInt16LE((first + index) * 2);
  120 |         const angle = 2 * Math.PI * frequency * index / 48000;
  121 |         real += sample * Math.cos(angle);
  122 |         imaginary += sample * Math.sin(angle);
  123 |       }
  124 |       return 2 * Math.hypot(real, imaginary) / count;
  125 |     }
  126 |     const musicDuring = toneAmplitude(0.3, 0.1, 320);
  127 |     expect(musicDuring).toBeGreaterThan(1000);
  128 |     expect(toneAmplitude(0.05, 0.1, 320)).toBeLessThan(musicDuring * 0.05);
  129 |     expect(toneAmplitude(0.85, 0.1, 320)).toBeLessThan(musicDuring * 0.05);
  130 |     if (label === "07-original-volume") {
  131 |       const quiet = toneAmplitude(0.05, 0.1, 1000);
  132 |       const unchanged = toneAmplitude(2.05, 0.1, 1000);
  133 |       expect(quiet / unchanged).toBeGreaterThan(0.2);
  134 |       expect(quiet / unchanged).toBeLessThan(0.3);
  135 |     }
  136 |   }
  137 |   expect(completed.result.subtitles_vtt ?? "").toContain(label === "04-subtitle" ? "字幕已修改" : "");
  138 |   await testInfo.attach(`du04-${label}`, { path: media, contentType: "video/mp4" });
  139 |   return { media, probe, artifact, job: completed };
  140 | }
  141 | 
  142 | test("Chromium edits each Timeline operation with immediate preview and real FFmpeg export", async ({ page }, testInfo) => {
  143 |   test.setTimeout(300_000);
  144 |   const red = mediaFixture("edit-red.mp4", "red", 2);
  145 |   const blue = mediaFixture("edit-blue.mp4", "blue", 1);
  146 |   const music = audioFixture();
  147 |   const outputDir = mkdtempSync(join(tmpdir(), "aiclip-du04-outputs-"));
  148 |   const exportRequests: string[] = [];
  149 |   page.on("request", (request) => { if (/\/export-jobs$/.test(request.url())) exportRequests.push(request.url()); });
```