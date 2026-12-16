# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: du06.spec.ts >> DU06 GUI transition preflight + loopback Agent curves + real low-res preview/export + one undo
- Location: e2e\du06.spec.ts:35:1

# Error details

```
Error: expect(received).toBe(expected) // Object.is equality

Expected: 5
Received: 4

Call Log:
- Timeout 25000ms exceeded while waiting on the predicate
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
        - strong [ref=e20]: DU06 交叉溶解与推近
        - status [ref=e21]: 已保存 · revision 8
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
            - generic "red.mp4" [ref=e72]
            - generic [ref=e73]: 完成
          - progressbar "red.mp4 上传进度" [ref=e74]
        - generic [ref=e75]:
          - generic [ref=e76]:
            - generic "blue.mp4" [ref=e80]
            - generic [ref=e81]: 完成
          - progressbar "blue.mp4 上传进度" [ref=e82]
      - list "已上传素材" [ref=e83]:
        - listitem [ref=e84]:
          - button "red.mp4 5.00 秒 · 52 KB 含原声 SHA-256 19276e5d2c94…" [ref=e85] [cursor=pointer]:
            - generic [ref=e90]:
              - strong [ref=e91]: red.mp4
              - generic [ref=e92]: 5.00 秒 · 52 KB
              - generic [ref=e93]: 含原声
              - code [ref=e94]: SHA-256 19276e5d2c94…
        - listitem [ref=e95]:
          - button "blue.mp4 6.00 秒 · 62 KB 含原声 SHA-256 3a189b0c8d4a…" [ref=e96] [cursor=pointer]:
            - generic [ref=e101]:
              - strong [ref=e102]: blue.mp4
              - generic [ref=e103]: 6.00 秒 · 62 KB
              - generic [ref=e104]: 含原声
              - code [ref=e105]: SHA-256 3a189b0c8d4a…
      - generic [ref=e106]: 原片只读保存；真实素材始终是作品的主体，AI补充素材会单独标记。
    - region "智能剪辑" [ref=e111]:
      - generic [ref=e112]:
        - generic [ref=e113]:
          - generic [ref=e114]: 当前阶段
          - heading "智能剪辑" [level=1] [ref=e115]
        - generic [ref=e116]: 渲染预览 · Timeline revision 4
      - generic "Timeline即时预览区域" [ref=e119]:
        - generic "低清渲染预览" [ref=e120]:
          - button "渲染低清预览（640×360）" [ref=e121] [cursor=pointer]
          - status [ref=e122]: 复杂转场待低清渲染；下方即时画面不代表转场
        - generic [ref=e123]: 即时预览 · Timeline revision 4 · 复杂转场需上方渲染预览
      - region "真实粗剪工作流" [ref=e124]:
        - paragraph [ref=e133]: 已准备好手动剪辑。可在下方时间轴修改片段、字幕和配乐，完成后导出当前版本。
        - generic "任务状态" [ref=e134]:
          - generic [ref=e135]:
            - generic [ref=e136]:
              - strong [ref=e137]: agent_edit
              - generic [ref=e138]: 等待确认 · attempt 1
            - progressbar "agent_edit进度" [ref=e139]
            - button "取消任务" [ref=e140] [cursor=pointer]
    - complementary "AI 剪辑助手" [ref=e141]:
      - generic [ref=e142]:
        - generic [ref=e143]:
          - heading "AI 剪辑助手" [level=2] [ref=e148]
          - generic [ref=e149]: 待批准
        - generic "AI 上下文芯片" [ref=e150]:
          - generic [ref=e151]: 当前上下文
          - generic [ref=e152]:
            - generic [ref=e153]: 项目 DU06 交叉溶解与推近
            - generic [ref=e154]: 阶段 智能剪辑
            - generic [ref=e155]: Timeline revision 4
            - generic [ref=e156]:
              - text: 片段 red.mp4
              - button "移除上下文：片段 red.mp4" [ref=e157] [cursor=pointer]
            - button "附加下一镜上下文（两镜头转场）" [ref=e161] [cursor=pointer]
            - generic [ref=e162]:
              - text: 轨道 视频 V1
              - button "移除上下文：轨道 视频 V1" [ref=e163] [cursor=pointer]
            - generic [ref=e167]:
              - text: 播放位置 00:00.000
              - button "移除上下文：播放位置" [ref=e168] [cursor=pointer]
        - status [ref=e172]:
          - generic [ref=e176]: 已提交给 AI。规划期间仍可手动编辑时间轴；若时间轴变化，旧结果会冲突而不会覆盖。
        - region "AI 任务状态" [ref=e177]:
          - paragraph [ref=e178]:
            - strong [ref=e179]: 受保护的手动属性需要确认
          - paragraph [ref=e180]: E2E离线Agent测试提案
          - list [ref=e181]:
            - listitem [ref=e182]:
              - generic [ref=e183]:
                - 'checkbox "片段 clip-f9877f6faa92484598c4d62e · visual_opacity_policy：{\"fades\":[],\"keyframes\":[],\"opacity\":1,\"transitions\":[{\"duration_us\":1000000,\"from_clip_id\":\"clip-f9877f6faa92484598c4d62e\",\"id\":\"transition-37e008e7a5e86ac44717df4b\",\"parameters\":{},\"to_clip_id\":\"clip-f5a72bf4c7f14d308a130ce3\",\"type\":\"cross_dissolve\"}]} → {\"fades\":[],\"keyframes\":[{\"curve_end\":1,\"curve_start\":0,\"interpolation\":\"smoothstep\",\"property\":\"opacity\",\"time_us\":0,\"value\":0.2},{\"curve_end\":1,\"curve_start\":0,\"interpolation\":\"linear\",\"property\":\"opacity\",\"time_us\":2500000,\"value\":0.6},{\"curve_end\":1,\"curve_start\":0,\"interpolation\":\"linear\",\"property\":\"opacity\",\"time_us\":5000000,\"value\":1}],\"opacity\":1,\"transitions\":[{\"duration_us\":1000000,\"from_clip_id\":\"clip-f9877f6faa92484598c4d62e\",\"id\":\"transition-37e008e7a5e86ac44717df4b\",\"parameters\":{},\"to_clip_id\":\"clip-f5a72bf4c7f14d308a130ce3\",\"type\":\"cross_dissolve\"}]}" [checked] [ref=e184]'
                - generic [ref=e185]: "片段 clip-f9877f6faa92484598c4d62e · visual_opacity_policy：{\"fades\":[],\"keyframes\":[],\"opacity\":1,\"transitions\":[{\"duration_us\":1000000,\"from_clip_id\":\"clip-f9877f6faa92484598c4d62e\",\"id\":\"transition-37e008e7a5e86ac44717df4b\",\"parameters\":{},\"to_clip_id\":\"clip-f5a72bf4c7f14d308a130ce3\",\"type\":\"cross_dissolve\"}]} → {\"fades\":[],\"keyframes\":[{\"curve_end\":1,\"curve_start\":0,\"interpolation\":\"smoothstep\",\"property\":\"opacity\",\"time_us\":0,\"value\":0.2},{\"curve_end\":1,\"curve_start\":0,\"interpolation\":\"linear\",\"property\":\"opacity\",\"time_us\":2500000,\"value\":0.6},{\"curve_end\":1,\"curve_start\":0,\"interpolation\":\"linear\",\"property\":\"opacity\",\"time_us\":5000000,\"value\":1}],\"opacity\":1,\"transitions\":[{\"duration_us\":1000000,\"from_clip_id\":\"clip-f9877f6faa92484598c4d62e\",\"id\":\"transition-37e008e7a5e86ac44717df4b\",\"parameters\":{},\"to_clip_id\":\"clip-f5a72bf4c7f14d308a130ce3\",\"type\":\"cross_dissolve\"}]}"
          - button "允许本次覆盖" [ref=e186] [cursor=pointer]
          - paragraph [ref=e187]: 批准只绑定当前 revision、对象与这些字段，消费一次；时间轴或撤销变化后旧提案自动失效。
        - generic [ref=e188]:
          - generic [ref=e189]: 告诉 AI 想怎么改
          - textbox "告诉 AI 想怎么改" [ref=e190]:
            - /placeholder: 例如：把选中的片段缩短到 0.5 秒
          - button "发送给 AI" [disabled] [ref=e191]
          - paragraph [ref=e195]: AI 只能使用与 GUI 相同的受控编辑命令；不直接写文件、数据库或调用 FFmpeg。
    - region "多轨时间轴" [ref=e196]:
      - generic [ref=e197]:
        - generic [ref=e198]:
          - heading "多轨时间轴" [level=2] [ref=e199]
          - generic [ref=e200]: 4 个片段 · Timeline revision 4 · 已保存
        - generic [ref=e201]:
          - button "撤销" [ref=e202] [cursor=pointer]
          - button "重做" [disabled] [ref=e206]
          - button "载入最新" [ref=e210] [cursor=pointer]
          - button "导出当前 Timeline" [ref=e216] [cursor=pointer]
          - generic [ref=e220]: 总时长 00:10.000
      - status [ref=e221]: cross_dissolve；下游位移 -1.000s；独立音频/字幕保持原位
      - generic [ref=e222]:
        - generic [ref=e223]:
          - text: 选择素材
          - combobox "选择素材" [ref=e224]:
            - option "请选择视频或音频"
            - option "red.mp4（视频）"
            - option "blue.mp4（视频）" [selected]
        - button "加入时间轴" [ref=e225] [cursor=pointer]
        - generic [ref=e227]:
          - text: 联动规则
          - combobox "联动规则" [ref=e228]:
            - option "保持音画/源字幕联动" [selected]
            - option "仅编辑当前轨"
        - generic [ref=e229]: 删除保留空隙；排序紧密重排；独立音乐和改时字幕不被暗中推动。
      - generic [ref=e230]:
        - generic [ref=e231]:
          - generic [ref=e232]: 轨 / Clip
          - generic [ref=e233]: 视频 V1
          - generic [ref=e238]: 原声 A1
          - generic [ref=e243]: 音乐 M1
          - generic [ref=e248]: 字幕 S1
        - generic [ref=e253]:
          - generic [ref=e254]:
            - generic [ref=e255]: 00:00.000
            - generic [ref=e256]: 00:02.500
            - generic [ref=e257]: 00:05.000
            - generic [ref=e258]: 00:07.500
            - generic [ref=e259]: 00:10.000
          - generic [ref=e260]:
            - button "视频 V1 red.mp4 0.000秒" [pressed] [ref=e261]:
              - generic [ref=e262]: red.mp4
              - generic [ref=e263]: 00:00.000 · 5.000s
            - button "视频 V1 blue.mp4 4.000秒" [ref=e264]:
              - generic [ref=e265]: blue.mp4
              - generic [ref=e266]: 00:04.000 · 6.000s
          - generic [ref=e267]:
            - button "原声 A1 red.mp4 0.000秒" [ref=e268]:
              - generic [ref=e269]: red.mp4
              - generic [ref=e270]: 00:00.000 · 5.000s
            - button "原声 A1 blue.mp4 4.000秒" [ref=e271]:
              - generic [ref=e272]: blue.mp4
              - generic [ref=e273]: 00:04.000 · 6.000s
      - generic [ref=e276]:
        - generic [ref=e277]:
          - strong [ref=e284]: 视频 V1 · red.mp4
          - code [ref=e285]: clip-f9877f6faa92484598c4d62e
        - group [ref=e286]:
          - generic "画面效果与关键帧" [ref=e287] [cursor=pointer]
          - paragraph [ref=e288]: Registry du06.1 · 关键帧为片段局部微秒；预览近似，FFmpeg 为准。
          - generic [ref=e289]:
            - generic [ref=e290]:
              - text: 缩放
              - spinbutton "效果缩放" [ref=e291]: "1"
            - generic [ref=e292]:
              - text: 水平位置
              - spinbutton "效果水平位置" [ref=e293]: "0"
            - generic [ref=e294]:
              - text: 垂直位置
              - spinbutton "效果垂直位置" [ref=e295]: "0"
            - generic [ref=e296]:
              - text: 透明度
              - spinbutton "效果透明度" [ref=e297]: "1"
            - generic [ref=e298]:
              - text: 左裁切
              - spinbutton "效果左裁切" [ref=e299]: "0"
            - generic [ref=e300]:
              - text: 右裁切
              - spinbutton "效果右裁切" [ref=e301]: "0"
            - generic [ref=e302]:
              - text: 上裁切
              - spinbutton "效果上裁切" [ref=e303]: "0"
            - generic [ref=e304]:
              - text: 下裁切
              - spinbutton "效果下裁切" [ref=e305]: "0"
            - button "预检静态效果" [ref=e306]
            - button "移除效果" [ref=e307]
            - generic [ref=e308]:
              - text: 动态属性
              - combobox "动态属性" [ref=e309]:
                - option "缩放" [selected]
                - option "水平位置"
                - option "垂直位置"
                - option "透明度"
                - option "左裁切"
                - option "右裁切"
                - option "上裁切"
                - option "下裁切"
            - generic [ref=e310]:
              - text: 关键帧 JSON
              - textbox "关键帧 JSON" [ref=e311]:
                - /placeholder: "[{\"time_us\":0,\"value\":1,\"interpolation\":\"linear\"}]"
            - button "预检关键帧" [ref=e312]
            - button "三点缓慢推近" [ref=e313]
            - button "透明度淡入预设" [ref=e314]
          - generic [ref=e315]:
            - generic [ref=e316]:
              - text: 转场
              - combobox "转场" [ref=e317]:
                - option "硬切"
                - option "渐明"
                - option "渐暗"
                - option "淡黑"
                - option "交叉溶解" [selected]
            - generic [ref=e318]:
              - text: 转场时长秒
              - spinbutton "转场时长秒" [ref=e319]: "1"
            - generic [ref=e320]:
              - text: 转场局部位置秒（空为接缝）
              - spinbutton "转场局部位置秒" [ref=e321]
            - generic [ref=e322]:
              - text: 下游移动规则
              - combobox "下游移动规则" [ref=e323]:
                - option "视频及联动原声/源字幕；独立轨不动" [selected]
                - option "包括下游独立音频/字幕"
            - button "预检转场与时间变化" [ref=e324]
            - button "移除渐明" [ref=e325]
            - button "移除渐暗" [ref=e326]
        - generic [ref=e327]:
          - generic [ref=e328]:
            - text: 保留原片从（秒）
            - spinbutton "保留原片从（秒）" [ref=e329]: "0.000"
          - generic [ref=e330]:
            - text: 到（秒）
            - spinbutton "到（秒）" [ref=e331]: "5.000"
          - button "保存裁切" [ref=e332] [cursor=pointer]
          - generic [ref=e333]:
            - text: 成片位置（秒）
            - spinbutton "成片位置（秒）" [ref=e334]: "0.000"
          - button "保存位置" [ref=e335] [cursor=pointer]
        - generic [ref=e336]:
          - button "前移片段" [disabled] [ref=e337]: 前移
          - button "后移片段" [ref=e340] [cursor=pointer]: 后移
          - generic [ref=e343]:
            - text: 替换为
            - combobox "替换为" [ref=e344]:
              - option "选择同类素材" [selected]
              - option "red.mp4"
              - option "blue.mp4"
          - button "替换片段" [disabled] [ref=e345]
          - button "删除片段" [ref=e346] [cursor=pointer]
      - generic [ref=e350]:
        - generic [ref=e354]:
          - text: 新字幕
          - textbox "新字幕" [ref=e355]:
            - /placeholder: 输入一句要显示的文字
        - generic [ref=e356]:
          - text: 开始秒
          - spinbutton "新字幕开始秒" [ref=e357]: "0.000"
        - generic [ref=e358]:
          - text: 结束秒
          - spinbutton "新字幕结束秒" [ref=e359]: "1.000"
        - button "添加字幕" [disabled] [ref=e360]
  - contentinfo [ref=e361]:
    - generic [ref=e362]: 多轨编辑 · 预览与导出
    - generic [ref=e363]: 版本 3.0.0-du06 · 构建 du06-e2e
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
> 68  |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision, { timeout: 25_000 }).toBe(5);
      |                                                                                                      ^ Error: expect(received).toBe(expected) // Object.is equality
  69  |   let state = await workspace(page, pid);
  70  |   const agent = state.jobs.find((j: any) => j.type === "agent_edit");
  71  |   expect(agent.status).toBe("succeeded");
  72  |   const first = state.timeline.tracks.find((t: any) => t.kind === "video").clips.find((c: any) => c.timeline_start === 0);
  73  |   expect(first.effects[0].keyframes).toHaveLength(6);
  74  |   await expect(page.locator(".preview-revision")).toContainText("近似预览（关键帧）");
  75  |   const provider = await (await page.request.get(`${PROVIDER_ORIGIN}/requests`)).json();
  76  |   expect(provider.requests.at(-1).messages[1].content).toContain('"version":"du06.1"');
  77  |   await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  78  |   await expect(page.getByLabel("FFmpeg低清渲染预览")).toBeVisible({ timeout: 60_000 });
  79  |   state = await workspace(page, pid);
  80  |   const preview = state.jobs.find((j: any) => j.type === "timeline_preview");
  81  |   expect(preview.status).toBe("succeeded");
  82  |   expect(preview.result.config).toMatchObject({ width: 640, height: 360 });
  83  |   expect(state.artifacts).toHaveLength(0);
  84  |   const previewUrl = await page.getByLabel("FFmpeg低清渲染预览").getAttribute("src");
  85  |   const previewFile = join(directory, "preview.mp4");
  86  |   writeFileSync(previewFile, await (await page.request.get(previewUrl!)).body());
  87  |   const lowProbe = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-count_frames", "-show_streams", "-of", "json", previewFile], { encoding: "utf8" }));
  88  |   expect(lowProbe.streams.find((stream: any) => stream.codec_type === "video")).toMatchObject({ width: 640, height: 360, nb_read_frames: "300" });
  89  |   await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  90  |   await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_export")?.status,
  91  |     { timeout: 60_000 }).toBe("succeeded");
  92  |   state = await workspace(page, pid);
  93  |   const artifact = state.artifacts[0];
  94  |   const output = join(directory, "final.mp4");
  95  |   const bytes = await (await page.request.get(artifact.download_url)).body();
  96  |   writeFileSync(output, bytes);
  97  |   expect(createHash("sha256").update(bytes).digest("hex")).toBe(artifact.content_hash);
  98  |   const probe = JSON.parse(execFileSync("ffprobe", ["-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", output], { encoding: "utf8" }));
  99  |   expect(probe.streams.find((stream: any) => stream.codec_type === "video")).toMatchObject({ codec_name: "h264", pix_fmt: "yuv420p", width: 1280, height: 720, nb_read_frames: "300" });
  100 |   expect(Number(probe.format.duration)).toBeCloseTo(10, 1);
  101 |   execFileSync("ffmpeg", ["-v", "error", "-xerror", "-i", output, "-f", "null", "-"], { stdio: "pipe" });
  102 |   const samples = [0, 1.25, 2.5].map((time) => ({ time, rgb: pixel(output, time), expected: 253 * (time === 0 ? 0.2 : time === 1.25 ? 0.4 : 0.6) }));
  103 |   for (const sample of samples) expect(Math.abs(sample.rgb[0] - sample.expected)).toBeLessThanOrEqual(12);
  104 |   await testInfo.attach("du06-ir", { body: JSON.stringify(state.timeline, null, 2), contentType: "application/json" });
  105 |   await testInfo.attach("du06-media-metrics", { body: JSON.stringify({ probe, samples, lowProbe, sha256: artifact.content_hash }), contentType: "application/json" });
  106 |   await page.screenshot({ path: testInfo.outputPath("du06-effects.png"), fullPage: true });
  107 |   await page.getByRole("button", { name: "撤销", exact: true }).click();
  108 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(6);
  109 |   state = await workspace(page, pid);
  110 |   expect(state.timeline.transitions).toHaveLength(1); // GUI transition remains
  111 |   expect(state.timeline.tracks.find((t: any) => t.kind === "video").clips.find((c: any) => c.timeline_start === 0).effects).toEqual([]);
  112 |   expect((await page.request.get(artifact.download_url)).status()).toBe(200);
  113 |   await expect(page.getByLabel("FFmpeg低清渲染预览")).toHaveCount(0); // stale preview cannot persist after undo
  114 |   // Remove the GUI transition, then have the same loopback Agent command
  115 |   // service create both endpoints + curves in one batch from visible chips.
  116 |   await page.getByRole("button", { name: "撤销", exact: true }).click();
  117 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(7);
  118 |   await page.getByRole("button", { name: /视频 V1 red\.mp4 0\.000秒/ }).click();
  119 |   await assistant.getByRole("button", { name: "附加下一镜上下文（两镜头转场）" }).click();
  120 |   await expect(assistant.getByText(/下一镜 blue\.mp4/)).toBeVisible();
  121 |   await assistant.getByLabel("告诉 AI 想怎么改").fill("E2E_DU06_EFFECTS WITH_TRANSITION 两镜交叉溶解与推近透明度");
  122 |   await assistant.getByRole("button", { name: "发送给 AI" }).click();
  123 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision, { timeout: 25_000 }).toBe(8);
  124 |   state = await workspace(page, pid);
  125 |   expect(state.timeline.duration_us).toBe(10_000_000);
  126 |   expect(state.timeline.transitions[0].type).toBe("cross_dissolve");
  127 |   await page.getByRole("button", { name: "撤销", exact: true }).click();
  128 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(9);
  129 |   state = await workspace(page, pid);
  130 |   expect(state.timeline.duration_us).toBe(11_000_000);
  131 |   expect(state.timeline.transitions).toEqual([]);
  132 |   expect(state.timeline.tracks.find((t: any) => t.kind === "video").clips.every((c: any) => c.effects.length === 0)).toBe(true);
  133 | });
  134 | 
  135 | test("DU06 fixed browser/FFmpeg opacity vectors and Chinese subtitle timing", async ({ page }, testInfo) => {
  136 |   test.setTimeout(180_000);
  137 |   const directory = mkdtempSync(join(tmpdir(), "aiclip-du06-samples-"));
  138 |   const media = mediaFixture("red", 5, directory);
  139 |   await registerUser(page, `du06rgb-${crypto.randomUUID().slice(0, 8)}`);
  140 |   await createProject(page, "DU06 预览一致性", "assets");
  141 |   const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  142 |   await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(media);
  143 |   await expect(page.getByRole("button", { name: /red\.mp4/ })).toBeVisible({ timeout: 30_000 });
  144 |   await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  145 |   await page.getByLabel("选择素材").selectOption({ label: "red.mp4（视频）" });
  146 |   await page.getByRole("button", { name: "加入时间轴" }).click();
  147 |   await page.getByRole("button", { name: /视频 V1 red\.mp4 0\.000秒/ }).click();
  148 |   await page.getByText("画面效果与关键帧", { exact: true }).click();
  149 |   await page.getByRole("button", { name: "透明度淡入预设" }).click();
  150 |   await expect(page.getByRole("region", { name: "提交前效果变化" })).toBeVisible();
  151 |   await page.getByRole("button", { name: "应用已预检效果" }).click();
  152 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(3);
  153 |   await page.getByLabel("新字幕", { exact: true }).fill("中文字幕固定采样");
  154 |   await page.getByLabel("新字幕开始秒").fill("1");
  155 |   await page.getByLabel("新字幕结束秒").fill("3");
  156 |   await page.getByRole("button", { name: "添加字幕", exact: true }).click();
  157 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  158 |   await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  159 |   await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_export")?.status,
  160 |     { timeout: 60_000 }).toBe("succeeded");
  161 |   const state = await workspace(page, pid), artifact = state.artifacts[0];
  162 |   const output = join(directory, "opacity-subtitle.mp4");
  163 |   writeFileSync(output, await (await page.request.get(artifact.download_url)).body());
  164 |   const vector = [];
  165 |   for (const time of [0, 1.25, 2.5, 3.75, 4.9]) {
  166 |     await seek(page, Math.round(time * 1e6));
  167 |     const video = page.getByLabel("Timeline即时预览", { exact: true });
  168 |     await expect.poll(() => video.evaluate((el) => (el as HTMLVideoElement).readyState)).toBeGreaterThanOrEqual(2);
```