# R031 D1 补充 01（主会话技术核对缺口纠正，先于实现冻结）

日期：2026-12-16  
状态：D1 addendum，等待/配合实现；不替代原 `contract-d1.md`/`probes/`（原文件与旧首红只读保留）。本补充在实现代码前提交，作为 R031 实现契约的一部分。

## 1. 旧 hash / 冻结 Job 的单一兼容序列化与严格验证边界

- **统一 canonical 序列化**：只存在一个边界 `TimelineService._timeline_payload(timeline)` / `_timeline_serialized(timeline)` / `_ref(revision,timeline)`；`_store`、`_store_history_snapshot`、`_ref`、`_frozen_timeline`、字幕恢复校验、export/preview/subtitle Job 冻结、history/undo/rebase 全部调用它。`Timeline.model_dump(mode="json")` 后仅当新增兼容字段处于默认值（`audio_master == {"normalization":"off"}` 且 `protected_properties == []`）时按键省略；新增非默认字段保留在末尾。已有字段顺序/值不可改；**旧 payload/旧 ref/历史行字节从不改写**。
- **严格读取**：`_load_ref` 先校验 `sha256(row.payload_json)==ref["hash"]` 且 `row.payload_hash==ref["hash"]`，再严格 `Timeline.model_validate`（`extra=forbid`、ObjectId/范围/有限数全部拒绝），最后要求 `sha256(_timeline_serialized(model))==ref["hash"]`；任一不符 500 `timeline_invalid`，不猜哈希、不降完整性。合法旧 raw 文档缺少新字段 -> 默认 off/空 -> canonical 省略后哈希与原旧 ref 精确相同。
- **冻结/收据路径**：`timeline_render._frozen_timeline`、`timeline_subtitles.request_recovery`/restore、`plans._queue_next` 的 `timeline`+`timeline_ref`、`create_export`/`PreviewService.create`、`agent` 载荷、`selection_base_matches`、undo/redo/history/recovery、preview input_digest 全部用同一 canonical `Timeline` 载荷与 `_ref`；禁止在任一调用方直接 `timeline.model_dump()` 后配旧 ref。新 Job 冻结 canonical payload+ref，旧 Job raw+ref 重算一致；旧历史/旧成片/旧字幕恢复仍可读。
- **红测先于实现**：用当前基线真实旧 raw document 与旧 export/preview/subtitle Job 输入生成固定哈希夹具，先验证新代码打开、导出、字幕恢复、undo/redo、新编辑后历史校验不丢；再验证未知字段/篡改/ObjectId 非法/哈希不符均拒绝。回滚限制不变：旧二进制仍不能读新字段（尤其 ducking/非默认 audio_master/保护列表），不修改旧行伪造兼容。

## 2. 发布时 stale 事实与 normalized 产物专用复核

- 承认既有 `ArtifactService.publish` 对 `render_input_hash` 不匹配的普通渲染/旧任务仍可发布为 `ready`/`succeeded` 但 `current=false` 的历史行为；**不修改整个 DU03–06 历史产物语义**，不把“旧 revision 一律拒发布”写成现状。
- 仅对**需要权限的 normalized preview/export**（`audio_master.normalization=="normalize"` 的本次任务）在最终文件发布前/Artifact ready + 成功 receipt **同一个 SQLite 写事务**内复核：owner/project/timeline/frozen ref hash/revision（当前 active ref 必须仍精确等于冻结 ref，若期间任何手动/Agent 编辑推进 revision 则拒绝本次采用，Job 失败 `stale_job`/`revision_conflict`）、取消位/项目 active、租约所有权/代次、本次 normalization 授权/消费匹配、视频/音频校验 hash、输出样本/包/copy 校验结果；失败时 pending/failed 清理、`store.publish` 的本次文件删除、无 ready Artifact、无成功 receipt、旧 current/旧 Artifact/下载字节不变。普通 off 路径保持既有历史行为。
- 三个真实边界推进 rev 测试：mix 阶段后、DSP 调用阶段后、最终发布事务前/期间（发布前可注入 hook）；随后恢复当前 revision 检查旧任务不能成为 current/不能留下 ready normalized 产物。pending 真实文件清理、无路径泄漏。

## 3. 单次许可、重试、缓存与并发

- 渲染级 `normalization_authorization` 绑定：`owner_id/project_id/timeline_id/timeline_ref(revision+hash)/purpose(preview|export)/audio_master/preset_id/algorithm_version/expected_samples/affected_protected_clips+digest/allow_dynamic/overrides_protected_audio/candidate_fingerprint`，由用户显式确认后创建；**授权消费与 Job 入队同一 `BEGIN IMMEDIATE`**（`jobs.create(before_create=...)`），同一输入并发/幂等重放只存在一份 Job/一次消费。
- **所有执行入口审阅**：`POST /export-jobs`、`POST /preview-jobs`、`jobs.retry`（HTTP 重试）、`plans._queue_next` 自动 `render`/`timeline_subtitles` 后续渲染、Worker `claim`/租约重试/崩溃恢复均不得复制 `allow_dynamic=true` 获得第二次执行。规则：
  - 需要 `allow_dynamic` 或 `overrides_protected_audio` 的新 Job 执行必须有**对应新的一次性授权**；已消费的授权不能通过 `retry`、`plans._queue_next`、自动 render 或重命名旧 Job 复用。通用 `jobs.retry` 对带动态/覆盖权限的 timeline_preview/timeline_export 拒绝复制权限（明确 `normalization_authorization_required`/422 或要求新授权，不复制旧 input 的 permission 标志）。
  - 同 Job 故障恢复的界限：一个 Job 只允许一个 lease/attempt 路径执行；若 Worker 在已取得 lease 后崩溃、Job 被 `recovered` 标 interrupted/failed，后续只能是**新 Job + 新授权**；不存在“同 job_id 二次动态执行”。已成功/已消费授权永久不可第二次执行；queued 尚未消费的同一 job 重放不创建第二个执行。`plans._queue_next` 若后续触发 normalize 且需要权限，必须转成需要新授权/拒绝自动执行并明确失败，不复制 `allow_dynamic`；默认 off 自动 render 保持既有行为。
  - 普通幂等返回原 Job、缓存命中返回既有 preview Artifact 不重复计算、不再消费授权；不同 purpose/旧 revision/损坏缓存重建新 Job 必须重新授权。cache 命中不消费新提交 token，响应不回显本次未被实际采用的 authorization_id（保持原 job result/旧授权不动）；只有真正新建并消费 Job 的 result/receipt 才绑定 authorization_id。
  - Job `input` 中的 permission 只能由服务端在消费授权的同一事务写入并由 `candidate_fingerprint/service` 验证；不信任客户端字段、Agent/Provider JSON 或重试复制。`normalization_authorization` 保持不可变，消费事件独立不可变。
- 未来实现须增回归：retry 旧动态 Job 拒绝/要求新授权；新授权新 Job 成功一次；幂等/缓存不额外消费；并发两请求一消费；Worker recover 后旧 Job 不能再执行动态。

## 4. 显式用户保护覆盖同意（不用户看不见就颁 token）

- 用户必须看到准确 scope 后才能确认：`POST /api/projects/{id}/normalization-authorizations/preview` 或等价只读 scope 预检（复用 `_prepare_candidate`/现有 dryrun 风格，无写入）返回当前 `expected_revision`、`timeline_ref`、`audio_master`、`affected_protected_clips`（逐 clip_id/属性列表/旧 policy digest）与 `scope_digest`（=对当前 canonical scope 的 SHA-256，非服务端猜的后置值）；UI 明确展示“归一化作用于完整最终混音，将改变以下受保护片段有效音量/属性 N 项”和单独的“允许本次动态限幅（可能最高约 30dB 衰减，非无损）”成本/技术许可说明（本地处理无付费 Provider，费用/技术许可分开）。
- `POST /normalization-authorizations` 请求必须携带 `timeline_id, expected_revision, purpose, allow_dynamic, ack_scope_digest, idempotency_key`（不再仅 allow_dynamic/purpose 让服务端推断）；服务端在同一 `BEGIN IMMEDIATE`/当前读中重新计算当前 scope 与 digest，必须精确等于 ack_scope_digest 且 revision/ref 未变，否则 409 `normalization_scope_changed`/`normalization_scope_mismatch` 或 `revision_conflict`，不写 token。extra/missing/wrong digest/旧 rev 拒绝。若 scope 为空且不需要 dynamic/override，返回 422 `normalization_authorization_unnecessary`。
- UI 可将 scope 与确认合并到一个简单对话框（打开时先预检显示后确认），不建庞大两阶段框架；服务端验证 ack 与消费授权时的 scope 仍一致。Agent 通过 `/authorizations` 对 `set_audio_master` 的编辑授权**不自动等于**渲染 dynamic/override 授权；每次 preview/export 分别按 purpose 需要新的一次性渲染授权；`NormalizationConfig.allow_dynamic` 只是内部能力门。真实付费 Provider 不调用。

## 5. 全局 scope、上限与 ducking 控制侧链保护

- `audio_master_policy` 全局冲突/授权仅允许合法目标 `clip_id == timeline.id` 且 `property == "audio_master_policy"`；`_clip` 查找/授权校验显式区分真实 Clip 与 timeline 级 scope：真实 Clip 冲突不得用 timeline.id 伪造；全局冲突不得指向任意 Clip id 或以未知 Clip 当 master；`AuthorizationRecord`/grant 验证精确匹配该 scope，digest 覆盖当前 `audio_master` 与受影响受保护音频 Clip 的 canonical policy（含 ducking）。`MAX_AUTHORIZATION_GRANTS = MAX_CLIPS * 48 = 48000` 只作为每 Clip 理论枚举上界，不声称实际对象总数/不强制生成 48000 条；单全局冲突占 1 条。手动/Agent 改 `set_audio_master`、ducking 开关、volume/gain/fade/ducking 跨表示及 remove 的既有保护不回退；旧 41/41000 测试合法更新为 48/48000 并保留精确校验。
- 侧链采用 **processed original**；因此 Agent 修改受保护 ducking 所依赖的原声控制侧链（原声 volume/muted/gain keyframe/fade，或移动/裁切/静音原声导致控制范围变化）属于影响已保护 ducking 策略承诺的范围，不能无视：在候选 diff 中显式识别受影响 music ducking 目标（不建完整依赖图/关系表），产生受保护冲突（至少 `audio_gain_policy`/相关源 Clip 既有受保护字段；需要覆盖时精确 grant 并说明受影响侧链 scope）；手工 own edit 可自行调整，Agent 须授权；增加定向用例防止“手工 ducking 已保护、Agent改原声音量/静音/裁切悄悄改变 duck 深度”。范围以当前 Timeline 的 original 轨与 music ducking 为有界集合，不做通用依赖图。
- Registry/cache 版本继续 `du07.1` + normalization `preset_id/algorithm_version` 写入 CONFIG/input digest/authorization scope/receipt；P002 不重复。Effect 每 Clip 最多 4 的现有上限保持（volume+fade_in+fade_out+ducking 正好 4 合法，不扩大/不无限）。ducking 双方 1s 保护尾、release 可到 2000ms 的极端参数必须产品路径实测精确样本/尾音（不能只靠默认 250ms 探测）；无 original/mute/silent 都不 duck；能量检测而非语义识别在 UI/报告明确。

## 6. 实现顺序/证据/不变量

1. 先写本补充并提交；随后新增基线真实旧 raw 文档/旧 Job 红测（兼容层先红）及必要的权限/旧哈希/保护/样本回归，再按：canonical/兼容与 Schema/Registry/命令保护 → ducking 真实 FFmpeg → final mix normalize_audio 不可变 pair/AAC copy/最终容器严格校验 → 授权 scope ack/消费/retry/receipt/发布 fence → 最小 GUI/真实 preview/export → 全边界/回归/OpenAPI/docs/证据。
2. 不变量：DSP 两模块与 4 正式 DSP tests 字节保持 `163a503`；R030 严格 240000/204800、连续 PTS、priming/discard、不退回 1024/公共前缀容差、无 239 延迟、preview/final 全长一致；normalize off 保持 R030 路径；silence bypass 明确 `target_met=false` warning 不假 -16；linear 不可行 0 动态且明确请求；dynamic ≤6 轮/显著衰减风险可见；-16±0.5 AAC/TP≤-1、PCM±0.3/TP≤-1.4 不降；失败/取消/未达/资源耗尽不降级发布原音频。全部首红/设置失败唯一名保留，不覆盖原 probes/D1，媒体 ignored runtime 只提交 hash 清单。
3. 最终证据放 `docs/evidence/DU-07/r031-20261216/implementation/`（或唯一名），冻结产品/tests SHA 和证据 HEAD，交独立 Reviewer；不自签 R031/AT031/整个 DU07/HC，不自动 DU08；真实 Qwen/ASR/听感/服务器/POSIX/UNC/2h/全播放器未验如实登记。
