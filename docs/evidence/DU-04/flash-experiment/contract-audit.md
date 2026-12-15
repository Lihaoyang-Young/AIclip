# DU-04 契约、迁移与模型边界只读审查（Developer 协作子任务 C）

- 执行时间：2026-12-15 21:07–21:12 +08:00（日志 `time_utc` 13:07–13:12Z）。
- 审查对象：`HEAD=44cdbbb7f37b6986851651b91fa081d00fb9bfa6`（产品基线 `269241e45f9a72c0ae2b0efde15709988bc158b8`），重点文件 `server/timeline_models.py`、`server/timeline.py`、`server/analysis.py`、`server/plans.py`、`server/worker.py`、`server/artifacts.py` 及其相关 diff，参照 `AGENTS.md`、`tasks/DU-04.md`、`docs/PRD.md` P3-R016～019、`docs/ACCEPTANCE.md` P3-AT016～019/G-01～G-08、`docs/ARCHITECTURE.md`。
- 环境：Windows / PowerShell，`.venv` Python 3.13.14，真实 FFmpeg/FFprobe（仅用于生成本地 1–2 秒测试素材与旧适配器对照）；Provider/ASR 使用 `tests/p3/test_du03_workflow.py` 的 loopback 确定性桩（无任何付费产品 Provider 调用、无 Key/私有视频读取、未触碰 DU-09）。
- 工作区状态说明：复现时工作区已有其他并行代理的未提交改动（`server/timeline_render.py`、前端、部分测试/文档，见各日志 `git.dirty_files`）；本审查目标后端文件 `server/timeline.py`、`server/timeline_models.py`、`server/plans.py`、`server/analysis.py`、`server/artifacts.py`、`server/jobs.py`、`server/assets.py`、`server/worker.py` 在复现时均无 diff（各日志 `target_files_dirty=(none)`）。F-04 的渲染输出受并行修改中的 `timeline_render.py` 影响，但迁移后空字幕轨、`subtitles_requested=true`、0 次 ASR 调用、旧适配器可生成字幕均由未改动目标文件直接产生；其他发现均在目标文件未改动路径上复现。
- **性质声明：本文件是协作子任务的只读审计，不是正式独立 R-04，不签署整个 DU-04 通过，也不代表其他代理负责的 renderer/前端/全量后端测试结论。**

## 发现摘要

| ID | 严重度 | 标题 | 状态 |
| --- | --- | --- | --- |
| F-01 | High | 只读 `GET /timeline` 初始化空 Timeline 会使排队中的旧 selection 以 `timeline_conflict` 失败且无法重试恢复 | 已复现 |
| F-02 | Medium | selection 在发布时才检查 base Timeline；已注定失败的旧 selection 仍调用付费分析/ASR，重试还会重复调用 ASR | 已复现 |
| F-03 | Medium | selection 的 ASR 字幕行绕过 `validate_captions`：`text=null` 被持久化为字幕 `"None"`，`text=""` 使整个 selection `internal_error` 回滚 | 已复现 |
| F-04 | High | 真实 DU-03 旧计划迁移丢失已请求的字幕：旧 `raw_plan` 不含 captions，新批准渲染改走冻结 Timeline 且不再执行 ASR | 已复现 |
| F-05 | Medium | 旧 DU-03 合法计划含短于半帧的中间片段时迁移被 `frame_overlap` 拒绝，旧渲染器本可渲染 | 已复现 |
| F-06 | Medium | `add_clip` 允许视频 `loop=true`，随后 `trim_clip(timeline_end_us, link_mode=linked)` 只延长视频、不延长联动原声，违反“loop仅用于循环音乐” | 已复现 |
| F-07 | Medium | `reorder_clip` 绕过非目标片段及联动片段的 `locked` 校验，移动已锁片段返回 200 | 已复现（通过固化合法 IR revision 设置 locked） |
| F-08 | Medium | `replace_clip(link_mode=current)` 留下跨 Asset 联动组，之后 linked trim 用目标视频的源坐标改写另一 Asset 音频的 `source_in/out` | 已复现 |
| F-09 | Low | 超过 2 小时上限实际返回 422 `invalid_edit`，`validate` 中设计的 413 `timeline_limit` 不可达 | 已复现 |

## 详细发现

### F-01（High）只读 `GET /timeline` 初始化空 Timeline 使排队中的旧 selection 失败且无法恢复

- 位置：`server/plans.py:403-409`（approval 时把 `base_timeline_ref=state.get("active_timeline_ref")` 写入 selection job，未初始化时为 `None`）；`server/timeline.py:195-232`（`GET /timeline` 的 `get_or_create` 创建 rev1 空 Timeline 并设置 `active_timeline_ref`）；`server/timeline.py:272-277`（`import_legacy` 用 `active_timeline_ref != base_timeline_ref` 精确比较并抛 409 `timeline_conflict`）。
- 复现（`contract-probe-selection-init.py` 场景 A，日志 `contract-probe-selection-init.log`）：
  1. 注册/建项目，上传 1 秒视频；未调用 `GET /timeline`；collaborative + `subtitles=true` 创建评估并运行 worker（assessment `waiting_approval`，analysis 调用 1 次）。
  2. 批准 creation，selection job 入队，其 `base_timeline_ref=null`。
  3. 仅调用 `GET /api/projects/{id}/timeline`：返回 200、`migrated=false`、revision 1、0 个片段、`project_revision=8`。
  4. 运行 selection worker：实际 analysis 调用 1→2、ASR 调用 0→1；selection job 状态 `failed`，`error_code=timeline_conflict`，`error_message=选段期间Timeline已有手动修改，旧结果未覆盖`（实际没有任何手改）；`timeline` 仍为空 rev1，`edit_plan_ref=null`，`project_documents` 只有 conversation/creation_plan/timeline 各 1，无 edit_plan。
  5. 重试该失败 selection：`POST /jobs/{id}/retry` 返回 201，worker 再次执行后仍 `failed/timeline_conflict`；analysis 计数保持 2（命中缓存），ASR 计数再 +1（1→2）。
  6. 重放 creation 批准（`POST /plan-approvals`）：返回 409 `idempotency_conflict`（`同一幂等键不能用于不同任务输入`），因为重放时 `_queue_next` 捕获的新 `base_timeline_ref`（rev1）与旧 selection job 的 `None` 不同。
- 实测关键值：`selection_base_timeline_ref=null`；`GET /timeline` 200 空 rev1；selection `failed/timeline_conflict`；retry 201 后仍 `failed/timeline_conflict`；批准重放 409 `idempotency_conflict`；analysis 1→2，ASR 0→1→2。
- 影响：用户只需在 selection 排队/运行期间打开或刷新“智能剪辑”页面（前端 `TimelineEditor` 挂载即 `GET /timeline`），就会把无手改的空 Timeline 初始化算作冲突，令正常 AI 选段失败；重试和批准重放都不能恢复，只能重新发起评估/新计划。数据未被旧结果覆盖，但功能被阻断且产生额外 ASR 调用。
- 修复方向（供参考）：只读初始化不应造成旧 selection 冲突（例如 selection 以“基准 revision 为 None 时，若当前 ref 仍为初始空 Timeline 则允许转换”或把初始化纳入基准比较逻辑之外）；并在 selection worker 开始模型/ASR 调用前先校验 base ref；修复后需回归“批准后打开编辑页”“重试”“批准重放”三个路径。

### F-02（Medium）旧 selection 在已注定失败时仍执行付费分析/ASR；失败重试重复 ASR

- 位置：`server/analysis.py:572-639` 的 `select` 入口只校验 `selection_input_hash`/approval，不校验 `claimed.input["base_timeline_ref"]` 与当前 `active_timeline_ref`；ASR 在 `server/analysis.py:682-703` 先执行；最终冲突才在 `server/plans.py:355-364` → `server/timeline.py:272-277` 抛出。
- 复现（同一日志场景 B）：
  1. 先 `GET /timeline` 得 rev1；approve creation 入队 selection（base ref rev1）。
  2. 在 selection worker 运行前通过 `POST /commands` 添加一个视频片段成功（200，Timeline rev2；联动原声/视频均 1 个，视频起点 0）。
  3. 运行 selection worker：selection job `failed/timeline_conflict`，最终 Timeline 保持 rev2 手改内容、`edit_plan_ref=null`（**没有覆盖手改，符合数据安全预期**）；但 provider 计数从 `(analysis=1, asr=0)` 增为 `(2, 1)`，即已注定失败的旧 selection 仍完成了 1 次分析调用和 1 次 ASR 调用。
- 配合 F-01 场景 A 的 retry：analysis 缓存命中（2 不变）但 ASR 仍再调用（1→2）。
- 影响：浪费付费分析/ASR 调用与配额；用户在运行期间手改后，旧任务仍消耗外部调用直到发布阶段才失败；ASR 结果未被缓存/复用，重复失败重试会重复调用 ASR。数据本身未被旧结果覆盖。
- 修复方向：`select` 开始前检查 base ref（与当前 active ref 比较），不匹配立即以 `timeline_conflict` 失败且不调用模型/ASR；或将 ASR 结果纳入按素材/模型/计划/字幕参数键控的缓存并保证失败重试不重复计费。

### F-03（Medium）ASR 字幕行未经过 `validate_captions`：`null` 变假字幕 `"None"`，空串导致 selection `internal_error`

- 位置：`server/analysis.py:682-703` 将 `transcribe_selected` 返回的原始 rows 直接交给 `publish_edit`；`server/timeline.py:337-358` 使用 `str(text).split()` 并直接构造 `TimelineClip`（`server/timeline_models.py:81-82` 仅拒绝空/空白/NUL），没有调用 `core/schemas.py:99-125` 的 `validate_captions`（旧 DU-03 的 `core/pipeline.py: publish_plan` 路径会调用它，丢弃无效行并给出 `discarded_captions` 警告）。`server/worker.py:142-155` 只把 `ServiceError` 映射为业务错误，其他 `ValueError`/`ValidationError` 落为 `internal_error`。
- 复现（`contract-probe-asr-validation.py`，日志 `contract-probe-asr-validation.log`；仅将 loopback 桩的 ASR sentence.text 改为 null / 空串）：
  - `text=null`：selection job `status=waiting_approval`；`Timeline` rev1 持久化字幕 Clip `text="None"`（`timeline_start=0, source_in=0, source_out=500000`），并生成 edit_plan rev1；`workflow_stage=cut_review`。旧路径应丢弃该无效行。
  - `text=""`：selection job `status=failed, error_code=internal_error, error_message=任务执行失败，可安全重试`；`timeline=null`，`edit_plan_ref=null`，`project_documents` 只有 conversation/creation_plan，`workflow_stage` 停在 `prepare_edit`，无任何文档被部分写入（事务回滚正常）。
- 影响：`null` 会向正式 IR 写入虚假字幕 `"None"`，后续预览/渲染可能把它烧进成片，违反“不虚构对白/不虚构字幕”的内容约束；空串/超长/NUL 等异常 ASR 行会把整个 selection job 变成泛化 `internal_error` 并回滚计划发布，旧 DU-03 行为是丢弃无效字幕并带警告继续发布。根因是 ASR 输出未在服务端校验边界统一清洗。
- 修复方向：对 ASR rows 复用/扩展 `validate_captions`（字符串类型、空白、NUL、长度上限、source_id/时间范围/数量上限），无效行丢弃并记录警告到 Timeline metadata；禁止 `str(None)` 兜底。

### F-04（High）真实 DU-03 旧项目迁移后丢失已请求字幕：旧 `raw_plan` 不含 captions，新批准渲染不再执行 ASR

- 位置：`server/timeline.py:249-258` `_raw_legacy_captions` 只从 `payload["raw_plan"]` 的 `captions` 字段恢复字幕；`server/timeline.py:293-383` 迁移只把这些行转为字幕 Clip；`server/plans.py:425-440` 在旧项目批准 cut 时若已有 `active_timeline_ref`（迁移后即存在）就把冻结 `timeline_ref` 放入 render job；`server/analysis.py:747-750` 因此委托给 `TimelineRenderer`，不再走旧路径的 `Workspace.render`/`core.pipeline.publish_plan` ASR。基线 `269241e:server/analysis.py` 的 select 保存的 `raw_plan` 是 analyzer 原始响应（不含 ASR captions），字幕是 render 时由 `transcribe_selected` 临时生成。
- 复现（`contract-probe-legacy-subtitles.py`，日志 `contract-probe-legacy-subtitles.log`）：使用与基线持久化形状一致的旧 `edit_plan`（`raw_plan` 为 analyzer 的 `{"tool":"assemble","workflow_id":"campus_vlog_v1","clips":[...]}`，不含 captions；`export_settings.subtitles=true`，`workflow_stage=cut_review`，无 `active_timeline_ref`），迁移/批准/渲染与旧适配器对照：
  - `GET /timeline`：200、`migrated=true`、rev1；metadata `origin=legacy_edit_plan, subtitles_requested=true, asr_subtitles_imported=false, warnings=[]`；`subtitle` 轨 `subtitle_clips=[]`；迁移期间 ASR 调用 0 次。
  - 批准 cut：render job input 同时含 `edit_plan_ref` 和 `timeline_ref`；worker 渲染成功，`result_subtitles_vtt=null`，仅返回 warning `所选片段未得到可用对白字幕，已继续导出。`；整个流程 ASR 调用 0 次。
  - 对照（同输入、同 `subtitles=true` 的旧适配器 `core.pipeline.publish_plan(transcribe=True)`）：status `success`，新增 ASR 调用 1 次，`subtitles_vtt="WEBVTT\n\n00:00:00.000 --> 00:00:00.900\nLegacy dialogue\n"`，`warnings=[]`。
- 影响：升级前已完成 selection、仍处于 `cut_review` 或准备重新渲染的真实 DU-03 项目，在 `GET /timeline` 迁移后批准 cut，会把原本请求并应生成的字幕静默变成空字幕轨（只有渲染结果里一条 warning）；与“旧计划一次转换”“DU-03 字幕回归/不破坏旧行为”不一致。既存旧成片文件本身未被删除，但旧项目新批准渲染的能力回退了。
- 修复方向：迁移旧项目时对 `subtitles_requested=true` 且旧持久化无字幕的情况提供可追溯恢复（例如从旧计划重新运行 ASR 并转换，或在批准/渲染前明确要求重新生成字幕并保留旧适配器 fallback 语义），不能仅靠一条渲染 warning 当作已保留旧行为。修复后需用真实旧数据库形状回归字幕文本/时间与导出 VTT。

### F-05（Medium）旧 DU-03 合法计划含短于半帧的中间片段时迁移 `frame_overlap` 失败

- 位置：`server/timeline.py:312-359` 按微秒累计 `cursor` 生成连续旧片段；`server/timeline.py:722-732` 迁移时做相邻帧量化重叠校验；`server/timeline_models.py:297-300` `quantized_clip_frames` 强制每片段至少 1 帧（`max(start+1, end)`）。旧 DU-03 渲染器 `core/editor.py:166` 的 `_segment_lengths` 用累计时间取整并同样保底 1 帧，但不会因相邻片段共享边界帧而拒绝。
- 复现（`contract-probe-legacy-short-clip.py`，日志 `contract-probe-legacy-short-clip.log`）：
  - 旧计划 clips：`[0, 10_000us]`、`[10_000, 500_000us]`（第一段 0.01s，连续第二段）。旧 `_segment_lengths` 实测 `[1, 14]` 帧、总 15 帧（可渲染）。
  - 在当前工作区 `GET /timeline` 迁移：返回 422，`code=frame_overlap`，`message=片段按目标帧率量化后会重叠，请调整边界`；迁移后 `timeline_documents=0`、`active_timeline_ref=null`（未持久化任何 Timeline/项目状态）。
- 影响：升级前旧渲染器可接受/可渲染的合法旧计划（例如中间极短片段/末帧短片段边界）可能在迁移时永久失败，`GET /timeline` 无法初始化 Timeline，新版编辑/导出入口不可用；与 S3“短/末帧短片段”兼容性目标相冲突。
- 修复方向：迁移旧计划时按旧渲染器的实际帧分配规则预量化/对齐旧片段边界（或在旧计划迁移路径对帧重叠做确定性修复并记录 notice），再生成 IR；避免直接套用新手动编辑的“帧交集即拒绝”规则导致旧合法计划不可迁移。修复后需用 `[0.01s, 0.49s]` 等边界 fixture 回归迁移与真实渲染。

### F-06（Medium）`loop=true` 被接受于视频轨，且 linked trim 只延长视频不延长联动原声

- 位置：`server/timeline_models.py:56-96` 只校验 `loop` 片段 `duration_us>=1`，不限制 track 角色；`server/timeline_models.py:197-204` `AddClipCommand.loop` 对所有轨道开放；`server/timeline.py:441-477` `_add` 只把 `loop` 传给目标片段，视频轨接受 `loop=true`，而同一联动组的原声片段固定 `loop=False`；`server/timeline.py:479-527` `_trim` 的 `timeline_end_us` 分支按 `clip.loop` 放行任意延长，`validate`（681-732）不拒绝视频 loop。违反 `docs/ARCHITECTURE.md:87` “loop仅用于明确循环的音乐输出长度”。
- 复现（`contract-probe-loop-video.py`，日志 `contract-probe-loop-video.log`）：
  - 上传 1s 视频/1s 音频，`add_clip` 到 `video-v1` 带 `loop=true`：返回 200；视频 Clip `loop=true, duration_us=1_000_000`，联动 `audio-original` Clip `loop=false, duration_us=1_000_000`（同一 `linked_group_id`）。
  - 对该视频执行 `trim_clip(timeline_end_us=2_000_000, link_mode="linked")`：返回 200；视频 `duration_us=2_000_000, loop=true`，联动原声仍 `duration_us=1_000_000, loop=false`，Timeline `duration_us=2_000_000`。时间轴出现“2 秒视频 + 1 秒联动原声”的不一致状态，渲染器会把视频末帧冻结延长而不是循环/拒绝（本审计未评价渲染器实现细节）。
  - 对照：非循环音乐 `add_clip(audio-music, loop=false)` 后 `trim_clip(timeline_end_us=...)` 返回 422 `invalid_time_range`（`非循环片段的长度由源区间和速度决定`），说明延长本应受 loop 限制。
- 影响：公开 API 可创建不符合 IR 契约的 `loop=true` 视频片段，并通过 `timeline_end_us` 绕过源范围/时长约束产生音画时长错配；Schema/validate 未在服务端强制执行“loop 仅音乐”。修复需在命令层与服务层 validate 拒绝非 `audio-music`（或非 music role）的 `loop=true`，并禁止对非音乐片段使用 `timeline_end_us` 延长；同时补 Schema 无效样例测试。

### F-07（Medium）`reorder_clip` 绕过锁定：移动非目标锁定片段/其联动音频仍返回 200

- 位置：`server/timeline.py:419-439` `_apply` 只对命令目标 `clip` 调用 `_editable(clip)`；`server/timeline.py:548-570` `_reorder` 对所有视频片段及 `self._linked(...)` 直接加位移并标记，没有对非目标视频或联动音频/字幕调用 `_editable`。`server/timeline.py:400-403` 已有 `clip_locked` 409 规范。
- 复现（`contract-probe-locked-reorder.py`，日志 `contract-probe-locked-reorder.log`）：通过公开 API 建两个连续视频片段（rev3），再在与旧计划/未来锁定功能相同的正式 `project_documents(kind='timeline')` 中持久化 rev4，使第一个视频及其联动原声 `locked=true`（当前 DU-04 无公开锁定命令，故以合法 Schema 持久化状态复现）：
  - 直接 `move_clip` 目标锁定视频：返回 409 `clip_locked`（对照：目标锁校验存在）。
  - 选择第二个**未锁定**视频执行 `reorder_clip(target_index=0)`：返回 200，`new_revision=5`；原本在 `timeline_start=0` 的锁定视频与锁定联动原声都被移动到 `timeline_start=1_000_000`，`locked` 仍为 `true`。
- 影响：客户端/未来 Agent 只选未锁片段排序，也能在无提示下移动锁定片段及其联动轨；与 `locked` 字段和 409 `clip_locked` 约定矛盾，且前端排序按钮并不检查轨道上其他片段的 `locked`。说明：当前 DU-04 没有创建 `locked=true` 的公开命令，因此这是对持久化 IR/Schema 契约的已确认服务端缺陷（DU-05 锁定功能落地前应修复）。修复需在 `_reorder` 移动前对每个将被移动的视频及其联动组执行 `_editable` 校验，或只允许重排无锁定冲突的组。

### F-08（Medium）`replace_clip(link_mode=current)` 形成跨 Asset 联动组，后续 linked trim 改写另一 Asset 音频源区间

- 位置：`server/timeline.py:583-625` `_replace` 在 `link_mode="current"` 时只改视频 Clip 的 `asset_id/source`，保留旧 `linked_group_id`、旧 Asset 的 `audio-original`/ASR 字幕在组内；`server/timeline.py:488-497` `_trim` 对 `_linked` 中所有非字幕媒体 Clip 直接赋同一个 `source_in/source_out`（命令目标所在 Asset 的源坐标），不校验联动对象的 `asset_id` 是否一致；`validate`（681-732）也未拒绝跨 Asset 联动组。
- 复现（`contract-probe-cross-asset-link.py`，日志 `contract-probe-cross-asset-link.log`）：上传不同内容的视频 A（红/1kHz）与 B（蓝/700Hz，2s），`add_clip(A)` 后执行 `replace_clip(视频, asset=B, link_mode="current")`（200）：此时视频 `asset_id=B`，联动原声仍 `asset_id=A, source_in=0, source_out=2_000_000`，两者仍共享同一 `linked_group_id`。随后对视频 B 执行 `trim_clip(source_in=1_000_000, source_out=2_000_000, link_mode="linked")`（200）：视频 B 变为 `source 1s..2s, duration=1s`，**A 的原声也被从 `source 0s..2s` 改写为 `source 1s..2s, duration=1s`**（`audio_asset_is_still_A=true`，`audio_source_range_rewritten_without_A_target=true`），联动字幕也会走同一源区间重映射。
- 影响：通过全公开 API 即可让旧素材 A 的音频片段被视频 B 的裁切源坐标静默改写，选中/丢失 A 的哪一段完全取决于 B 的源时间；源引用映射与用户对“仅替换当前视频轨”的预期被破坏，可能改变成片声音内容且无提示。修复方向：`replace_clip(current)` 时应解除旧源联动关系或明确重建独立组；linked trim 仅允许共享同一 asset/source 语义的片段，跨 Asset 联动应拒绝或分别按时间偏移映射而不是复制 `source_in/out`。

### F-09（Low）超过 2 小时上限返回 422 `invalid_edit` 而非 413 `timeline_limit`

- 位置：`server/timeline_models.py:92-93` 在 `TimelineClip` 模型校验中对 `timeline_start+duration_us > MAX_TIMELINE_US` 抛 `ValueError`；`server/timeline.py:780-785` 将模型 `ValueError` 统一转 `ServiceError(422, "invalid_edit")`，因此 `server/timeline.py:694-695` 设计中的 413 `timeline_limit` 在常规命令路径不可达。
- 复现（`contract-probe-limits.py`，日志 `contract-probe-limits.log`）：对 1s 视频执行 `move_clip(timeline_start=MAX_TIMELINE_US=7_200_000_000)` 与 `add_clip(timeline_start=7_199_500_000)`，均返回 422 `code=invalid_edit`；对照 51 条命令请求返回 422 `validation_failed`（路由 Schema 上限正常）。拒绝本身生效，但状态码/code 与资源上限契约及 `validate` 的 `413 timeline_limit` 不一致，客户端无法区分“格式/语义非法”与“配额/资源上限”。修复可在模型校验改为不抛该条件或让 validate 先于模型校验执行，并保留事务原子性。

## 已核实的正例/未发现回归的边界

- 手改与旧 selection 冲突时不覆盖手改：F-02 场景 B 中手改 Timeline rev2 保留（视频 Clip 1 个、起点 0、`timeline_command` 1 条），失败 selection 未写入 edit_plan/timeline 文档（日志显示 documents 只含原有项；F-01 场景 A 同样确认失败发布未留 edit_plan 半成品，事务回滚正确）。
- 旧 selection 失败不抹掉已有成功产物/原片：本次探针未做破坏性写入，且现有测试已覆盖；我未重复运行全量测试。
- 非循环音乐禁止 `timeline_end_us` 延长返回 422 `invalid_time_range`（F-06 对照）。
- 51 条命令批量请求被 422 `validation_failed` 拒绝（F-09 对照）。
- 迁移/selection 失败事务未遗留 timeline/edit_plan 文档（F-01/F-03/F-05 日志）。

## 未测项与限制（不得当作通过）

- 未调用真实 Qwen/ASR 产品 Provider（仅用本地 loopback 桩，且为测试非真实模型验收）；未检查真实音视频内容质量/字幕渲染帧/成片观感；未跑全量 pytest、`scripts/check_phase3.py`、前端类型检查/构建/E2E（分别由其他代理/主代理负责，且工作区有并行未提交修改）。
- 未评审 `server/timeline_render.py` 的完整音视频渲染实现与混音/字幕特效质量（主代理负责）；F-04 中仅使用其当前输出作为“迁移 Timeline 的渲染路径不再触发 ASR”的行为证据。
- 未复测代理 `?proxy=1` 的高并发/排队/超时/磁盘占用/崩溃残留清理，也未验证其是否满足“重任务不占 HTTP 请求/资源并发上限”的运行结构要求；未测代理并发重复转码。
- 未独立复测 1000 片段总上限/单轨 1000 上限、16 轨上限、1000 条跨轨边界；未测多进程命令竞争、`WorkspaceResponse` 多读一致性、跨用户 `/export-jobs` 重试/下载/代理权限（本次仅阅读代码；现有测试另由其他代理执行）。
- 未使用真实升级前旧 SQLite 数据库文件；F-04/F-05 的旧项目状态按基线 schema/代码形状构造（合成旧计划 fixture），旧适配器对照调用当前保留的 `core.pipeline.publish_plan(transcribe=True)`。
- 未测试 `workspace` 多读快照在并发编辑下的混合版本响应；未测试 `timeline_render` 的 renderer 并发/取消回包细节（已有测试由其他代理负责）。

## 原始命令与证据清单（均位于 `docs/evidence/DU-04/flash-experiment/`）

| 时间（UTC，日志实测） | 脚本 / 原始日志 | 命令（工作目录仓库根目录） |
| --- | --- | --- |
| 2026-12-15T13:10:34Z | `contract-probe-selection-init.py` / `contract-probe-selection-init.log` | `.\.venv\Scripts\python.exe docs\evidence\DU-04\flash-experiment\contract-probe-selection-init.py` |
| 2026-12-15T13:08:25Z | `contract-probe-asr-validation.py` / `contract-probe-asr-validation.log` | `.\.venv\Scripts\python.exe docs\evidence\DU-04\flash-experiment\contract-probe-asr-validation.py` |
| 2026-12-15T13:09:21Z | `contract-probe-legacy-subtitles.py` / `contract-probe-legacy-subtitles.log` | `.\.venv\Scripts\python.exe docs\evidence\DU-04\flash-experiment\contract-probe-legacy-subtitles.py` |
| 2026-12-15T13:09:32Z | `contract-probe-legacy-short-clip.py` / `contract-probe-legacy-short-clip.log` | `.\.venv\Scripts\python.exe docs\evidence\DU-04\flash-experiment\contract-probe-legacy-short-clip.py` |
| 2026-12-15T13:08:39Z | `contract-probe-loop-video.py` / `contract-probe-loop-video.log` | `.\.venv\Scripts\python.exe docs\evidence\DU-04\flash-experiment\contract-probe-loop-video.py` |
| 2026-12-15T13:09:45Z | `contract-probe-locked-reorder.py` / `contract-probe-locked-reorder.log` | `.\.venv\Scripts\python.exe docs\evidence\DU-04\flash-experiment\contract-probe-locked-reorder.py` |
| 2026-12-15T13:10:06Z | `contract-probe-cross-asset-link.py` / `contract-probe-cross-asset-link.log` | `.\.venv\Scripts\python.exe docs\evidence\DU-04\flash-experiment\contract-probe-cross-asset-link.py` |
| 2026-12-15T13:11:42Z | `contract-probe-limits.py` / `contract-probe-limits.log` | `.\.venv\Scripts\python.exe docs\evidence\DU-04\flash-experiment\contract-probe-limits.py` |

共同辅助脚本：`contract_probe_common.py`（仅提供 loopback `Provider`/TestClient/Worker 封装与临时 OS 目录清理，不修改产品与现有测试）。日志包含各次 `git.head`、`git.dirty_files`、`target_files_dirty`、时间与完整实测 JSON；中文消息在日志中以 JSON Unicode 转义保留，本审计正文给出解码后的消息。未提交、未 push、未创建/修改现有测试或产品文件；本审计不构成正式 R-04/HC-04 结论。
