# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: du01.spec.ts >> four-stage navigation and project deep-link refresh stay usable
- Location: e2e\du01.spec.ts:21:1

# Error details

```
Error: expect(locator).toBeVisible() failed

Locator: getByRole('heading', { name: '拍摄规划', level: 1 })
Expected: visible
Timeout: 5000ms
Error: element(s) not found

Call log:
  - Expect "toBeVisible" getByRole('heading', { name: '拍摄规划', level: 1 }) with timeout 5000ms
  - waiting for getByRole('heading', { name: '拍摄规划', level: 1 })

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
  - strong: DU01 四阶段
  - status: 已保存 · revision 3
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
    - text: 0 上传真实 MP4
    - button "上传真实 MP4"
    - paragraph: 逐文件校验并保留原始素材；同名文件不会互相覆盖。
    - text: 上传配乐/音频
    - button "上传配乐/音频"
    - heading "还没有素材" [level=3]
    - paragraph: 选择 MP4 后，这里会显示真实hash、可剪范围和原片预览。
    - text: 原片只读保存；真实素材始终是作品的主体，AI补充素材会单独标记。
  - region "智能剪辑":
    - text: 当前阶段
    - heading "智能剪辑" [level=1]
    - text: 即时预览 · Timeline revision 1 先把视频加入时间轴
    - button "播放时间轴"
    - slider "时间轴播放位置": "0"
    - text: 00:00.000 / 00:00.000 即时预览 · Timeline revision 1 · 不触发全片渲染
    - region "真实粗剪工作流":
      - paragraph: 可在下方时间轴加入素材开始手动剪辑，或到素材准备阶段评估素材并生成剪辑计划。
  - complementary "AI 剪辑助手":
    - heading "AI 剪辑助手" [level=2]
    - text: DU-06 当前上下文 项目 DU01 四阶段 阶段 智能剪辑 Timeline revision 1 播放位置 00:00.000
    - button "移除上下文：播放位置"
    - text: 告诉 AI 想怎么改
    - textbox "告诉 AI 想怎么改":
      - /placeholder: 例如：把选中的片段缩短到 0.5 秒
    - button "发送给 AI" [disabled]
    - paragraph: AI 只能使用与 GUI 相同的受控编辑命令；不直接写文件、数据库或调用 FFmpeg。
  - region "多轨时间轴":
    - heading "多轨时间轴" [level=2]
    - text: 0 个片段 · Timeline revision 1 · 已保存
    - button "撤销" [disabled]
    - button "重做" [disabled]
    - button "载入最新"
    - button "导出当前 Timeline" [disabled]
    - text: 总时长 00:00.000 选择素材
    - combobox "选择素材":
      - option "请选择视频或音频" [selected]
    - button "加入时间轴" [disabled]
    - text: 联动规则
    - combobox "联动规则":
      - option "保持音画/源字幕联动" [selected]
      - option "仅编辑当前轨"
    - text: 删除保留空隙；排序紧密重排；独立音乐和改时字幕不被暗中推动。 轨 / Clip 视频 V1 原声 A1 音乐 M1 字幕 S1 00:00.000 00:00.000 00:00.000 00:00.000 00:00.000 新字幕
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
  1  | import { expect, test } from "@playwright/test";
  2  | import { createProject, goHome, registerUser } from "./helpers";
  3  | import { API_ORIGIN } from "./server";
  4  | 
  5  | test("project home reads real API metadata and both entries create real projects", async ({ page, request }) => {
  6  |   const response = await request.get("/api/meta");
  7  |   expect(response.ok()).toBeTruthy();
  8  |   const meta = await response.json();
  9  |   expect(meta.baseline_commit).toBe("7bdbd350568eac7f90bbe74253e5bc8818bc9aea");
  10 |   expect(meta.stages.map((stage: { key: string }) => stage.key)).toEqual(["planning", "assets", "editing", "delivery"]);
  11 | 
  12 |   await registerUser(page);
  13 |   await expect(page.locator(".service-badge")).toHaveText(meta.version);
  14 |   await createProject(page, "DU01 创意入口", "idea");
  15 |   await expect(page.getByRole("heading", { level: 1, name: "拍摄规划" })).toBeVisible();
  16 |   await goHome(page);
  17 |   await createProject(page, "DU01 素材入口", "assets");
  18 |   await expect(page.getByRole("heading", { level: 1, name: "素材准备" })).toBeVisible();
  19 | });
  20 | 
  21 | test("four-stage navigation and project deep-link refresh stay usable", async ({ page }) => {
  22 |   await registerUser(page);
  23 |   const projectId = await createProject(page, "DU01 四阶段", "idea");
  24 |   await page.goto(`/projects/${projectId}/workspace/editing`);
  25 |   await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  26 |   await expect(page.locator(".save-state")).toContainText("已保存");
  27 |   await page.reload();
  28 |   await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  29 |   for (const stage of ["拍摄规划", "素材准备", "智能剪辑", "成片交付"]) {
  30 |     await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: new RegExp(stage) }).click();
> 31 |     await expect(page.getByRole("heading", { level: 1, name: stage })).toBeVisible();
     |                                                                        ^ Error: expect(locator).toBeVisible() failed
  32 |     await expect(page).toHaveURL(new RegExp(`/projects/${projectId}/workspace/`));
  33 |   }
  34 |   await page.getByRole("button", { name: "收起素材栏" }).click();
  35 |   await expect(page.getByRole("complementary", { name: "素材库" })).toHaveCount(0);
  36 |   await page.getByRole("button", { name: "展开素材栏" }).click();
  37 |   await expect(page.getByRole("complementary", { name: "素材库" })).toBeVisible();
  38 | });
  39 | 
  40 | test("a disconnected metadata request produces a visible error and retry recovers", async ({ page }) => {
  41 |   await registerUser(page);
  42 |   const projectId = await createProject(page, "DU01 断连恢复", "assets");
  43 |   await page.route("**/api/meta", (route) => route.abort("failed"));
  44 |   await page.goto(`/projects/${projectId}/workspace/assets`);
  45 |   await expect(page.locator(".connection-error")).toContainText("暂时无法读取服务信息");
  46 |   await expect(page.getByRole("heading", { level: 1, name: "素材准备" })).toBeVisible();
  47 |   await page.unroute("**/api/meta");
  48 |   await page.getByRole("button", { name: "重新连接" }).click();
  49 |   await expect(page.locator(".connection-error")).toHaveCount(0);
  50 |   await expect(page.locator(".service-badge")).toContainText("3.0.0-du06");
  51 | });
  52 | 
  53 | test("1024px layout keeps project navigation and workspace controls in view", async ({ page }) => {
  54 |   await page.setViewportSize({ width: 1024, height: 768 });
  55 |   await registerUser(page);
  56 |   await createProject(page, "DU01 1024 布局", "idea");
  57 |   await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  58 |   await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  59 |   const dimensions = await page.evaluate(() => ({ width: window.innerWidth, scrollWidth: document.documentElement.scrollWidth }));
  60 |   expect(dimensions.scrollWidth).toBeLessThanOrEqual(dimensions.width);
  61 |   await expect(page.getByRole("button", { name: "收起 AI 助手" })).toBeVisible();
  62 |   await expect(page.getByRole("navigation", { name: "创作阶段" })).toBeVisible();
  63 |   await expect(page.getByRole("button", { name: "退出登录" })).toBeVisible();
  64 | });
  65 | 
  66 | test("FastAPI serves the built project SPA deep link without a blank refresh", async ({ page }) => {
  67 |   await registerUser(page);
  68 |   const projectId = await createProject(page, "DU01 静态深链", "idea");
  69 |   const response = await page.goto(`${API_ORIGIN}/projects/${projectId}/workspace/editing`);
  70 |   expect(response?.status()).toBe(200);
  71 |   await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  72 |   await expect(page.locator(".save-state")).toContainText("已保存");
  73 |   await page.reload();
  74 |   await expect(page.getByRole("heading", { level: 1, name: "智能剪辑" })).toBeVisible();
  75 |   await expect(page.locator(".service-badge")).toContainText("3.0.0-du06");
  76 | });
  77 | 
  78 | test("capture authenticated project home and workspace review screenshots", async ({ page }, testInfo) => {
  79 |   await registerUser(page);
  80 |   await expect(page.locator(".service-badge")).toContainText("3.0.0-du06");
  81 |   await expect(page.getByText("还没有项目")).toBeVisible();
  82 |   const home = await page.screenshot({ fullPage: true });
  83 |   await testInfo.attach("home", { body: home, contentType: "image/png" });
  84 |   await createProject(page, "DU01 截图项目", "idea");
  85 |   const workspace = await page.screenshot({ fullPage: true });
  86 |   await testInfo.attach("workspace", { body: workspace, contentType: "image/png" });
  87 | });
  88 | 
```