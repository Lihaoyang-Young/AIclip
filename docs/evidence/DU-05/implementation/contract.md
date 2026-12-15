# DU-05 D1 契约与数据流（Developer 实现基线）

状态：D-05-1 契约（实现随附，后续若调整以代码/OpenAPI 与该文件同步为准）。
工作区：`feat/phase3-du05`，进入 HEAD `b136614e26bdeb34cef17e5ba4b14fe5a8ea45a4`，产品基线 `ad24d2f`（DU-04 独立 R2 技术通过）。HC-04 保持延期、未执行、未通过；R-05/HC-05 未执行。

## 1. 范围

本 DU 只实现 P3-R020～R025 与 G-01～G-08 所需内容：

- GUI 与 Agent 共用 `TimelineService` 同一命令校验/候选执行/事务提交路径与同一正式 Timeline IR；Agent 只输出 allowlist 编辑命令，不接受任意 Python/文件/FFmpeg/工具名。
- Agent 任务持久化 Job（`agent_edit`）：模型调用在任何数据库写事务之外；一次完整任务的全部命令在最后一个短 `BEGIN IMMEDIATE` 中候选执行、整批 CAS 提交；任一命令失败整批不写；成功批次只产生一个可一次撤销的事务。
- GUI/Agent 的编辑都进入同一 undo/redo 栈；undo/redo 本身也是命令（`undo`/`redo`），生成新 revision + 新快照，不覆盖历史 revision；新编辑清空 redo 栈并保留可查历史记录。
- 所有编辑带 `expected_revision` CAS；409 返回 `current_revision` 与可理解信息；前端保存失败/409 保留本地草稿；刷新重开恢复服务器已提交 revision。
- 手动编辑按对象+属性路径自动保护实际改变的字段（`protected_properties`）；Agent 修改受保护属性必须持有服务端创建并核验的逐字段授权。
- 授权记录绑定 owner_id、project_id、timeline_id、base revision、clip_id、property、old_digest、new_digest、candidate_fingerprint、job_id；在同一个提交事务中创建并消费一次；任何 revision 推进（手动/Agent/undo/redo）使旧提案与旧授权失效。
- 上下文 `AgentContext` 含项目、真实阶段、Timeline revision、播放位置、选中 clip/track、可选区间与显式引用；服务端按权限/归属/revision 重读并拒绝陈旧/失效引用；前端芯片可见：项目/阶段/Timeline revision 为服务端重读的必需基线芯片，选中 clip/track/playhead/显式引用为可移除芯片，移除后不再进入请求/provider prompt；Agent 运行期间不冻结手动编辑，迟到提交返回 409 且不覆盖。
- 不扩展效果、转场、关键帧、多层、变速、生成等后续 DU 范围；复用 DU-03 三协作模式/Authorization/Workspace 迁移与 DU-04 全部手动命令、真实 FFmpeg 渲染、代理、旧成片与权限行为。

不改共享 SQLite schema（保持 schema v2；DU-02/03 迁移与 checksum 回归不变）。DU-05 的授权与事务收据使用既有 `project_documents`（新 kind：`authorization`、`authorization_consumption`、`authorization_command`；`timeline_command` 扩展 payload），历史栈保存于项目 `state_json` 的 `timeline_undo_stack`/`timeline_redo_stack`，Agent 任务使用既有 `jobs`（type=`agent_edit`）。这是 DU-04 已验证的“版本化 JSON 文档 + 短事务”路线的延续。

## 2. 实际 API

所有新写接口要求登录会话 + CSRF 双提交 + 同源校验；owner/actor 由服务端会话或 Job 派生，请求 Schema `extra="forbid"`，提交 `actor` 字段会 422，不能伪造 `agent` 身份。

| 方法与路径 | 请求模型（有效字段） | 响应/状态 | 说明 |
| --- | --- | --- | --- |
| `POST /api/projects/{project_id}/commands` | 既有 `TimelineCommandRequest` + 可选 `context: AgentContext`、可选 `authorization_refs: []`；`commands` 新增 `{"type":"undo"}`、`{"type":"redo"}` | 200 `TimelineCommandResponse`（含可选 `history`） | GUI 手动命令统一入口；manual origin=服务端 `user:{user_id}`。`authorization_refs` 在手动画编辑中必须为空。undo/redo 必须单独成批。 |
| `GET /api/projects/{project_id}/timeline` | — | 200 `TimelineEnvelope`（新增可选 `history`） | 首次读取仍按 DU-04 原子初始化/旧计划迁移。 |
| `GET /api/projects/{project_id}/timeline/history` | — | 200 `TimelineHistoryResponse` | 当前 undo/redo 栈与最近事务记录（按 revision）。 |
| `POST /api/projects/{project_id}/agent-tasks` | `AgentTaskCreateRequest {instruction, context, expected_revision(project), idempotency_key}` | 202/200 `JobCreateResponse` | 校验上下文与 owner/project/stage/timeline/revision/选中对象；创建或幂等重放 `agent_edit` Job；不持有模型调用事务锁。 |
| `POST /api/projects/{project_id}/authorizations` | `AuthorizationCreateRequest {timeline_id, expected_revision, job_id, grants:[{clip_id, property}], idempotency_key}` | 201/200 `AuthorizationResponse` | 针对 `waiting_approval` 的 Agent 提案逐字段批准；同一事务内校验提案指纹/revision/冲突字段、创建并消费授权、整批提交、Job succeeded；幂等重放同响应。 |
| `GET /api/projects/{project_id}/authorizations` | — | 200 `AuthorizationListResponse` | 审计视图：绑定字段、摘要、消费时间/revision、状态（consumed/invalidated/active）。 |
| `GET/POST/DELETE .../jobs/{job_id}/cancel|retry` | 既有 | 既有 | Agent Job 复用持久 Job 取消/重试/恢复；重试冻结原输入并再次 CAS，不自动重放无限请求。 |

`TimelineCommandRequest` 命令联合（GUI/Agent 共用校验）：
`add_clip`、`trim_clip`、`move_clip`、`reorder_clip`、`delete_clip`、`replace_clip`、`subtitle`、`set_audio`、`undo`、`redo`。
Agent 提案允许子集仅前 8 种编辑命令（不含 undo/redo），字段与 GUI 命令模型完全相同；proposal Schema 额外 forbid，未知工具/代码/文件/FFmpeg 字段一律拒绝并使任务失败（不落任何 Timeline 写）。

### 2.1 有效/无效 Schema 样例

有效 Agent 任务请求：
```json
{
  "instruction": "把选中的片段缩短到 0.5 秒",
  "expected_revision": 4,
  "idempotency_key": "agent-task-001",
  "context": {
    "project_id": "8d3f...",
    "active_stage": "editing",
    "timeline_revision": 3,
    "playhead_us": 32000000,
    "selected_clip_ids": ["clip-abc"],
    "selected_track_id": "video-v1"
  }
}
```
无效样例（均 422/409，不写 Timeline）：`context.project_id` 与路径不一致；`active_stage` 非当前真实阶段（409 `context_stale`）；`timeline_revision` 不等于当前（409 `context_stale`/`revision_conflict`）；`selected_clip_ids` 含已删除/不存在 ID（409 `context_stale`，要求重选）；非整数/布尔/负 `playhead_us`；额外字段 `context.region`/`actor`/`owner_id`；空 `instruction`；客户端提交 `actor:"agent"`。

有效授权批准请求：
```json
{
  "timeline_id": "timeline-...",
  "expected_revision": 4,
  "job_id": "jobhex...",
  "idempotency_key": "approve-001",
  "grants": [{"clip_id": "clip-audio", "property": "volume"}]
}
```
无效：`grants` 为空/重复；`property` 不在 `asset_id|source_in|source_out|timeline_start|duration_us|volume|muted|text`；请求字段多于/少于提案冲突集合（422 `authorization_scope_mismatch`）；`expected_revision` 落后（409 `revision_conflict`/`proposal_stale`）；提案 Job 非 `waiting_approval` 或属于他人/项目（404/409）；同一幂等键不同请求体（409 `idempotency_conflict`）。

有效 undo 命令：`{"type":"undo"}` 单独提交。无效：`[{"type":"undo"},{"type":"set_audio",...}]`（422 `undo_exclusive`）；无历史栈时 undo/redo（409 `nothing_to_undo`/`nothing_to_redo`）；陈旧 `expected_revision`（409 `revision_conflict`）。

Agent 提案模型输出（provider 响应内容，服务端不信任）：
```json
{"summary":"缩短选中片段", "commands":[{"type":"trim_clip","clip_id":"clip-abc","source_in":0,"source_out":500000}]}
```
无效输出：非 JSON/代码块外内容、额外键（如 `tool`/`code`/`ffmpeg`/`file`）、未知命令类型、字段类型/范围非法、引用非当前项目 Asset/不存在 clip、超出上下文已选范围、候选结果重叠/越界→任务失败（`invalid_agent_response`/`agent_invalid_edit`/`outside_selected_scope`），无部分写入。

## 3. 数据流与事务边界

1. **手动命令**：HTTP 会话/CSRF/同源 → `TimelineService.execute` → `BEGIN IMMEDIATE`：项目/owner 重读 → 幂等收据命中直接返回 → active timeline 与 `expected_revision` CAS → 上下文（若传）校验 → 候选快照逐条执行同一 `_apply` → 全量 `Timeline.model_validate`+`validate` → 手动差异保护（仅实际改变字段加入 `protected_properties`）→ 新 revision 快照 + `timeline_command` 收据 + undo 栈追加/redo 清空 + 项目 active ref/CAS/项目 revision+1 → COMMIT。任何一步失败 rollback，不写部分快照/收据/项目状态。
2. **Agent 任务**：`POST /agent-tasks` 短事务创建 `agent_edit` Job（冻结 context、instruction、base timeline ref/revision、模型 Settings）。Worker `claim` 短事务后释放写锁 → HTTP 调 Settings 现有 Qwen 兼容接口（一次；失败/超时记录 Job 事件并失败，不吞错、不无限重试）→ 严格解析/范围校验/只读候选 dry-run → 若触及受保护属性：Job `waiting_approval`，result 给出候选 commands、candidate_fingerprint 与逐字段 conflicts（clip_id/property/old_value/new_value/old_digest/new_digest），不写 Timeline；否则进入单次 `BEGIN IMMEDIATE`：确认 Job 仍 running/未取消/lease fencing → CAS 复核 base revision → 同一候选校验提交（origin=agent，actor=`agent:job:{job_id}`）→ 写新快照/收据/undo 栈、清旧待批准提案、Job succeeded+结果原子写入 → COMMIT。期间若发生手动编辑，则 CAS 失败 409 `revision_conflict`，Job failed 记录冲突且不覆盖。
3. **受保护属性批准**：在同一个 `BEGIN IMMEDIATE` 中重读 Job 提案（status waiting_approval）、Timeline revision 与候选指纹 → 校验 grants 与冲突字段精确匹配 → 写 `authorization` 记录（绑定全部字段）→ 调用同一 Agent 提交路径核验授权并写 `authorization_consumption`（单次消费）→ 提交新 revision/收据/undo 栈 → Job succeeded、写 `authorization_command` 幂等收据 → COMMIT。失败全部回滚（不留下 active 授权或半提交）。
4. **Undo/Redo**：同一 `/commands` 事务内读取持久 undo/redo 栈 → 加载目标不可变 Timeline 快照内容 → 以 `current_revision+1` 写新快照（不复用旧 revision、不删除历史）→ 写 `timeline_command` 收据 → 栈迁移与项目状态 CAS。undo/redo 与手动/Agent 编辑一样使旧待批准提案失效，旧授权因 base_revision 不等于当前 revision 永久失效。
5. **历史持久化**：undo/redo 栈与 `active_timeline_ref` 在项目状态同一事务更新；重启后从 SQLite 恢复栈与已提交 revision。

### 3.1 属性保护与等价性

- 可保护字段集合：`asset_id, source_in, source_out, timeline_start, duration_us, volume, muted, text`。普通音画 Clip 的 `duration_us` 由源区间派生，裁切源区间时只保护源区间/timeline 字段，不重复保护派生时长；只有输出长度单独被改（如循环音乐尾部 `timeline_end_us`）才保护 `duration_us`。
- 手动编辑（GUI）：对候选前后同 ID clip 做字段差异，仅将实际改变字段并集写入该 clip 的 `protected_properties`；`add_clip` 新对象不自动把所有初始字段标为保护（避免 GUI 加入的片段无法被 Agent 裁切）；手动新增字幕保留既有默认保护；Agent 创建的新对象不自动受保护。
- Agent 编辑：不增加保护；比较前后：对已存在 clip 的每个 `protected_properties` 字段若值变化，或 clip 被删除（old_value→`{"removed": true}` 哨兵），必须存在匹配 owner/project/timeline/base_revision/clip_id/property/old_digest/new_digest/candidate_fingerprint/job_id 且未消费的授权；否则 409 `property_protected`（details列出冲突字段与摘要），整批不提交。授权多列/少列/跨对象字段/跨 revision 均拒绝。
- 摘要：`old_digest`/`new_digest = sha256(canonical_json({"value": value}))`，候选指纹 = `sha256(canonical_json({timeline_id, base_revision, job_id, commands}))`。
- GUI 与 Agent 同命令等价性：服务端同一命令模型/`_apply`/全量 validate；等价比较忽略 actor 派生元数据、revision/id 与 `protected_properties` 保护来源标记。Agent 上下文有 `selected_clip_ids` 时，所有显式目标 clip 必须属于该集合（联动副作用除外），禁止无提示改未选中片段。

## 4. 权限、安全与回滚

- 所有项目/Job/授权/Timeline 查询同时校验 `project_id+owner_id`；他人或未知 ID 统一 404，不泄露存在性。写操作要求 CSRF 与会话绑定；跨源 403。
- 请求不接受任意 `actor`/`owner_id`：TimelineCommandRequest/AgentTaskCreateRequest/AuthorizationCreateRequest extra=forbid；actor 由服务端派生：手动/undo/redo=`user:{owner_id}`，Agent=`agent:job:{job_id}`，收据/历史返回派生值。
- Provider URL 校验沿用 Settings 规则：仅 https DashScope 域名，或显式 `AICLIP_PROVIDER_ALLOW_LOOPBACK=1` 的 http loopback；不读取 `.env`/旧 Key；未配置 Key 时 Agent Job 明确失败 `provider_not_configured`，不伪成功。
- 回滚边界：候选执行/保护检查/授权校验/收据/Job 状态/项目状态任一失败整事务回滚；文件/FFmpeg 渲染仍由既有 `ArtifactService` 独立临时发布与失败保留上次成功成片。原片与历史 Timeline 快照只增不改。
- Rollback/迁移：不新增 DDL；回滚产品代码不破坏 DU-02～04 数据（新增文档 kind 与 state 字段为可加性）。

## 5. 未决项与外部阻塞

- 本次没有新的付费 Qwen/ASR Key/预算授权；不读取旧 `.env`/Key。正式真实 Qwen 模型验收在本环境若缺实际 Provider 配置，登记为阻塞（用隔离 loopback Provider 验证真实 HTTP/任务/失败/调用计数与事务，不冒充正式模型验收）。
- 升级兼容边界：DU-05 之前由 DU-04 产生的 `timeline_command` 收据/快照保持可查且不可变，但不回填 undo 栈；从 DU-05 新提交（manual/agent）开始可撤销重做。授权文档为不可变 grant，`authorization_consumption` 为唯一消费事件账本，API 审计状态由二者派生。
- 后续 DU 能力（效果/关键帧/多层/变速/生成逐次授权/锁定/分支/显式组合引用/画面区域等）保持未实现，不扩范围；`explicit_references` 仅做归属/存在性校验与上下文透传，不宣称 R053 完整。
- 真实部署/公网、push、PR、合并、DU-09 工作区不在本次授权内。
