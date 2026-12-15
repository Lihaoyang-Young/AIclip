# DU-04 Developer 子任务 B2：WebAudio 生命周期、真实播放/409/增益 E2E 与回退提示

角色：Developer 协作者（非独立 Reviewer；未声称 R-04 或 HC-04 通过）。本文件为 B2 独立报告，B1 报告见同目录 `frontend.md`。

- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du04`
- 共享 HEAD：`44cdbbb7f37b6986851651b91fa081d00fb9bfa6`
- 开始时间：`2026-12-15T21:10:31+08:00`（首次 B2 工具检查 21:10:30）
- 结束时间：`2026-12-15T21:33:00+08:00`
- 本子任务负责/修改文件：
  - `web/src/components/TimelinePreview.tsx`
  - `web/src/components/TimelinePreview.test.tsx`
  - `web/src/components/TimelineEditor.tsx`（音量 label/max 0–4）
  - `web/src/components/TimelineEditor.test.tsx`（同步音量选择器）
  - 新增 `web/e2e/du04-playback.spec.ts`
  - 本目录 `docs/evidence/DU-04/flash-experiment/frontend-playback.md` 与 `raw/` 日志
- 未修改：server、`web/e2e/du04.spec.ts`、其他任务/其他 UI、OpenAPI/契约、DU-09；未调用产品 Provider；未 commit/push。工作区其他改动（server/*、WorkspacePage/WorkflowPanel/styles、docs 等）由主代理/其他协作者并行产生。

## B2 实现与回归

### 1. WebAudio 图清理、AudioContext 释放与 StrictMode 安全

位置：`TimelinePreview.tsx`。

- 新增 `routedAudio`（clipId → 当前已连接 WebAudio 图的 `HTMLAudioElement`）追踪；音频 effect 在以下情况调用 `disconnect()` 释放 `source`/`gain` 并移出追踪：Clip 不再活跃/播放头离开其区间、同一 Clip 的元素替换（代理切换等）、图创建/连接失败回退。
- 新增按 `audioKey`（`clip.id + proxy/original`）缓存的稳定 callback ref；普通渲染不再反复 detach/attach；ref null 只清理映射，不在 ref 回调里直接 disconnect，避免 React 19 StrictMode 对 ref 的 setup-cleanup 重放导致已连接图被断开。
- 新增生命周期 effect：cleanup 中用 `setTimeout(0)` 延迟关闭 `AudioContext` 并断开路由音频；下一次 setup（StrictMode 的 setup→cleanup→setup 重放或复用）会 `clearTimeout` 取消；真正组件卸载时定时器执行：断开 `routedAudio`、清空 refs、`context.close()`。`ensureAudioContext()` 也会取消待关闭定时器；WeakMap 缓存的“一元素一个 MediaElementSource”在 StrictMode 重放中复用，不会对同一元素二次 `createMediaElementSource`。
- 新增单测 `keeps the real WebAudio graph across StrictMode replay and cleans up on unmount`：FakeAudioContext 对同一 media 二次 `createMediaElementSource` 直接抛错；在 `<StrictMode>` 下断言重放后最终图仍连接、context 未关闭；播放头移出 Clip 时旧图断开但 context 保持；移回时同 context 新元素建立新图；卸载后 `disconnect` 次数 ≥2 且 `close` 恰好 1 次、最后事件为 `context-close`。
- 真实 Chromium 清理验证（E2E 3）：导航回项目首页后探针读数 `closes=1, disconnects=2, contextStates=["closed"]`。

### 2. 无 WebAudio 时 >1 音量的明确近似预览提示；UI 音量范围与服务端对齐

- `audioContextAvailable()` 在渲染初始判断真实 `AudioContext`/`webkitAudioContext` 可用性；图创建/连接失败时置 `gainFallback`。当 `gainFallback` 且 Timeline 中存在未静音且 `volume > 1` 的音频 Clip 时：
  - 预览版本标签显示 `近似预览（音量受限） · Timeline revision N · 不触发全片渲染`（不再显示普通“即时预览”）；
  - 出现 `role="status"` 提示：`近似预览：当前浏览器无 WebAudio 增益，超过 1 的音量按 1 近似预览`。
  - 回退路径数值仍为 `media.volume = min(1, max(0, volume))`，不声称与导出等效。
- `TimelineEditor.tsx` 音量输入改为 `音量（0–4）`、`min=0 max=4`，与服务端 IR 0..4 对齐；对应单测选择器更新。主代理已说明会统一修改旧 `web/e2e/du04.spec.ts` 的 `音量（0–2）` 选择器，本子任务未改旧 E2E。
- 单测：`shows an explicit approximate-preview notice when WebAudio gain is unavailable`（1.5 → 提示存在、`audio.volume=1`、标签含“近似预览（音量受限）”；降到 0.5 后提示消失、回退音量 0.5）。
- 真实 Chromium E2E 4：initScript 将 `AudioContext`/`webkitAudioContext` 置 undefined，保存音量 1.5 后断言标签 `近似预览（音量受限）`、`role=status` 文本含“超过 1 的音量按 1 近似预览”、实测 `audio.volume === 1`、服务端 revision 3。

### 3. 真实 Chromium 播放/409/WebAudio 增益 E2E（新增 `web/e2e/du04-playback.spec.ts`）

1. **真实播放：裁切片段 → 空隙 → 下一片 → 循环选源尾部**
   - 通过真实 API 命令构造：红色无声视频 2s 裁到 0.8s @0；蓝色无声视频 1.5s 裁到 1s @2s（0.8–2.0 空隙）；音乐取源区间 `[0.2s,0.7s)`、`loop=true`、延长到 4.5s（3.0–4.5 为无视频循环尾部）。
   - Chromium 点击播放，25ms 采样 slider/视频 src/currentTime/audio currentTime/paused；断言 4.5s 走完、所有样本播放头**单调不倒退**、红片真实播放、空隙无视频、蓝片真实播放、尾部无视频且音乐未暂停；循环音乐源时间保持在 `[0.18s, 0.79s]`（选源区间 0.2–0.7 + 预览 80ms 同步容差），发生 ≥5 次回绕且尾部 ≥2 次回绕。
   - 最终运行读数：`finalPlayhead=4500000, sampleCount=201, playingSamples=183, redSamples=20, gapSamples=40, blueSamples=30, tailSamples=52, musicTimeMin=0.2, musicTimeMax=0.7197, wraps=8, tailWraps=2`。另连续重复 3 次通过：max 分别为 0.719433/0.72/0.72（`raw/frontend-b2-e2e-playback-repeat2.txt`）。选源循环在真实 Chromium 中可稳定验证；预览非采样级精确，存在 ≤80ms 同步容差（导出以 FFmpeg 为准）。
2. **真实 409 草稿重载与重提**
   - 同浏览器上下文两页共享同一账号：A 页将片段 `source_out` 裁到 1.5s（rev2→3）；B 页仍为 rev2，裁到 0.5s 触发真实 POST `/commands` 返回 409。
   - 断言 B 命令请求体 `expected_revision=2, source_out=500000`、响应 `[409]`、错误区含“草稿仍保留”、输入仍为 0.5；服务端仍 rev3 且 `source_out=1500000`（A 修改未被覆盖）。
   - B 点击“载入最新” → 真实 GET，工具栏 rev3，旧错误消失，状态提示含“草稿”；重新选择片段后输入仍为 0.5；再次保存发出 `expected_revision=3, source_out=500000`，返回 200；工具栏/服务端 rev4、片段 `source_out=500000`；响应序列 `[409, 200]`。
3. **真实 WebAudio 增益（实际 PCM RMS，不替换 AudioContext）**
   - initScript 仅包装原生原型观测/挂接：记录真实 context 的 `createGain`/`createMediaElementSource`、`connect`/`disconnect`、`close`/`resume`；当 GainNode 连接到真实 `context.destination` 时，用真实 `context.createAnalyser()` 连接 GainNode 输出并从 `getFloatTimeDomainData` 计算 PCM RMS。未替换 `window.AudioContext`。
   - 纯音频 Timeline（3s 440Hz WAV）：UI 保存音量 0.1，播放并 50ms×24 采样，中位真实 RMS `0.008841`（`media.volume` 保持 1，gain=0.1，context running）；暂停后保存音量 1.5，再播，中位真实 RMS `0.132713`；比值 `15.010`（期望 0.1→1.5 线性 15x；若仍被浏览器上限钳制为 1 只会 ~10x；断言 >12），声学证明真实增益 >1 生效；非近似标签；导航卸载后 `closes=1, disconnects=2, contextStates=["closed"]`。
   - 连续重复 5 次通过（`raw/frontend-b2-e2e-gain-diag5.txt`）：low ≈0.00881–0.00887，high ≈0.13258–0.13271，ratio ≈14.94–15.05。

## 真实缺陷、首次失败与修复（保留失败日志）

### A. 播放启动 rAF 时间戳早于 `performance.now()` 导致负播放头 → 音频元素销毁重建/旧 WebAudio 图断开

- 首次严重失败：`raw/frontend-b2-e2e-third.txt`（4 tests 中 WebAudio 失败，PCM RMS 全为 0）。后续诊断 `raw/frontend-b2-e2e-gain-diag.txt`、`gain-diag2.txt`、`gain-diag3.txt`、`gain-diag4.txt` 反复复现（约 1/3–2/5，失败时 `taps=2, gainValues=[0.1,0.1], disconnects=2`，旧 tap 读到 0；事件日志显示点击播放后旧图 disconnect 且同一 clipId 的 audio DOM 被重建）。
- 根因：空隙/无视频播放时钟 `const next = origin + Math.round((now - started)*1000)` 中 rAF 回调时间戳可能略早于 effect 中读取的 `performance.now()`；当 origin=0 时首帧得到负播放头，`currentAudio` 条件 `0 <= playhead` 瞬间为空，React 卸载再挂载 `<audio>`，旧 WebAudio 图（含探针 analyser）被断开，新元素建立第二套图。
- 修复：`const elapsed = Math.max(0, now - started)`；播放头不再为负。新增单测 `never turns an early requestAnimationFrame timestamp into a negative playhead during gap playback`（传入早于 started 的 rAF 时间戳，断言 audio 元素未重建、slider 保持 0）。
- 修复后验证：`raw/frontend-b2-e2e-gain-diag5.txt` 连续 5/5 通过；后续完整 E2E 均通过。

### B. 空隙墙钟越过下一视频起点 → 切到视频时播放头倒退约 7–10ms

- 首次失败：`raw/frontend-b2-e2e-playback-repeat.txt`（repeat 2 全部失败）：在 2.0s 空隙→蓝片切换处，样本播放头 `1997000 → 2014000 → 2004000`，断言严格单调失败（倒退约 10ms）。原因是空隙时钟越过片段起点后 React 才切入新视频，新视频时钟从 0 附近启动，播放头被拉回。
- 修复：空隙时钟 tick 查找 `videoClips.find(clip => clip.timeline_start > origin && clip.timeline_start <= next)`，命中则将播放头精确落到该视频 `timeline_start` 并不在该 tick 停止；由视频时钟从 `source_in` 无缝接管。新增单测 `snaps a gap playback tick to an upcoming video start instead of overshooting and rewinding`。
- 修复后验证：`raw/frontend-b2-e2e-playback-repeat2.txt` 连续 3/3 通过；`raw/frontend-b2-e2e-final2.txt` 4/4 通过。

### C. StrictMode 下 ref 重放导致图断开的首次单测失败

- 首次失败：`raw/frontend-b2-first-targeted.txt`、`raw/frontend-b2-second-targeted.txt`（`StrictMode` 清理单测失败：最终事件为 `gain-disconnect` 而非 `gain-connect`）。根因是早期在返回 cleanup 的 inline callback ref 中直接断图，React 19 StrictMode 的 layout/ref 重放及每次渲染 callback identity 变化使其断开后未重连。改为按 audioKey 缓存的稳定 ref（ref null 只清映射）+ audio effect 中按 `routedAudio` 连接/释放 + 延迟 close 定时器取消机制；`raw/frontend-b2-third-targeted.txt` 20/20 通过，最终单测 22/22（`raw/frontend-b2-fifth-targeted.txt`）。

## 命令与日志（`raw/`）

| 时间（+08:00） | 命令/说明 | 结果 | 日志 |
| --- | --- | --- | --- |
| 21:12:52 左右 | `npx vitest run src/components/TimelineEditor.test.tsx src/components/TimelinePreview.test.tsx`（B2 首跑） | 20 tests：1 failed / 19 passed（StrictMode cleanup 首次失败） | `frontend-b2-first-targeted.txt` |
| 21:14:21 左右 | 同上（调整前复测） | 20 tests：1 failed / 19 passed（保留） | `frontend-b2-second-targeted.txt` |
| 21:15:21–30 | 同上（routedAudio + 延迟 close 修复后） | 20 passed | `frontend-b2-third-targeted.txt` |
| 21:17:08–26 | `npx playwright test e2e/du04-playback.spec.ts --reporter=list`（官方配置首次尝试） | 启动失败：Vite 8 `command-lock` 检测到主代理 15174 dev server（PID 22908），exit=1 | `frontend-b2-e2e-first.txt` |
| 21:17:47–21:18:29 | 临时本地配置副本（仅加 `--bypass-lock`，用完删除）运行新 spec（当时 3 tests） | 3 passed | `frontend-b2-e2e-second.txt` |
| 21:19:05–51 | 增加第 4 条回退测试后运行 | 3 passed / 1 failed（负 rAF 播放头导致 WebAudio 失败） | `frontend-b2-e2e-third.txt` |
| 21:20:16–21:25:48 | 诊断运行（gain repeat 3/4，含 marks/事件探针；其中一次因 WorkspacePage 类型错误阻断 `npm run build`） | 多次复现并定位音频 DOM 重建/二次图；失败保留 | `frontend-b2-e2e-gain-diag.txt`、`-diag2.txt`、`-diag3.txt`、`-diag4.txt` |
| 21:26:21 左右 | 负播放头修复后定向单测（新增 rAF 回归） | 21 passed | `frontend-b2-fourth-targeted.txt` |
| 21:26:30–21:27:19 | gain E2E `--repeat-each=5`（跳过 npm build 的临时配置，Vite dev 提供当前源码） | 5 passed | `frontend-b2-e2e-gain-diag5.txt` |
| 21:27:46–21:28:20 | 新 spec 全 4 tests（负播放头修复后、切点 snap 前） | 4 passed | `frontend-b2-e2e-final.txt` |
| 21:29:13–46 | 播放 E2E `--repeat-each=2`（切点 snap 前） | 2 failed（空隙→视频倒退）；保留 | `frontend-b2-e2e-playback-repeat.txt` |
| 21:30:07 左右 | 切点 snap 修复后定向单测（新增切点 snap 回归） | 22 passed | `frontend-b2-fifth-targeted.txt` |
| 21:30:17–57 | 播放 E2E `--repeat-each=3`（切点 snap 修复后） | 3 passed | `frontend-b2-e2e-playback-repeat2.txt` |
| 21:31:17–51 | 新 spec 全 4 tests 最终运行 | 4 passed（30.9s） | `frontend-b2-e2e-final2.txt` |
| 21:31:56–21:32:08 | `npx vitest run`（web 全部单测） | 5 文件 50 passed | `frontend-b2-unit-all-final.txt` |
| 21:31:56–21:32:02 | 仅本子任务修改文件 + 新 spec 的 scoped `npx tsc --noEmit ...` | exit=0 | `frontend-b2-own-typecheck-final.txt` |
| 21:32:12 左右 | `npm --prefix web run typecheck`（全项目） | exit=2，仅主代理并行修改的 `src/pages/WorkspacePage.tsx(374,12): error TS18048: 'workflow.timeline.metadata' is possibly 'undefined'` | `frontend-b2-typecheck.txt` |

E2E 运行说明：运行前检查 18002/15173/19091 端口空闲；将仓库 `.venv\Scripts` 放到 `PATH` 最前以保证 `python`/uvicorn/worker 使用 `.venv`。因主代理的 Vite dev server 占用 15174 触发 Vite 8 项目级 command lock，且主代理并行修改的 `WorkspacePage.tsx` 存在 TS 错误阻断 `npm run build --prefix web`，本子任务使用临时配置副本（仅加 `--bypass-lock`，平台为真时跳过 `npm run build` 步骤由 Vite dev 直接服务当前源码）运行；临时配置已删除，未改共享 `playwright.config.ts`。主代理的 15174/18004 服务未触碰。

## 未测边界与交接事项

- **全项目 `npm run typecheck`/`npm run check` 当前被主代理并行修改的 `web/src/pages/WorkspacePage.tsx:374` 类型错误阻断**（非本子任务文件，未修改）。本子任务修改文件作用域 tsc 通过、全量 Vitest 50 passed。主代理需修复该处后重跑 `npm --prefix web run check` 与官方配置的 Playwright（并同步旧 `du04.spec.ts` 的音量选择器 `音量（0–2）` → `音量（0–4）`）。
- 官方配置的 `npx playwright test e2e/du04-playback.spec.ts` 尚未在无其它 Vite dev server 且可执行 `npm run build` 的条件下重跑；本子任务通过临时配置在相同端口 18002/15173、相同真实服务/真实 Chromium/临时数据目录下验证 4/4 passed。建议主代理收尾时按官方配置再跑一次。
- WebAudio 增益已验证 0.1→1.5 的实际 PCM RMS ~15x 与导航清理；没有测到上限 4.0 的听感/削波，也未测无音频输出设备/被浏览器策略挂起且 resume 被拒绝等极端环境（此时 `play()`/`resume()` 失败路径沿用原有停止/回退逻辑）。
- 选源循环预览的源时间允许 ≤80ms 同步容差（Chromium 实测 max 0.719–0.751s，源区间 0.2–0.7s）；出口以 FFmpeg 精确渲染为准。
- 409 真实 E2E 覆盖视频裁切冲突；其余命令类型（字幕/音频/替换/排序等）由单测与主代理后端/E2E 覆盖。
- 未执行独立 Reviewer 审查或 HC-04；未 commit/push；未调用任何产品 Provider/外部计费服务。
