# DU-04 Developer C2：contract-audit F05–F09 修复记录

- 性质：Developer 子任务 C2 自测记录，不是独立 Reviewer R-04-1/R-04-2，不签 DU-04/HC-04 通过。
- 基线与时间：`HEAD=44cdbbb7f37b6986851651b91fa081d00fb9bfa6`（产品基线 `269241e`）；执行时间 2026-12-15 21:20–21:25 +08:00（13:20–13:25Z）。
- 独占修改文件：
  - `server/timeline.py`
  - `server/timeline_models.py`
  - `tests/p3/test_du04_contract_fixes.py`（新增）
  - 本文件 `docs/evidence/DU-04/flash-experiment/contract-fixes.md` 及 `contract-fixes-*.log`
- 未修改：`server/analysis.py`、`server/plans.py`、`server/timeline_render.py`、前端、原 `tests/p3/test_du04.py`/`test_du04_boundaries.py`、原始 `contract-audit.md` 与首次 `contract-probe-*.log`/首次探针脚本；未触碰 F01–F04 的 `get_or_create`/`_raw_legacy_captions`/analysis/plans 逻辑（F05 仅在 `_convert_legacy` 内调整迁移时间与字幕相对时间映射）。未 commit/push，未启动子代理，未读取 Key/私有视频/DU-09，未调用付费产品 Provider。
- 并行工作区说明：修复及运行测试期间，其他代理同时修改了 `server/analysis.py`、`server/plans.py`、`server/worker.py`、`server/jobs.py`、`server/timeline_render.py`、前端、其他测试文件与 `server/timeline_subtitles.py`（见 recheck 日志 `git.dirty_files`）。本记录中断言/结果来自当前工作区实际运行；F05–F09 行为所在目标文件改动仅为本记录所列。

## 修复内容

### F05：旧计划按旧 renderer 帧分配一次性确定性迁移

- `server/timeline_models.py` 新增：
  - `frame_time_bounds(frame, fps)`：返回满足 `frame_index(t, fps) == frame` 的整数微秒闭区间（已对 `30/1` 与 `30000/1001` 做边界恒等校验）。
  - `legacy_frame_boundaries(durations_us, fps)`：一次整数累计计算旧 renderer 风格累计帧端点 `[0, F1, F2, ...]`，每个片段至少 1 帧；避免先逐段取整再累加的漂移。
- `server/timeline.py` 新增 `_legacy_timing_allocations`，`_convert_legacy` 使用它：
  - 先一次性计算旧累计帧端点，再为每段选择确定的 `timeline_start`，使片段时间微秒非重叠且新 IR 量化帧区间尽可能等于旧分配；普通帧对齐计划保持原连续源游标，短于半帧被强制 1 帧的片段只做必要位移。
  - 源 `source_in/source_out`、`asset_id`/`source` 哈希引用不修改；视频、原声联动组保持同一 `timeline_start`/`linked_group_id`/源时间区间；ASR 字幕保持交集后的绝对源引用与源时间，`timeline_start` 随所属片段迁移位移并保持“片段起点 + 源偏移”映射。
  - 音乐循环长度取迁移后片段最大微秒结束点（输出再由 renderer 按量化总时长封装）。
  - 记录时间变更：`Timeline.metadata["legacy_frame_allocation"]` 保存 `fps`、`source_total_us`、`legacy_total_frames`、`migrated_total_frames`、`timeline_end_us`；`metadata["legacy_time_changes"]` 记录实际发生位移或帧数变化的视频/原声/源字幕 Clip（`clip_id`、`track_id`、`source_in`、`source_out`、`legacy_timeline_start_us`、`timeline_start_us`、`delta_us`，媒体 Clip 另含 `legacy_frames`/`migrated_frames`）。未改动既有 `metadata["warnings"]`（保留其他测试对 warnings 的精确断言）。
  - 对旧计划片段源区间/时间超 2 小时、旧计划片段数超过 `MAX_CLIPS` 或迁移后总片段数超过 `MAX_CLIPS` 的情况返回 413 `timeline_limit`。
- 首次探针复核（`contract-fixes-recheck-legacy-short.log`）：原 F05 探针 `[0,10000us]` + `[10000,500000us]` 由 422 `frame_overlap` 变为 200 `migrated=true`；`legacy_frame_allocation` 为 `legacy_total_frames=15, migrated_total_frames=15, source_total_us=500000, timeline_end_us=506667`；视频/原声第二段 `source_in/out=10000/500000` 保持、`timeline_start=16667`、`legacy_time_changes` 记录 `delta_us=6667`；旧 renderer 对照帧分配仍为 `[1,14]` 共 15 帧。

### F06：只允许音乐轨 loop（命令层 + validate 双防护）

- `server/timeline.py`：
  - `_add` 拒绝 `command.loop` 且 `track.role != "music"`：422 `invalid_loop`（`只有音乐轨片段支持循环`）。
  - `_trim` 的 `timeline_end_us` 分支要求 `clip.loop` 且 `track.role == "music"`，否则 422 `invalid_time_range`（`只有循环音乐片段可以调整输出长度`）。
  - `validate` 对任何 `clip.loop and track.role != "music"` 抛 422 `invalid_loop`。
- 原非循环音乐 `trim_clip(timeline_end_us=...)` 仍返回 422 `invalid_time_range`；音乐 `loop=true` 添加与延长仍正常。
- 复核（`contract-fixes-recheck-loop-video.log`）：视频 `add_clip(loop=true)` 返回 422 `invalid_loop` 且 Timeline 不变；音乐 `add_clip(loop=true)` 200、`trim_clip(timeline_end_us=2s)` 200 且 `duration_us=2000000, loop=true`。新测试同时直接调用 `TimelineService.validate` 验证持久化视频 loop 被拒绝。

### F07：重排对所有实际移动的联动 Clip 做锁校验，整批回滚

- `server/timeline.py` `_reorder` 改为两阶段：先按新顺序计算每个视频及其 `_linked(..., "linked")` 组的 `delta`；凡 `delta != 0` 的组对组内每个 Clip（视频、原声、源字幕）调用 `_editable`（409 `clip_locked`）。全部通过后才真正修改候选快照；任何锁冲突在修改前抛出，`execute` 事务整批回滚，不写 Timeline/收据/项目状态。
- 复核（`contract-fixes-recheck-locked-reorder.log`）：锁定视频及联动原声的合法 IR 上，查询未锁第二片段执行 `reorder_clip(target_index=0)` 由 200 移动锁定片段变为 409 `clip_locked`，锁定片段 `timeline_start` 保持 0。
- 新测试覆盖两种来源：只锁联动原声（视频未锁）也拒绝；批次中先执行合法 `set_audio(volume=0.5)` 再触发重排锁冲突，验证 volume 不泄漏、Timeline/文档数/project_revision 全不变。

### F08：仅当前替换解除目标旧源联动，其他轨字段不改写

- `server/timeline.py` `_replace`：
  - 当 `command.link_mode == "current"` 且目标是 `video` 轨且带 `linked_group_id` 时，仅把目标视频 Clip 的 `linked_group_id` 置 `None`；原 `audio-original`、`subtitle-s1` 等其他 Clip 的所有字段（含其旧 `linked_group_id`、源区间、ID、时间）完全不改。后续对目标视频的 `linked` trim/move 只作用于该视频，不会改旧 Asset 音频/字幕。
  - 之后若对已解除联动的视频执行 `link_mode="linked"` 替换，会为目标视频新建联动组并按新 Asset 需要重建原声，不触碰旧组其他 Clip。
  - `linked` 替换原有“移除旧源原声/字幕并重建新源原声”逻辑保留；摘要文本区分 current 解除旧源联动。
- 复核（`contract-fixes-recheck-cross-asset.log`）：`replace_clip(video, B, link_mode=current)` 200 后视频 `linked_group_id=null`，旧 A 原声仍为原组 `link-b1bc...`、`source 0..2s`；随后对视频 B `linked` trim 到 `source 1..2s` 200，B 视频变为 `source 1..2s, duration 1s`，旧 A 原声保持 `asset A, source_in=0, source_out=2_000_000, duration_us=2_000_000`（`audio_source_range_rewritten_without_A_target=false`）。原边界测试（`test_replace_linked_clears_old_source_audio_and_subtitles_current_keeps_them` 等）逐字段断言通过。

### F09：资源上限业务拒绝明确 413，严格 Schema 不放宽

- 保持 `TimelineClip`/`TimelineTrack`/`TimelineCommandRequest` 等严格 Pydantic Schema（`StrictMicros` 上限、`MAX_CLIPS` 列表长度、布尔不可当数字、commands 最多 50 等均不改）。
- `server/timeline.py` `execute` 捕获 `ValidationError`，通过 `_is_timeline_resource_limit_error` 将可预测资源上限映射为 `ServiceError(413, "timeline_limit", "Timeline超过资源上限")`：
  - 跨字段 `timeline_start + duration_us > MAX_TIMELINE_US`（模型 `value_error` 文案 `clip exceeds the two-hour Timeline limit`）；
  - 模型字段上限 `le == MAX_TIMELINE_US`（例如 Asset 默认源区间超过 2 小时导致 Clip 构造时字段越界）；
  - 单轨 `clips` 列表 `too_long` 且 `max_length == MAX_CLIPS`（第 1001 个片段）。
- 既有 `validate` 的总片段数 > `MAX_CLIPS` / 时间 > 2 小时的 413 `timeline_limit` 保留；旧计划迁移超时/超片段数也明确 413。
- 复核（`contract-fixes-recheck-limits.log`）：`move_clip(timeline_start=MAX_TIMELINE_US)` 与 `add_clip(timeline_start=MAX-500000)` 由 422 `invalid_edit` 变为 413 `timeline_limit`（`Timeline超过资源上限`）；51 条命令仍为 422 `validation_failed`。新测试额外验证字段直接超上限（`MAX_TIMELINE_US+1`）、布尔代替数字、51 条命令仍 422 `validation_failed` 且状态不变；并构造合法 1000 片段视频轨后添加第 1001 个片段返回 413 `timeline_limit` 且状态不变。

## 先红后修与测试结果

1. 先写 `tests/p3/test_du04_contract_fixes.py`（6 个测试）并在修复前运行：**6 failed**（`contract-fixes-red.log`）。失败原因与审计一致：F05 迁移 422 `frame_overlap`/缺少帧分配元数据；F06 视频 loop 200；F07 重排移动锁定联动音频 200；F08 `linked_group_id` 未解除；F09 时间越界返回 422 `invalid_edit`。
2. 实现修复后同一测试：**6 passed**（`contract-fixes-green.log`，最终 `contract-fixes-final-own.log`：`6 passed, 1 warning in 13.21s`；warning 为既有 Starlette/httpx `StarletteDeprecationWarning`）。
3. 原 DU-04 测试最终回归：`.\.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04.py` → **8 passed, 1 warning in 22.58s**（`contract-fixes-final-du04.log`）。
4. 后端边界测试最终回归：`.\.venv\Scripts\python.exe -m pytest -q tests/p3/test_du04_boundaries.py` → **12 passed, 1 warning in 30.90s**（`contract-fixes-final-boundaries.log`）。
5. 新测试中 F05 真实验证：使用真实 FFmpeg 生成源素材、经 FastAPI/SQLite 迁移、Worker+ArtifactService 真实导出并下载；FFprobe `-count_frames` 验证输出 **15 帧**、H.264/yuv420p、AAC 48k 立体声；完整解码通过；PCM 非静音；VTT 包含按迁移后时间映射的 `Tiny cue`/`After short`；源文件 SHA-256 不变；导出后 linked trim 仍同步更新视频/原声/源字幕并保持组与源引用。
6. 新测试中 F05 漂移回归：旧计划 30 段各 `1.01s`（总 30.3s=909 帧），迁移后每段量化帧区间等于一次累计分配的旧帧边界、总帧 909、无逐段舍入累计漂移；重复 GET Timeline 返回同一 IR。

## 原始日志清单（本任务自有日志，均在 `docs/evidence/DU-04/flash-experiment/`）

| 文件 | 内容 |
| --- | --- |
| `contract-fixes-red.log` | 修复前新测试首次运行：6 failed |
| `contract-fixes-green.log` / `contract-fixes-final-own.log` | 新测试修复后/最终：6 passed |
| `contract-fixes-original-du04.log` / `contract-fixes-final-du04.log` | 原 `tests/p3/test_du04.py`：8 passed |
| `contract-fixes-boundaries.log` / `contract-fixes-final-boundaries.log` | `tests/p3/test_du04_boundaries.py`：12 passed |
| `contract-fixes-recheck-legacy-short.log` | 首次 F05 探针脚本复跑：200 migrated、15 帧分配、delta 6667 记录 |
| `contract-fixes-recheck-loop-video.log` | F06 复核：视频 loop 422 invalid_loop、音乐 loop/延长正常 |
| `contract-fixes-recheck-locked-reorder.log` | 首次 F07 探针脚本复跑：重排 409 clip_locked、未移动 |
| `contract-fixes-recheck-cross-asset.log` | 首次 F08 探针脚本复跑：旧 A 音频 0–2s 不变、B 视频 linked trim 1–2s |
| `contract-fixes-recheck-limits.log` | 首次 F09 探针脚本复跑：move/add 413 timeline_limit、51 commands 422 |

## 接口/协调备注与未测限制

- 协调备注：F05 迁移元数据新增键 `legacy_frame_allocation` 与 `legacy_time_changes`，不改变 `warnings` 键；F06 新错误码 `invalid_loop`（422），非循环/非音乐 `timeline_end_us` 仍为 `invalid_time_range`；F08 current 替换目标视频 `linked_group_id` 变 `None`（其他 Clip 字段完全不变）；F09 上述可预测资源上限统一 413 `timeline_limit`，DTO Schema 直接拒绝仍 422 `validation_failed`。F04/F01–F03 的 analysis/plans/main agent 修改未由本子任务改动；本子任务的 F05 元数据/时间逻辑与 main agent F04 后续在 `_convert_legacy` 字幕读取的改动需保持兼容（当前未触碰 `_raw_legacy_captions`/`get_or_create`）。
- 未测/限制：未运行全量 `pytest`、DU-01/02/03 全量累计回归、前端 `npm run check`/E2E、OpenAPI/文档检查、`scripts/check_phase3.py`（其他代理/主代理负责；运行期间工作区有并行未提交修改）；未调用任何真实/付费模型或 ASR Provider；未做独立 R-04/HC-04 审核；未提交、未 push。F05 的旧计划迁移以合成的旧 schema fixture 验证，未使用真实历史 SQLite 文件。
