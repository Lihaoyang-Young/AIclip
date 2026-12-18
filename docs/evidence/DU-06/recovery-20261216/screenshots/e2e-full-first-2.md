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

Expected: 9
Received: 8

Call Log:
- Timeout 5000ms exceeded while waiting on the predicate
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
        - status [ref=e21]: 已保存 · revision 14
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
        - generic [ref=e116]: 渲染预览 · Timeline revision 8
      - generic "Timeline即时预览区域" [ref=e119]:
        - generic "低清渲染预览" [ref=e120]:
          - button "渲染低清预览（640×360）" [ref=e121] [cursor=pointer]
          - status [ref=e122]: 复杂转场待低清渲染；下方即时画面不代表转场
        - generic [ref=e123]: 近似预览（关键帧） · Timeline revision 8 · 复杂转场需上方渲染预览
      - region "真实粗剪工作流" [ref=e124]:
        - paragraph [ref=e133]: 已准备好手动剪辑。可在下方时间轴修改片段、字幕和配乐，完成后导出当前版本。
        - generic "任务状态" [ref=e134]:
          - generic [ref=e135]:
            - generic [ref=e136]:
              - strong [ref=e137]: agent_edit
              - generic [ref=e138]: 已完成 · attempt 1
            - progressbar "agent_edit进度" [ref=e139]
          - generic [ref=e140]:
            - generic [ref=e141]:
              - strong [ref=e142]: Timeline 手动编辑导出
              - generic [ref=e143]: 已完成 · attempt 1
            - progressbar "Timeline 手动编辑导出进度" [ref=e144]
          - generic [ref=e145]:
            - generic [ref=e146]:
              - strong [ref=e147]: timeline_preview
              - generic [ref=e148]: 已完成 · attempt 1
            - progressbar "timeline_preview进度" [ref=e149]
          - generic [ref=e150]:
            - generic [ref=e151]:
              - strong [ref=e152]: agent_edit
              - generic [ref=e153]: 已完成 · attempt 1
            - progressbar "agent_edit进度" [ref=e154]
    - complementary "AI 剪辑助手" [ref=e155]:
      - generic [ref=e156]:
        - generic [ref=e157]:
          - heading "AI 剪辑助手" [level=2] [ref=e162]
          - generic [ref=e163]: DU-06
        - generic "AI 上下文芯片" [ref=e164]:
          - generic [ref=e165]: 当前上下文
          - generic [ref=e166]:
            - generic [ref=e167]: 项目 DU06 交叉溶解与推近
            - generic [ref=e168]: 阶段 智能剪辑
            - generic [ref=e169]: Timeline revision 8
            - generic [ref=e170]:
              - text: 片段 red.mp4
              - button "移除上下文：片段 red.mp4" [ref=e171] [cursor=pointer]
            - generic [ref=e175]:
              - text: 下一镜 blue.mp4
              - button "移除上下文：下一镜" [ref=e176] [cursor=pointer]
            - generic [ref=e180]:
              - text: 轨道 视频 V1
              - button "移除上下文：轨道 视频 V1" [ref=e181] [cursor=pointer]
            - generic [ref=e185]:
              - text: 播放位置 00:00.000
              - button "移除上下文：播放位置" [ref=e186] [cursor=pointer]
        - status [ref=e190]:
          - generic [ref=e194]: 已提交给 AI。规划期间仍可手动编辑时间轴；若时间轴变化，旧结果会冲突而不会覆盖。
        - region "AI 任务状态" [ref=e195]:
          - status [ref=e196]: AI 已整批应用：cross_dissolve；下游位移 -1.000s；独立音频/字幕保持原位；已更新 transform；关键帧使用片段局部播放时间；已更新 transform；关键帧使用片段局部播放时间（revision 8，可一次撤销）。
        - generic [ref=e200]:
          - generic [ref=e201]: 告诉 AI 想怎么改
          - textbox "告诉 AI 想怎么改" [ref=e202]:
            - /placeholder: 例如：把选中的片段缩短到 0.5 秒
          - button "发送给 AI" [disabled] [ref=e203]
          - paragraph [ref=e207]: AI 只能使用与 GUI 相同的受控编辑命令；不直接写文件、数据库或调用 FFmpeg。
    - region "多轨时间轴" [ref=e208]:
      - generic [ref=e209]:
        - generic [ref=e210]:
          - heading "多轨时间轴" [level=2] [ref=e211]
          - generic [ref=e212]: 4 个片段 · Timeline revision 8 · 保存失败，草稿保留
        - generic [ref=e213]:
          - button "撤销" [ref=e214] [cursor=pointer]
          - button "重做" [disabled] [ref=e218]
          - button "载入最新" [ref=e222] [cursor=pointer]
          - button "导出当前 Timeline" [ref=e228] [cursor=pointer]
          - generic [ref=e232]: 总时长 00:10.000
      - alert [ref=e233]: Timeline已在其他请求中更新，草稿未覆盖服务器版本 草稿仍保留；请载入最新版本后重新提交。
      - generic [ref=e236]:
        - generic [ref=e237]:
          - text: 选择素材
          - combobox "选择素材" [ref=e238]:
            - option "请选择视频或音频"
            - option "red.mp4（视频）"
            - option "blue.mp4（视频）" [selected]
        - button "加入时间轴" [ref=e239] [cursor=pointer]
        - generic [ref=e241]:
          - text: 联动规则
          - combobox "联动规则" [ref=e242]:
            - option "保持音画/源字幕联动" [selected]
            - option "仅编辑当前轨"
        - generic [ref=e243]: 删除保留空隙；排序紧密重排；独立音乐和改时字幕不被暗中推动。
      - generic [ref=e244]:
        - generic [ref=e245]:
          - generic [ref=e246]: 轨 / Clip
          - generic [ref=e247]: 视频 V1
          - generic [ref=e252]: 原声 A1
          - generic [ref=e257]: 音乐 M1
          - generic [ref=e262]: 字幕 S1
        - generic [ref=e267]:
          - generic [ref=e268]:
            - generic [ref=e269]: 00:00.000
            - generic [ref=e270]: 00:02.500
            - generic [ref=e271]: 00:05.000
            - generic [ref=e272]: 00:07.500
            - generic [ref=e273]: 00:10.000
          - generic [ref=e274]:
            - button "视频 V1 red.mp4 0.000秒" [pressed] [ref=e275]:
              - generic [ref=e276]: red.mp4
              - generic [ref=e277]: 00:00.000 · 5.000s
            - button "视频 V1 blue.mp4 4.000秒" [ref=e278]:
              - generic [ref=e279]: blue.mp4
              - generic [ref=e280]: 00:04.000 · 6.000s
          - generic [ref=e281]:
            - button "原声 A1 red.mp4 0.000秒" [ref=e282]:
              - generic [ref=e283]: red.mp4
              - generic [ref=e284]: 00:00.000 · 5.000s
            - button "原声 A1 blue.mp4 4.000秒" [ref=e285]:
              - generic [ref=e286]: blue.mp4
              - generic [ref=e287]: 00:04.000 · 6.000s
      - generic [ref=e290]:
        - generic [ref=e291]:
          - strong [ref=e298]: 视频 V1 · red.mp4
          - code [ref=e299]: clip-e8d5c6d227fa40689f4fb8f9
        - group [ref=e300]:
          - generic "画面效果与关键帧" [ref=e301] [cursor=pointer]
          - paragraph [ref=e302]: Registry du06.1 · 关键帧为片段局部微秒；预览近似，FFmpeg 为准。
          - generic [ref=e303]:
            - generic [ref=e304]:
              - text: 缩放
              - spinbutton "效果缩放" [ref=e305]: "1"
            - generic [ref=e306]:
              - text: 水平位置
              - spinbutton "效果水平位置" [ref=e307]: "0"
            - generic [ref=e308]:
              - text: 垂直位置
              - spinbutton "效果垂直位置" [ref=e309]: "0"
            - generic [ref=e310]:
              - text: 透明度
              - spinbutton "效果透明度" [ref=e311]: "1"
            - generic [ref=e312]:
              - text: 左裁切
              - spinbutton "效果左裁切" [ref=e313]: "0"
            - generic [ref=e314]:
              - text: 右裁切
              - spinbutton "效果右裁切" [ref=e315]: "0"
            - generic [ref=e316]:
              - text: 上裁切
              - spinbutton "效果上裁切" [ref=e317]: "0"
            - generic [ref=e318]:
              - text: 下裁切
              - spinbutton "效果下裁切" [ref=e319]: "0"
            - button "预检静态效果" [ref=e320]
            - button "移除效果" [ref=e321]
            - generic [ref=e322]:
              - text: 动态属性
              - combobox "动态属性" [ref=e323]:
                - option "缩放" [selected]
                - option "水平位置"
                - option "垂直位置"
                - option "透明度"
                - option "左裁切"
                - option "右裁切"
                - option "上裁切"
                - option "下裁切"
            - generic [ref=e324]:
              - text: 关键帧 JSON
              - textbox "关键帧 JSON" [ref=e325]:
                - /placeholder: "[{\"time_us\":0,\"value\":1,\"interpolation\":\"linear\"}]"
            - button "预检关键帧" [ref=e326]
            - button "三点缓慢推近" [ref=e327]
            - button "透明度淡入预设" [ref=e328]
          - generic [ref=e329]:
            - generic [ref=e330]:
              - text: 转场
              - combobox "转场" [ref=e331]:
                - option "硬切"
                - option "渐明"
                - option "渐暗"
                - option "淡黑"
                - option "交叉溶解" [selected]
            - generic [ref=e332]:
              - text: 转场时长秒
              - spinbutton "转场时长秒" [ref=e333]: "1"
            - generic [ref=e334]:
              - text: 转场局部位置秒（空为接缝）
              - spinbutton "转场局部位置秒" [ref=e335]
            - generic [ref=e336]:
              - text: 下游移动规则
              - combobox "下游移动规则" [ref=e337]:
                - option "视频及联动原声/源字幕；独立轨不动" [selected]
                - option "包括下游独立音频/字幕"
            - button "预检转场与时间变化" [ref=e338]
            - button "移除渐明" [ref=e339]
            - button "移除渐暗" [ref=e340]
        - generic [ref=e341]:
          - generic [ref=e342]:
            - text: 保留原片从（秒）
            - spinbutton "保留原片从（秒）" [ref=e343]: "0.000"
          - generic [ref=e344]:
            - text: 到（秒）
            - spinbutton "到（秒）" [ref=e345]: "5.000"
          - button "保存裁切" [ref=e346] [cursor=pointer]
          - generic [ref=e347]:
            - text: 成片位置（秒）
            - spinbutton "成片位置（秒）" [ref=e348]: "0.000"
          - button "保存位置" [ref=e349] [cursor=pointer]
        - generic [ref=e350]:
          - button "前移片段" [disabled] [ref=e351]: 前移
          - button "后移片段" [ref=e354] [cursor=pointer]: 后移
          - generic [ref=e357]:
            - text: 替换为
            - combobox "替换为" [ref=e358]:
              - option "选择同类素材" [selected]
              - option "red.mp4"
              - option "blue.mp4"
          - button "替换片段" [disabled] [ref=e359]
          - button "删除片段" [ref=e360] [cursor=pointer]
      - generic [ref=e364]:
        - generic [ref=e368]:
          - text: 新字幕
          - textbox "新字幕" [ref=e369]:
            - /placeholder: 输入一句要显示的文字
        - generic [ref=e370]:
          - text: 开始秒
          - spinbutton "新字幕开始秒" [ref=e371]: "0.000"
        - generic [ref=e372]:
          - text: 结束秒
          - spinbutton "新字幕结束秒" [ref=e373]: "1.000"
        - button "添加字幕" [disabled] [ref=e374]
  - contentinfo [ref=e375]:
    - generic [ref=e376]: 多轨编辑 · 预览与导出
    - generic [ref=e377]: 版本 3.0.0-du06 · 构建 du06-e2e
```

# Test source

```ts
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
  96  |   await expect(page.locator(".preview-revision")).toContainText("近似预览（关键帧）");
  97  |   const provider = await (await page.request.get(`${PROVIDER_ORIGIN}/requests`)).json();
  98  |   expect(provider.requests.at(-1).messages[1].content).toContain('"version":"du06.1"');
  99  |   await page.getByRole("button", { name: "渲染低清预览（640×360）" }).click();
  100 |   await expect(page.getByLabel("FFmpeg低清渲染预览")).toBeVisible({ timeout: 60_000 });
  101 |   state = await workspace(page, pid);
  102 |   const preview = state.jobs.find((j: any) => j.type === "timeline_preview");
  103 |   expect(preview.status).toBe("succeeded");
  104 |   expect(state.effect_registry.version).toBe("du06.1");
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
  151 |   await page.getByRole("button", { name: "撤销", exact: true }).click();
> 152 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(9);
      |                                                                                 ^ Error: expect(received).toBe(expected) // Object.is equality
  153 |   state = await workspace(page, pid);
  154 |   expect(state.timeline.duration_us).toBe(11_000_000);
  155 |   expect(state.timeline.transitions).toEqual([]);
  156 |   expect(state.timeline.tracks.find((t: any) => t.kind === "video").clips.every((c: any) => c.effects.length === 0)).toBe(true);
  157 | });
  158 | 
  159 | test("DU06 fixed browser/FFmpeg opacity vectors and Chinese subtitle timing", async ({ page }, testInfo) => {
  160 |   test.setTimeout(180_000);
  161 |   const directory = mkdtempSync(join(tmpdir(), "aiclip-du06-samples-"));
  162 |   const media = mediaFixture("red", 5, directory);
  163 |   await registerUser(page, `du06rgb-${crypto.randomUUID().slice(0, 8)}`);
  164 |   await createProject(page, "DU06 预览一致性", "assets");
  165 |   const pid = /\/projects\/([^/]+)\//.exec(page.url())![1];
  166 |   await page.getByLabel("上传真实 MP4", { exact: true }).setInputFiles(media);
  167 |   await expect(page.getByRole("button", { name: /red\.mp4/ })).toBeVisible({ timeout: 30_000 });
  168 |   await page.getByRole("navigation", { name: "创作阶段" }).getByRole("button", { name: /智能剪辑/ }).click();
  169 |   await page.getByLabel("选择素材").selectOption({ label: "red.mp4（视频）" });
  170 |   await page.getByRole("button", { name: "加入时间轴" }).click();
  171 |   await page.getByRole("button", { name: /视频 V1 red\.mp4 0\.000秒/ }).click();
  172 |   await page.getByText("画面效果与关键帧", { exact: true }).click();
  173 |   await page.getByRole("button", { name: "透明度淡入预设" }).click();
  174 |   await expect(page.getByRole("region", { name: "提交前效果变化" })).toBeVisible();
  175 |   await page.getByRole("button", { name: "应用已预检效果" }).click();
  176 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(3);
  177 |   await page.getByLabel("新字幕", { exact: true }).fill("中文字幕固定采样");
  178 |   await page.getByLabel("新字幕开始秒").fill("1");
  179 |   await page.getByLabel("新字幕结束秒").fill("3");
  180 |   await page.getByRole("button", { name: "添加字幕", exact: true }).click();
  181 |   await expect.poll(async () => (await workspace(page, pid)).timeline.revision).toBe(4);
  182 |   await page.getByRole("button", { name: "导出当前 Timeline" }).click();
  183 |   await expect.poll(async () => (await workspace(page, pid)).jobs.find((j: any) => j.type === "timeline_export")?.status,
  184 |     { timeout: 60_000 }).toBe("succeeded");
  185 |   const state = await workspace(page, pid), artifact = state.artifacts[0];
  186 |   const output = join(directory, "opacity-subtitle.mp4");
  187 |   writeFileSync(output, await (await page.request.get(artifact.download_url)).body());
  188 |   const vector = [];
  189 |   for (const time of [0, 1.25, 2.5, 3.75, 4.9]) {
  190 |     await seek(page, Math.round(time * 1e6));
  191 |     const video = page.getByLabel("Timeline即时预览", { exact: true });
  192 |     await expect.poll(() => video.evaluate((el) => (el as HTMLVideoElement).readyState)).toBeGreaterThanOrEqual(2);
  193 |     const u = time <= 2.5 ? time / 2.5 : (time - 2.5) / 2.5;
  194 |     const smooth = u * u * (3 - 2 * u);
  195 |     const opacity = time <= 2.5 ? 0.5 * smooth : 0.5 + 0.5 * smooth;
  196 |     await expect(video).toHaveCSS("opacity", String(opacity));
  197 |     const box = await video.boundingBox();
  198 |     expect(box).not.toBeNull();
  199 |     // Sample a color region away from subtitle and transport. Decode the
  200 |     // browser's composited screenshot, not the unstyled <video> pixels.
  201 |     const screenshot = await page.screenshot({ clip: {
  202 |       x: Math.floor(box!.x + box!.width * 0.3), y: Math.floor(box!.y + box!.height * 0.3),
  203 |       width: 2, height: 2,
  204 |     } });
  205 |     const png = join(directory, `browser-${time}.png`); writeFileSync(png, screenshot);
  206 |     const rgb = [...execFileSync("ffmpeg", ["-v", "error", "-i", png, "-vf", "scale=1:1",
  207 |       "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])];
  208 |     const authoritative = pixel(output, time);
  209 |     for (let channel = 0; channel < 3; channel++) expect(Math.abs(rgb[channel] - authoritative[channel])).toBeLessThanOrEqual(12);
  210 |     const cue = page.locator(".subtitle-overlay").getByText("中文字幕固定采样");
  211 |     if (time >= 1 && time < 3) await expect(cue).toBeVisible(); else await expect(cue).toHaveCount(0);
  212 |     // Rendered subtitle is white in the bottom 120px, red-only source cannot
  213 |     // produce green/blue white pixels. Keep the same active interval assertion.
  214 |     const region = execFileSync("ffmpeg", ["-v", "error", "-ss", String(time), "-i", output, "-frames:v", "1",
  215 |       "-vf", "crop=1280:120:0:600", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], { maxBuffer: 2 * 1024 * 1024 });
  216 |     let white = 0;
  217 |     for (let i = 0; i < region.length; i += 3) if (region[i] > 180 && region[i + 1] > 180 && region[i + 2] > 180) white++;
  218 |     if (time >= 1 && time < 3) expect(white).toBeGreaterThan(20); else expect(white).toBe(0);
  219 |     vector.push({ time, opacity, browser_rgb: rgb, ffmpeg_rgb: authoritative, subtitle_white_pixels: white });
  220 |   }
  221 |   await testInfo.attach("du06-browser-ffmpeg-vectors", { body: JSON.stringify(vector, null, 2), contentType: "application/json" });
  222 | });
  223 | 
```