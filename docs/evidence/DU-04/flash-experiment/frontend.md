# DU-04 Developer 子任务 B：前端 Timeline 编辑与即时预览正确性

角色：Developer 协作者（非独立 Reviewer；未声称 R-04 或 HC-04 通过）。

- 工作区：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du04`
- 共享 HEAD：`44cdbbb7f37b6986851651b91fa081d00fb9bfa6`
- 开始时间：`2026-12-15T21:00:38+08:00`
- 结束时间：`2026-12-15T21:09:31+08:00`
- 独占修改文件：
  - `web/src/components/TimelineEditor.tsx`
  - `web/src/components/TimelineEditor.test.tsx`
  - `web/src/components/TimelinePreview.tsx`
  - `web/src/components/TimelinePreview.test.tsx`
  - 本证据目录 `docs/evidence/DU-04/flash-experiment/`
- 未修改 server、`web/e2e/du04.spec.ts`、其他 UI、OpenAPI/契约、DU-09；未启动 E2E 服务器；未调用产品 Provider；未 commit/push。工作区中其他修改文件（server/timeline_render.py、e2e、后端测试、ROADMAP 等）由主代理/其他协作者产生，不属于本子任务修改。

## 命令与结果（原始日志见 `raw/`）

| 时间（+08:00） | 命令 | 结果 | 原始日志 |
| --- | --- | --- | --- |
| 21:01:47–21:02:20 | `npm --prefix web run check`（修复前基线） | typecheck/build 通过；5 个测试文件 33 passed | `raw/frontend-first-check.txt` |
| 21:05:58–21:06:05 | `npx vitest run src/components/TimelineEditor.test.tsx src/components/TimelinePreview.test.tsx`（web 目录，新增回归首次运行） | 16 tests：11 failed / 5 passed（先红后修） | `raw/frontend-first-failures.txt` |
| 21:06:53–21:06:59 | 同上（修复后） | 16 passed | `raw/frontend-second-targeted.txt` |
| 21:07:28–21:07:37 | 同上（补充循环区间/多音轨回归后） | 18 passed | `raw/frontend-third-targeted.txt` |
| 21:07:40–21:08:15 | `npm --prefix web run check` | 5 文件 46 passed；typecheck/build 通过；exit=0 | `raw/frontend-final-check.txt` |
| 21:08:34–21:09:06 | 小清理后 `npm --prefix web run check`（最终） | 5 文件 46 passed；typecheck/build 通过；exit=0 | `raw/frontend-final-check-2.txt` |

## 发现的问题、首次失败证据与修复

1. **纯改字幕文字会解除 ASR/源联动（高）**
   - 位置：`TimelineEditor.tsx` 保存字幕按钮。
   - 首次失败：`raw/frontend-first-failures.txt` 中命令实际发送 `{type:"subtitle", clip_id:"s-linked", text:"只改文字", timeline_start:500000, timeline_end:900000}`，多出时间字段；后端约定仅改文字保留 `linked_group_id`/`source`，带时间即解除联动。
   - 修复：用未改动的显示值恢复精确原始微秒；仅当开始或结束微秒实际变化时才发送 `timeline_start`/`timeline_end`，纯改字只发送 `{type:"subtitle", clip_id, text}`。
   - 回归：`saves linked subtitle text without timing so the source linkage survives`；`sends both subtitle times for a timing edit while preserving the untouched microsecond edge`。

2. **未改动端点的微秒精度被三位小数输入框四舍五入（中）**
   - 位置：`TimelineEditor.tsx` 裁切、移动、循环结束、字幕时间。
   - 首次失败：原 `source_in=100400` 仅把 `source_out` 改为 `1.000` 时实际发送 `source_in:100000`；字幕 `timeline_end` 从 `900400` 变成 `900000`。
   - 修复：新增 `microsFromInput(value, original)`；输入字符串仍等于该端点初始显示文本时保留精确原始微秒，只有实际编辑的端点才按输入换算。字幕改时仍同时发送两端（未改端用精确原值）。
   - 回归：`keeps untouched microsecond endpoints exact when one trim or subtitle edge changes` 等。

3. **同 Clip 属性变化后即时预览不重新 seek/应用音量（高）**
   - 位置：`TimelinePreview.tsx` 视频/音频同步 effect。
   - 首次失败：修订后同一 `v1` 从 `source_in=500000` 裁到 `source_in=1000000` 且变速 2x，`video.currentTime` 仍为 0.5、`playbackRate` 仍 1；同一音乐 Clip 音量 0.5→0.25、`source_in` 200000→800000 后仍为 0.5/0.2。
   - 修复：视频 effect 依赖改为 `currentVideo` 对象与 `timeline.revision`（仍保留 `playhead/playing/currentProxy`）；音频 effect 依赖改为 `currentAudio` 数组（仍保留 `playhead/playing/proxyAssets`），增益/偏移/速率每次渲染同步；仅当 `paused` 状态需要变化时才 play/pause。
   - 回归：`re-seeks the same video clip and applies trim/rate changes after a new timeline revision`；`updates active audio volume and source offset when the same clip changes between revisions`。

4. **音量 >1 预览被静默钳制为 1，与服务端 IR 0..4 不一致（中高）**
   - 位置：`TimelinePreview.tsx` 音频输出；原 `media.volume = Math.min(1, clip.volume)`。
   - 修复：真实浏览器路径使用 WebAudio `MediaElementAudioSourceNode -> GainNode -> destination`，`gain = clip.volume`（限制 0..4），`media.volume = 1`；增益图按 audio 元素缓存在 WeakMap，重复渲染复用并更新 `gain.value`；点击播放时如 `AudioContext.state === "suspended"` 调用 `resume()`；无 `AudioContext` 或创建失败时回退到 `media.volume = min(1, volume)`（仅回退路径受浏览器上限 1 约束）。未改服务端上限/契约，未改 UI 标签 `音量（0–2）`（避免破坏现有 E2E 选择器，IR 中 0..4 的现有值可正确预览）。
   - 回归：`uses real WebAudio gain for IR volume above 1 instead of clamping the media element to 1`（FakeAudioContext 验证 1.5→0.25 更新、`media.volume` 保持 1、graph 复用）。
   - 边界：真实 Chromium 的可听增益、AudioContext 自动播放/恢复策略、代理媒体经 WebAudio 播放未在本子任务启动 E2E 实测，需主代理 E2E/人工确认。

5. **循环音频/无视频间隙时 audio timeupdate 会把播放头倒回循环起点（高）**
   - 位置：`TimelinePreview.tsx` `<audio onTimeUpdate/onEnded>` 与 `updateFromMedia`。
   - 原因：无视频时原实现由 audio 的 `timeupdate/ended` 调 `updateFromMedia`，loop 分支用 `% sourceDuration` 求局部时间后直接设为 `timeline_start + local`，忽略已循环轮数，会把墙钟播放头重置到首轮；音频结束后还会与墙钟 RAF 竞争。
   - 修复：移除 audio 元素驱动播放头的 `onTimeUpdate/onEnded`。无视频区间继续以墙钟 RAF 推进；有视频时以视频元素为时钟（新增逐帧 RAF 读取 `video.currentTime`，不再只依赖约 4Hz 的 `timeupdate`），音频始终从属于该播放头并按 `expectedSourceTime` 取模到所选源区间。
   - 回归：`does not let audio timeupdate rewind the playhead for looped music in a video gap`（600000 不被 0.1s timeupdate 重置）；`wraps a looped audio clip inside its selected source range at the playhead`（600000→源 0.3s，1000000→源 0.2s）。

6. **裁切片段越界与尾部音频/字幕间隙的播放头钳制（中高）**
   - 位置：`updateFromMedia` 末尾及速度切换时钟。
   - 首次失败：视频源 `source_out=1s`、音乐延续到 3s 时，`timeupdate currentTime=1.2s` 把播放头推到 1200000 而非钳制在 1000000，产生越界网格并可能跳过错位。
   - 修复：非循环片段局部时间钳制 `[0, duration_us]`，到 `clipEnd` 后精确落在片段终点；仅当 `clipEnd >= timeline.duration_us` 停止播放，否则由墙钟/下一视频继续尾部音频或字幕区间；移除旧的 ±2ms 阈值及只看音频的判断。
   - 回归：`clamps a trimmed video at its clip end before a trailing audio gap continues`；`keeps linked original audio and independent music synced to their own source offsets`（两条音轨独立偏移/音量）。

7. **切换到另一 Timeline 时保留旧播放头（低中）**
   - 位置：`TimelinePreview.tsx` 重置 effect。
   - 首次失败：同 revision 内把 `timeline.id` 从 `timeline-1` 换为 `timeline-2` 后 slider 仍为 1000000。
   - 修复：跟踪 `previousTimelineId`，id 改变时播放头归 0；同一 Timeline 新 revision 仍只做上限钳制。
   - 回归：`resets the playhead when a different timeline is opened`。

8. **409 后“载入最新”丢失已保留草稿且残留旧冲突提示（中高）**
   - 位置：`TimelineEditor.tsx` 加载 effect、表单回填 effect、`run` 错误处理。
   - 首次失败：409 后点击“载入最新”成功更新 revision 9 时旧 `role=alert` 仍在；重新选择片段后输入被服务器新值覆盖，原提示“草稿仍保留；请载入最新版本后重新提交”无法兑现。
   - 修复：409 时缓存所选片段检查器草稿（文本/时间/音量/静音/替换素材选择）；显式重载清除旧错误/提示并保留草稿，若片段仍存在则提示重新选择核对，选择该片段时回填草稿，提交时使用最新 `envelope.timeline.revision`；片段已不存在或项目切换/成功后清理草稿；成功后清空冲突草稿。
   - 回归：`keeps a 409 conflict draft across an explicit reload and resubmits against the latest revision`（最终提交 `expected_revision: 9` 且沿用 0.5 裁切草稿）；原 `trims only the selected Asset instance and keeps a stale draft after conflict` 保留通过。

9. **编辑已成功但后续 workspace 刷新失败被误报为编辑失败（中）**
   - 位置：`TimelineEditor.tsx` `run` 中 `await onRefresh()`。
   - 首次失败：编辑返回 revision 2 后 `onRefresh` 拒绝，表单不清空、`run` 返回 false，用户被告知失败而服务器实际已保存。
   - 修复：将编辑提交与工作区刷新错误分离；保存成功后即使刷新失败仍更新 envelope、notice、调用 `onPreview` 并返回 true，同时显示“Timeline revision N 已保存，但刷新工作区失败…”提示，指引稍后“载入最新”。
   - 回归：`keeps a committed edit and clears the form when the follow-up workspace refresh fails`。

## 未测试/待主代理验证的边界

- 本子任务按指令未启动 E2E 服务器，未运行 Playwright 真实 Chromium：真实播放/暂停、WebAudio 实际可听音量 >1、AudioContext 自动播放策略/resume、代理回退后 WebAudio 链路、循环接缝听感、逐帧视频时钟在真实编解码器上的流畅度、真实媒体 A/V 同步精度均由主代理 E2E 与人工 HC-04 验证；本文件只声称 Vitest/jsdom 与类型检查/生产构建结果。
- 无 `AudioContext` 的浏览器/环境回退到 `media.volume <= 1`，>1 增益不可听；该回退仅作兼容路径。
- DU-04 UI 不提供视频 `loop`/变速编辑入口；逐帧时钟与结束判断针对当前 UI 可产生的非循环视频与 loop 音乐。API 直接构造 `loop=true` 视频片段不在本次前端回归范围。
- 409 草稿恢复主要覆盖已选 Clip 检查器；新建字幕表单文本在重载前后因组件 state 保留而仍存在，但未额外增加针对新建表单 409 重载的专门断言。
- 未做独立 Reviewer 审查；未更新 RTM/ROADMAP/契约文档（由主代理统一处理）。
