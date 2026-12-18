# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: review-asset-panel.spec.ts >> review: adopted generated Asset is visible in live library
- Location: ..\docs\evidence\DU-11\main-review-20261218\review-asset-panel.spec.ts:6:1

# Error details

```
Error: expect(received).toEqual(expected) // deep equality

- Expected  - 3
+ Received  + 3

  Object {
    "afterReload": "1",
    "apiAssetCount": 1,
-   "beforeReload": "1",
-   "persistedStatus": "adopted",
-   "uiStatus": "已采用",
+   "beforeReload": "0",
+   "persistedStatus": "adopting",
+   "uiStatus": "正在插入",
  }
```

# Page snapshot

```yaml
- generic [ref=f1e3]:
  - link "跳到工作区" [ref=f1e4] [cursor=pointer]:
    - /url: "#workspace-main"
  - banner [ref=f1e5]:
    - generic [ref=f1e6]:
      - link "返回 AIclip 项目首页" [ref=f1e7] [cursor=pointer]:
        - /url: /
        - generic [ref=f1e14]: AIclip
      - link "返回项目首页" [ref=f1e16] [cursor=pointer]:
        - /url: /
      - generic [ref=f1e19]:
        - strong [ref=f1e20]: DU11 Review 素材库
        - status [ref=f1e21]: 已保存 · revision 5
    - generic [ref=f1e22]:
      - generic [ref=f1e23]: 3.0.0-du11
      - button "退出登录" [ref=f1e27] [cursor=pointer]: 退出
      - button "收起素材栏" [expanded] [ref=f1e31] [cursor=pointer]
      - button "收起 AI 助手" [expanded] [ref=f1e35] [cursor=pointer]
  - navigation "创作阶段" [ref=f1e39]:
    - button "01 拍摄规划" [ref=f1e40] [cursor=pointer]:
      - generic [ref=f1e41]: "01"
      - generic [ref=f1e42]: 拍摄规划
    - button "02 素材准备" [ref=f1e43] [cursor=pointer]:
      - generic [ref=f1e44]: "02"
      - generic [ref=f1e45]: 素材准备
    - button "03 智能剪辑" [ref=f1e46] [cursor=pointer]:
      - generic [ref=f1e47]: "03"
      - generic [ref=f1e48]: 智能剪辑
    - button "04 成片交付" [ref=f1e49] [cursor=pointer]:
      - generic [ref=f1e50]: "04"
      - generic [ref=f1e51]: 成片交付
  - main [ref=f1e52]:
    - complementary "素材库" [ref=f1e53]:
      - generic [ref=f1e54]:
        - heading "素材库" [level=2] [ref=f1e58]
        - generic [ref=f1e59]: "1"
      - generic [ref=f1e60]:
        - generic [ref=f1e61]: 上传真实 MP4
        - button "上传真实 MP4" [ref=f1e62]
        - paragraph [ref=f1e63]: 逐文件校验并保留原始素材；同名文件不会互相覆盖。
        - generic [ref=f1e64]: 上传配乐/音频
        - button "上传配乐/音频" [ref=f1e65]
      - list "项目素材" [ref=f1e66]:
        - listitem [ref=f1e67]:
          - button "AI候选-3117175b.mp4 2.00 秒 · 24 KB AI生成 · 非实拍 · 已采用 SHA-256 8674857fe4c0…" [ref=f1e68] [cursor=pointer]:
            - generic [ref=f1e73]:
              - strong [ref=f1e74]: AI候选-3117175b.mp4
              - generic [ref=f1e75]: 2.00 秒 · 24 KB
              - generic [ref=f1e76]: AI生成 · 非实拍 · 已采用
              - code [ref=f1e77]: SHA-256 8674857fe4c0…
      - generic [ref=f1e78]: 原片只读保存；真实素材始终是作品的主体，AI补充素材会单独标记。
    - region "素材准备" [ref=f1e83]:
      - generic [ref=f1e84]:
        - generic [ref=f1e85]:
          - generic [ref=f1e86]: 当前阶段
          - heading "素材准备" [level=1] [ref=f1e87]
        - generic [ref=f1e88]: 预览区域 · 暂无内容
      - generic [ref=f1e90]:
        - generic [ref=f1e92]:
          - heading "把需要的画面放在一起" [level=2] [ref=f1e96]
          - paragraph [ref=f1e97]: 上传真实 MP4，核对hash、可剪范围和原片预览，再创建持久素材评估任务。
        - generic [ref=f1e98]: 00:00 / 00:00
      - region "分镜素材匹配" [ref=f1e99]:
        - heading "分镜素材匹配" [level=2] [ref=f1e100]
        - paragraph [ref=f1e101]: 先上传素材，再按已保存的分镜查找原片区间。补拍更新会复用未变化的分析；建议供创作参考。
        - generic [ref=f1e102]:
          - text: 匹配场景
          - combobox "匹配场景" [ref=f1e103]:
            - option "校园 Vlog" [selected]
            - option "口播"
            - option "篮球"
        - button "更新素材匹配" [ref=f1e104]
        - button "载入最新匹配" [ref=f1e105]
        - paragraph [ref=f1e106]: 匹配版本 0 · 分镜版本 0 · Skill
        - status [ref=f1e107]: 计划或素材已变化，请更新匹配后再修正或导出。
        - group [ref=f1e108]:
          - generic "质量建议（不代表客观检测）" [ref=f1e109] [cursor=pointer]
        - button "确认匹配并导出" [disabled] [ref=f1e110]
      - region "真实粗剪工作流" [ref=f1e111]:
        - generic [ref=f1e112]:
          - generic [ref=f1e113]:
            - heading "素材评估" [level=2] [ref=f1e118]
            - generic [ref=f1e119]: 1 个真实素材
          - generic [ref=f1e120]: 剪辑目标
          - textbox "剪辑目标" [ref=f1e121]:
            - /placeholder: 例如：38秒交代场地、比赛过程和最终结果
          - generic [ref=f1e122]: 自定义提示词（可选）
          - textbox "自定义提示词（可选）" [ref=f1e123]:
            - /placeholder: 留空使用场景默认规则；自定义内容会进入分析版本与缓存校验
          - generic [ref=f1e124]:
            - generic [ref=f1e125]:
              - text: 目标时长（秒）
              - spinbutton "目标时长（秒）" [ref=f1e126]: "30"
            - generic [ref=f1e127]:
              - text: 协作模式
              - combobox "协作模式" [ref=f1e128]:
                - option "协作：确认计划和开剪" [selected]
                - option "精细：额外确认策略偏差"
                - option "自动：由服务端推进"
          - generic [ref=f1e129]:
            - generic [ref=f1e130]:
              - checkbox "烧录字幕" [ref=f1e131]
              - text: 烧录字幕
            - generic [ref=f1e132]:
              - checkbox "保留原声" [checked] [ref=f1e133]
              - text: 保留原声
            - generic [ref=f1e134]:
              - checkbox "基础淡黑" [ref=f1e135]
              - text: 基础淡黑
          - button "开始素材评估" [disabled] [ref=f1e136]
        - generic "任务状态" [ref=f1e140]:
          - generic [ref=f1e141]:
            - generic [ref=f1e142]:
              - strong [ref=f1e143]: generation
              - generic [ref=f1e144]: 已完成 · attempt 1
            - progressbar "generation进度" [ref=f1e145]
          - generic [ref=f1e146]:
            - generic [ref=f1e147]:
              - strong [ref=f1e148]: generation_suggestion
              - generic [ref=f1e149]: 已完成 · attempt 1
            - progressbar "generation_suggestion进度" [ref=f1e150]
      - region "受控辅助生成" [ref=f1e151]:
        - generic [ref=f1e152]:
          - heading "受控辅助生成" [level=2] [ref=f1e157]
          - generic [ref=f1e158]: 逐次授权
        - generic [ref=f1e159]:
          - generic [ref=f1e160]:
            - checkbox "允许本项目使用AI补充素材" [checked] [ref=f1e161]
            - text: 允许本项目使用AI补充素材
          - group "允许的用途" [ref=f1e162]:
            - generic [ref=f1e164]:
              - generic [ref=f1e165]:
                - checkbox "补充空镜" [checked] [ref=f1e166]
                - text: 补充空镜
              - generic [ref=f1e167]:
                - checkbox "转场素材" [ref=f1e168]
                - text: 转场素材
              - generic [ref=f1e169]:
                - checkbox "片头片尾" [ref=f1e170]
                - text: 片头片尾
              - generic [ref=f1e171]:
                - checkbox "解释性画面" [ref=f1e172]
                - text: 解释性画面
              - generic [ref=f1e173]:
                - checkbox "图转视频" [ref=f1e174]
                - text: 图转视频
          - button "保存生成设置" [ref=f1e175] [cursor=pointer]
          - paragraph [ref=f1e176]: 关闭只阻止新请求，不删除已有素材；auto模式也不会自动批准视频生成。
        - generic [ref=f1e177]:
          - generic [ref=f1e178]: 让AI根据当前项目提出补充建议
          - textbox "让AI根据当前项目提出补充建议" [ref=f1e179]:
            - /placeholder: 例如：为一个缺少场景衔接的分镜建议空镜
          - button "获取AI建议（不生成视频）" [ref=f1e180] [cursor=pointer]
          - article [ref=f1e181]:
            - strong [ref=f1e182]: 补充空镜 · 2秒
            - paragraph [ref=f1e183]: 校园图书馆外的蓝色测试空镜
            - generic [ref=f1e184]: 用明确标记的离线候选补充场景衔接
            - button "采用这条建议，准备确认" [ref=f1e185] [cursor=pointer]
        - group [ref=f1e186]:
          - generic "手动准备补充素材" [ref=f1e187]
          - option "补充空镜" [selected]
          - option "转场素材"
          - option "片头片尾"
          - option "解释性画面"
          - option "图转视频"
          - option "文生视频" [selected]
          - option "图生视频（需受控参考传输）"
          - option "首尾帧（需受控参考传输）"
        - generic [ref=f1e188]:
          - generic [ref=f1e189]:
            - text: 当前模型：
            - code [ref=f1e190]: wan2.6-t2v
            - text: · 已检测配置（未代表真实调用成功）
          - generic [ref=f1e191]: 能力来自模型配置与官方接口契约，当前账号/区域仍需真实验证
          - generic [ref=f1e192]: cancel未验证；本地取消不代表远端停止或费用已确定
        - generic "生成素材用量" [ref=f1e193]: 实拍摄视频 0秒 · AI候选 2秒 · 已采用AI画面 2秒 / Timeline 2秒
        - article [ref=f1e195]:
          - generic [ref=f1e196]:
            - strong [ref=f1e197]: 正在插入
            - generic [ref=f1e198]: 补充空镜 · 2秒
          - paragraph [ref=f1e199]: 校园图书馆外的蓝色测试空镜
          - code [ref=f1e200]: Provider任务 playwright-generation-1
          - button "重试采用（不会重复插入）" [ref=f1e201] [cursor=pointer]
    - complementary "AI 剪辑助手" [ref=f1e202]:
      - generic [ref=f1e203]:
        - generic [ref=f1e204]:
          - heading "AI 剪辑助手" [level=2] [ref=f1e209]
          - generic [ref=f1e210]: 已同步
        - generic "AI 上下文芯片" [ref=f1e211]:
          - generic [ref=f1e212]: 当前上下文
          - generic [ref=f1e213]:
            - generic [ref=f1e214]: 项目 DU11 Review 素材库
            - generic [ref=f1e215]: 阶段 素材准备
            - generic [ref=f1e216]: Timeline revision 2
            - generic [ref=f1e217]:
              - text: 播放位置 00:00.000
              - button "移除上下文：播放位置" [ref=f1e218] [cursor=pointer]
        - generic [ref=f1e222]:
          - generic [ref=f1e223]: 告诉 AI 想怎么改
          - textbox "告诉 AI 想怎么改" [ref=f1e224]:
            - /placeholder: 例如：把选中的片段缩短到 0.5 秒
          - button "发送给 AI" [disabled] [ref=f1e225]
          - paragraph [ref=f1e229]: AI 只能使用与 GUI 相同的受控编辑命令；不直接写文件、数据库或调用 FFmpeg。
    - region "多轨时间轴只读状态" [ref=f1e230]:
      - generic [ref=f1e231]:
        - generic [ref=f1e232]:
          - heading "时间轴" [level=2] [ref=f1e233]
          - generic [ref=f1e234]: Timeline revision 2
        - generic [ref=f1e235]: 总时长 2.000 秒
      - generic [ref=f1e236]: 当前快照已保存；进入智能剪辑可继续手动编辑。
  - contentinfo [ref=f1e239]:
    - generic [ref=f1e240]: 多轨编辑 · 预览与导出
    - generic [ref=f1e241]: 版本 3.0.0-du11 · 构建 du11-e2e
```

# Test source

```ts
  1  | import { expect, test } from "../../../../web/node_modules/@playwright/test/index.mjs";
  2  | import { createProject, registerUser } from "../../../../web/e2e/helpers";
  3  | 
  4  | // Expected AT047 behavior: an adopted generated Asset appears in the live AssetPanel
  5  | // without a reload. This intentionally fails on the fixed target if the panel is stale.
  6  | test("review: adopted generated Asset is visible in live library", async ({ page }, testInfo) => {
  7  |   await registerUser(page);
  8  |   const projectId = await createProject(page, "DU11 Review 素材库", "assets");
  9  |   const panel = page.getByRole("region", { name: "受控辅助生成" });
  10 |   await panel.getByRole("checkbox", { name: "允许本项目使用AI补充素材" }).check();
  11 |   await panel.getByRole("checkbox", { name: "补充空镜" }).check();
  12 |   await panel.getByRole("button", { name: "保存生成设置" }).click();
  13 |   await panel.getByLabel("让AI根据当前项目提出补充建议").fill("建议空镜");
  14 |   await panel.getByRole("button", { name: "获取AI建议（不生成视频）" }).click();
  15 |   await panel.getByRole("button", { name: "采用这条建议，准备确认" }).click();
  16 |   await panel.getByRole("region", { name: "本次生成确认" })
  17 |     .getByRole("button", { name: "确认并生成这一次" }).click();
  18 |   await expect(panel.locator("video[aria-label^='AI生成候选']")).toBeVisible({ timeout: 30_000 });
  19 |   await panel.getByRole("button", { name: "采用并插入当前Timeline" }).click();
  20 |   await expect(panel.getByText(/候选已采用并插入当前Timeline/)).toBeVisible();
  21 |   // The notice is set before follow-up loads. Wait until the whole action, including
  22 |   // its generation/workspace refresh, has left busy state before reading the UI.
  23 |   await expect(panel.getByText("正在处理，请勿重复点击")).toHaveCount(0);
  24 |   const assetPanel = page.getByRole("complementary", { name: "素材库" });
  25 |   const badge = assetPanel.locator(".count-badge");
  26 |   const beforeReload = await badge.textContent();
  27 |   const uiStatus = await panel.locator(".generation-request strong").first().textContent();
  28 |   const generation = await (await page.request.get(`/api/projects/${projectId}/generation`)).json();
  29 |   const persistedStatus = generation.requests[0].status;
  30 |   const apiAssets = await (await page.request.get(`/api/projects/${projectId}/assets`)).json();
  31 |   await page.screenshot({ path: testInfo.outputPath("asset-panel-before-reload.png"), fullPage: true });
  32 |   await page.reload();
  33 |   await expect(page.getByRole("region", { name: "受控辅助生成" })).toBeVisible();
  34 |   await expect(assetPanel).toHaveAttribute("aria-busy", "false");
  35 |   const afterReload = await assetPanel.locator(".count-badge").textContent();
  36 |   await page.screenshot({ path: testInfo.outputPath("asset-panel-after-reload.png"), fullPage: true });
  37 |   console.log("ASSET_PANEL_REPRO", JSON.stringify({
  38 |     beforeReload, uiStatus, persistedStatus, apiAssetCount: apiAssets.assets.length, afterReload,
  39 |     origins: apiAssets.assets.map((asset: { origin: string }) => asset.origin),
  40 |   }));
> 41 |   expect({ beforeReload, uiStatus, persistedStatus, apiAssetCount: apiAssets.assets.length, afterReload }).toEqual({
     |                                                                                                            ^ Error: expect(received).toEqual(expected) // deep equality
  42 |     beforeReload: "1", uiStatus: "已采用", persistedStatus: "adopted", apiAssetCount: 1, afterReload: "1",
  43 |   });
  44 | });
  45 | 
```