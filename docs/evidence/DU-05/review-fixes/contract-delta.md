# DU-05 R1 修复契约增量（DU05-R1-E1/E2/E5/E6/E7/E8）

基线产品：`6e3ce798428e98f940290dae17788734533440c4`；正式 R1 报告：[docs/evidence/DU-05/review-r1-resumed/review.md](../review-r1-resumed/review.md)（R1 不通过，保留原样）。本文件只描述修复分支对契约的增量，不把 R1 改为通过；R2 由独立 Reviewer 对新固定 SHA 执行。

## DU05-R1-E1：Agent任务项目版本CAS与幂等优先

- `POST /api/projects/{id}/agent-tasks`顺序：归属/active项目校验 → 以`(project_id,owner_id,type='agent_edit',idempotency_key)`查重：同键同`request_payload`返回原Job（200，`created=false`，即使后续项目revision已变化）；同键不同体409 `idempotency_conflict` → 对**新请求**要求`expected_revision == 当前project_revision`，否则409 `revision_conflict`并带`current_revision=project_revision`（旧/未来/并发均拒绝，不创建Job、不调用Provider） → 校验上下文/Timeline → `jobs.create`在同一写事务用`expected_revision`再次CAS。项目revision与`context.timeline_revision`严格分离，各自校验。
- 有效样例：project r4，`expected_revision=4` → 202；同键同体重放（即使项目已改名到r5）→200原Job。
- 无效样例：project r5，新键`expected_revision=4`或`999999` →409 `revision_conflict` `current_revision=5`，无新Job；同键不同`instruction`/context →409 `idempotency_conflict`。
- 前端：`AgentAssistant`接受WorkspacePage最新`project.project_revision`（`projectRevision` prop）填入expected_revision；409时刷新工作区并显示可见错误；重试Job使用同一最新项目revision。

## DU05-R1-E2：循环音乐独立输出时长保护

- 手动差异：普通（非`loop`）Clip的`duration_us`由源区间/播放速率派生，源区间变化时不重复写入保护；循环音乐Clip（`loop=true`）的`duration_us`是独立输出长度，只要前后值改变就自动保护，即使同命令/同批也修改`source_in/source_out`。Agent修改loop `timeline_end_us`且`duration_us`受保护时进入`waiting_approval`，冲突列出`duration_us`旧/新值与摘要，未批准不写Timeline；逐字段`duration_us`授权后提交一次、可单步undo、幂等重放不二次消费。
- 手动同批两命令 `trim_clip(source_in/source_out)` + `trim_clip(timeline_end_us)` 与单命令同时给参数两种有效样例均得到`protected_properties=["duration_us","source_in","source_out"]`。
- 普通非loop手动裁切后`protected_properties`不含`duration_us`（避免Agent后续合法裁切被冗余时长授权拦截）。

## DU05-R1-E5：待批准状态原子化与失效

- Agent受保护冲突路径：`AgentService.run_task`在dry-run后进入单个`BEGIN IMMEDIATE`，复核Job `status='running'`、`lease_owner/lease_generation`、`cancel_requested==0`、项目active、`active_timeline_ref`仍等于任务冻结ref且Timeline id/revision仍为提案base revision后才写`waiting_approval`结果（`result.status=approval_required`、`base_revision`、`conflicts`、`candidate_fingerprint`）与Job事件，Worker不再事后`wait_approval`覆盖。
- 若dry-run后Timeline被推进（手动/Agent/undo/redo/字幕恢复）：该原子事务把Job置`cancelled`、`error_code=proposal_stale`、`result_json=NULL`、`cancel_requested=1`并记录`invalidated`事件，不产生过期`waiting_approval`；批准接口对旧revision返回409 `revision_conflict`/`proposal_stale`。
- 取消/lease丢失：事务内抛出`JobCancelled`/`LeaseLost`，不写待批准/结果；已处于`waiting_approval`的提案在任何后续revision推进时由`_invalidate_waiting_proposals`同事务置`cancelled/proposal_stale`并清空结果。授权故障注入整事务回滚后仍可重试201并只消费1次。

## DU05-R1-E6：旧字幕恢复的历史rebase契约

- 恢复Job仍校验开剪批准、冻结Timeline ref、active ref/输入hash/Job幂等与lease/取消fencing；同事务计算新Timeline revision，写恢复快照与`timeline_command`收据（`kind="recovery"`、`origin="system"`、`actor_id="agent:job:{job_id}"`、`expected_revision=恢复前revision`、`new_revision=恢复后revision`、`before_ref/after_ref`、`job_id`、`summary`），供`GET /timeline/history.transactions`审计。
- **rebase策略**：恢复不是用户undo步，不加入undo/redo栈；同一事务内将当前保留的`timeline_undo_stack`与`timeline_redo_stack`每个entry的`before_ref`/`after_ref`快照副本合并本次新增的ASR字幕Clip及恢复元数据（`legacy_subtitles_pending=false`、`legacy_subtitle_input_hash`、`legacy_subtitle_revision`、`asr_subtitles_imported`、`warnings`），存为不可变`timeline_history`文档快照并把栈引用改指向之。`_load_ref`显式接受`kind="timeline_history"`（历史快照不作为Timeline revision，不改变revision编号/旧快照）。
- 效果契约：恢复后一次undo撤销最近的手动/Agent事务（不跨越恢复），回放该事务自身的before/after语义并**保留已恢复字幕与`legacy_subtitles_pending=false`**；redo同样保留字幕；恢复后导出不再409 `legacy_subtitles_pending`；后续新用户编辑清空redo并保留字幕；重启/刷新后历史有效。恢复本身不可undo（避免重新进入pending/重复ASR）；历史receipt保留可查。DU-04旧receipt不回填；DU-05运行期恢复必须写收据并rebase。
- 有效场景样例：legacy r1 pending → manual volume r2 → 显式恢复字幕 r3（pending=false、1字幕）→ undo r4（音量1.0、字幕1、pending=false、export 202）→ redo r5（音量0.5、字幕1）→ undo r6 + 新manual edit r7（redo清空、字幕1保留）。混合manual+Agent+等待批准提案场景中恢复r4使等待提案`cancelled/proposal_stale`且`result=null`；undo Agent/undo manual/redo manual/redo Agent每一步保留字幕。

## DU05-R1-E7：工作区单快照一致读与前端终态同步防护

- `Database.read_snapshot()`打开独立连接执行显式`BEGIN DEFERRED`，首次SELECT固定WAL读快照，退出rollback关闭；`server/workspace.py::WorkspaceReader`在同一连接/事务读取项目、state、active Timeline快照、assets、jobs、artifacts和plan文档，替换原多次独立连接读取。响应要么全旧（旧timeline/ref+旧project_revision+queued/running Job），要么全新（新timeline/ref+新project_revision+succeeded Job且`result.new_revision`吻合），绝不混搭；不再写库、不改变既有权限/404/错误契约。
- 前端`workspaceTimelineMismatch`：若任意`agent_edit`终态`result.status="applied"`且`result.new_revision > timeline.revision`，或`timeline_ref.revision != timeline.revision`，视为不一致快照：`applyWorkspaceResponse`拒绝应用；加载/刷新路径显示可见错误“检测到工作区快照未同步到最新Agent结果…已拒绝陈旧快照并立即重新同步”，并触发有界即时重同步（自动最多3次，保留错误/重试按钮；手工重试可继续）；较旧project/timeline轮询仍按既有fencing忽略，不误报。终态Job与Timeline同一快照后才应用并清错。

## DU05-R1-E8：逐字段授权上限与受支持全集

- 常量：`MAX_AUTHORIZATION_GRANTS = MAX_CLIPS(1000) × len(PROTECTED_PROPERTIES)(8) = 8000`（`server/timeline_models.py`）。
- `AuthorizationCreateRequest.grants`：`min_length=1, max_length=8000`，OpenAPI `maxItems=8000`，描述说明覆盖受支持Agent提案（max50命令、Timeline max1000 Clip、联动/多属性/reorder/delete等）的最大逐字段冲突全集；8000项合法Schema样例可接受；8001项在模型校验为ValidationError，HTTP端点在`/authorizations`上把该maxItems超限映射为413 `authorization_limit`（`details.max_grants=8000`，不执行任何授权），不是含混的待批准或半提交。Agent运行期若冲突数超过该上限则在写`waiting_approval`前以413 `authorization_limit`明确拒绝，不进入无解待批（防御契约；正常IR上限内不可达）。
- exact scope不放宽：缺失任一字段409 `authorization_scope_mismatch`；重复字段422 `validation_failed`；多列字段/错对象409 `authorization_scope_mismatch`；错Timeline revision409 `revision_conflict`；逐字段旧/新摘要/candidate fingerprint/owner/项目/Job绑定与单次消费不变。21冲突、多属性（音量+静音+源入点/出点）及联动兄弟Clip字段全集均可一次批准、一次undo/redo；Agent commands上限保持50不削减。
- 同步：`contracts/openapi.json`（26 paths，maxItems 8000、history kind含recovery）、`web/src/api/generated.ts`、前端客户端校验允许`recovery` kind、AgentAssistant 21字段勾选提交测试。

## 兼容/回滚

- 共享SQLite schema仍v2，无DDL；新增`project_documents.kind='timeline_history'`仅DU-05新运行产生，旧数据库可直接读取；已有Timeline快照/收据/Artifact不变。未更改产品主模型Settings（仍`qwen3.8-omni-flash`），未读旧Key/` .env`，无新付费Provider调用；正式真实模型验收仍阻塞，HC-05延期未通过，R2待独立Reviewer。
