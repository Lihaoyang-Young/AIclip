# DU-11 独立 Reviewer 记录

状态：**FAIL / 退回修复（R-11-1）**。Reviewer 使用独立上下文、独立 worktree 和独立数据目录，不是 Developer 总结签字。未执行修复，故 R-11-2 不适用且未签。

## 固定范围与已读材料

- 基线：`e61e4481f7ad60d029c9b9abdb65c8c3461e7f23`；目标：`c71f46c4e312006ce648e78a50b97250aa168361`。
- 独立 worktree：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du11-review-20261218`；分支：`review/phase3-du11-20261218`。
- 进入时目标存在、路径/分支不存在；从固定目标创建。基线是目标与 e61e448 的 merge-base。审查开始时本地 `main` 已指向其他提交，本审查没有追随或修改它，也没有改远端。
- Developer 工作树进入时的已有证据 dirty/未跟踪文件只读观察，未覆盖或修改。未 push、建 PR、merge、部署，未调用真实/付费 Provider/ASR。
- 已读：`AGENTS.md`、`PROJECT_PLAN`、ROADMAP 当前段、`tasks/DU-11.md`、PRD R043–R049、ACCEPTANCE AT043–049 与 G-01–G-08、ARCHITECTURE C06/C07/C09 和 DU11 实际接入、PR27/28 handoff、Developer contract/summary/commands/failures/provider-capability、first-red/implementation-first-red/API 原始日志、固定目标中的全仓日志和媒体清单。
- 已审查 e61e448→c71f46c 的完整 63 文件 name-status/stat 和按模块非生成 diff。`contracts/openapi.json` 用基线/目标语义比较，`web/src/api/generated.ts` 用实际再生成无 diff 审计，package-lock 核对为仅版本字符串变化；没有把生成文本行数当作语义审查。

## 亲自复测

实际命令和原始输出逐条见 [commands.log](commands.log)。核心结果：

1. DU11 后端：12/12 通过；受影响后端合集：67/67 通过（含DU11，不重复累计）。
2. Web：23 files / 137 tests、typecheck、生产 build 全通过。
3. 官方 DU11 Playwright：1/1 通过；真实 Vite/Uvicorn/Worker/Chromium/FFmpeg，Provider 仅为 loopback；16611/18611/19611 专用且每次结束均无监听。
4. Reviewer 后端探针：5 passed / 6 failed；Provider 离线 URL/大小边界另为 8/8 通过。
5. Reviewer 最终 Playwright 探针：1 failed。操作完全离开 busy 后，实测 UI=`正在插入`、持久请求=`adopting`、素材库=`0`、API Asset=`1`；刷新后素材库=`1`。
6. Developer 和 Reviewer 的 MP4 都经 FFprobe、完整解码、hash 和抽帧检查；截图实际打开。详细值见 [summary](summary.md) 与 [media-manifest](media-manifest.json)。

## 发现总表

| 发现ID | 严重度 | 文件/位置 | 影响需求/用例 | 修复commit | 复查结果 |
| --- | --- | --- | --- | --- | --- |
| DU11-R1-01 | High | `server/generation.py:599-608,651-660,682-693,749-758` | R044/R046/R049；AT044/046/049；C07 | 未修复 | 未复查 |
| DU11-R1-02 | High | `server/generation.py:417-447,576-585,614-629` | R044/R049；AT044/049；C06/C07/C09 | 未修复 | 未复查 |
| DU11-R1-03 | High | `server/generation.py:510-585`；`server/worker.py:129-146` | R049；AT049；C07 | 未修复 | 未复查 |
| DU11-R1-04 | Medium | `server/generation.py:470-508,905-942`；`server/assets.py:136-224` | R046/R047/R049；AT046/047/049；G-04 | 未修复 | 未复查 |
| DU11-R1-05 | Medium | `web/src/components/AssetPanel.tsx:68-99`；`WorkspacePage.tsx:262-319,482-489`；`GenerationPanel.tsx:218-230` | R047；AT047；G-02 | 未修复 | 未复查 |

## DU11-R1-01 High：操作收据用旧 payload 覆盖已更新请求，舍弃后仍可插入

### 位置与根因

`_update_request()` 已经把新 request 写入数据库，但 cancel/discard 随后调用 `_record_action()`；后者从同一个旧 `sqlite.Row` 再读 `payload_json`，加收据后整包保存，因此把旧 request 写回。adopt 最后也在 `_update_request(status="adopted")` 后从旧 row 读取 payload 并保存 `adopt_response`，把状态恢复为 `adopting`，同时丢掉刚写的 `adopted_clip_ids`。

### 独立复现与实际值

执行 `review_probes.py`，原始输出见 `review-probes-final.log`：

- `test_successful_adopt_is_persisted_not_just_returned`： adopt HTTP 200，响应 request=`adopted`；随后真实 GET request=`adopting`、`adopted_clip_ids=[]`。最终 Chromium 也一直显示“正在插入/重试采用”，并因 `active` 包含 adopting 而持续轮询。
- `test_discard_is_persisted_and_blocks_later_adopt`：discard HTTP 200，响应=`discarded`；随后 GET=`ready_for_review`。继续点击仍存在的候选采用，实际 HTTP 200，Timeline 新增一组视频+联动原声 Clip（共2个关联Clip，不是两个视频副本）。
- `test_queued_cancel_is_persisted_not_just_returned`：cancel 响应=`cancelled`、Job=`cancelled`；随后 request GET=`queued`。

现有 Developer 测试主要检查操作响应或重放响应，未在操作后重新 GET 持久状态，因此全绿没有覆盖此问题。

### 影响

核心“预览→采用/舍弃→状态机”失真；舍弃不再可靠，成功后仍展示重试，取消请求与 Job 分叉。AT046 不能通过，AT044/049 的取消语义也受影响。虽然采用后的 Clip 可撤销/导出、既有丢失响应重试未重复插入，但这些局部通过不消除状态破坏。

### 最小修复方向与复查

同一事务内只基于最新 payload 写一次，或在每次后续保存前显式以 `_update_request()` 返回的最新 request 替换 payload 中的 request；不得继续从旧 `sqlite.Row` 获取未更新的 `payload_json`。保持授权、action receipt 和 Timeline 派生幂等键不变。

新增正常 adopt/discard/queued-cancel 后 fresh GET、舍弃后 adopt 必须409且零Clip、浏览器 busy 完成后 `adopted` 且不再轮询/无重试按钮的回归；再跑丢失响应重试和 undo/export。复查结果：未修复、未运行。

## DU11-R1-02 High：关闭新生成会把已提交任务的对账变成 failed

### 位置与根因

`_load_for_worker()` 不区分首次付费 submit 与免费的 `generation_reconcile` query，一律先 `_require_policy()`。关总开关后 reconcile Worker 因而得到 `generation_disabled`；`run_generation()` 又把该码写为 request=`failed`。请求级 `reconcile()` 只接受 `reconcile_required`，导致后续同一路径409，UI也不再显示原任务对账按钮。

### 复现与实际值

1. fake Provider submit 一次成功并取得原 task id；首次 query 返回 `generation_query_unknown`，request=`reconcile_required`。
2. 关闭总开关，清掉 query 故障，调用请求级 reconcile；HTTP 202。
3. 执行 Worker。

实际：request=`failed/generation_disabled`，reconcile Job=`failed/generation_disabled`，`submit_calls=1/query_calls=1`。第二次 query 根本没有发生，既没有取到已经成功可用的原结果，也把“需要对账”改成普通失败。详见 `review-probes-final.log::OFF_RECONCILE`。

### 影响

关闭新生成反而使未知结果/费用的原任务无法正常对账，违反“只阻止新提交”和 AT049 的恢复目标。用户可能只能在 Provider 控制台手工查找，产品内恢复链中断。

### 最小修复方向与复查

仅在即将首次 submit 的 generation Job 上强制最新总开关/用途；`generation_reconcile` 必须只读原 `provider_task_id`，即使开关关闭也可查询，绝不重新 submit。对账异常继续保持 `reconcile_required`，不要改成不可对账的 failed。

复查需覆盖关闭后 query 成功、仍超时、原 FAILED/CANCELED、用途被移除四种情况，并始终断言 submit=1、task id不变。复查结果：未修复、未运行。

## DU11-R1-03 High：Provider 查询途中取消造成 Job/request 分叉

### 位置与根因

`_run_generation()` 在阻塞 `provider.query()` 返回 SUCCEEDED 后，没有先检查取消就进入 `_save_candidate()`。候选发布完成后，Worker 在 handler 之外执行 `context.check()`；该 `JobCancelled` 不再经过 `GenerationService.run_generation()` 的对账补偿，Worker 仅把 Job 标为 cancelled。

### 复现与实际值

独立 `BlockingProvider` 在 query 内等待；主线程确认已进入 query 后调用请求级 cancel，响应 request=`cancelling`；再释放一个合法 SUCCEEDED 结果。

实际：候选 Asset 被发布，request=`ready_for_review`、`error_code=None`，但 Job=`cancelled/cancelled`。见 `review-probes-final.log::INFLIGHT_CANCEL`。

### 影响

同一生成请求同时呈现“任务已取消”和“候选待评估”，违反架构中“取消已提交请求只进入 reconcile_required”的约束；费用/远端状态与本地意图无法由统一状态判断。

### 最小修复方向与复查

把取消检查纳入 Provider I/O 返回后的候选发布边界，并处理 Worker handler 返回后的晚到取消，保证 Job 与 request 原子一致或都进入可由原 task id 恢复的对账状态。若候选已不可逆发布，也必须保存 candidate 指针并让后续对账能确定地转为待评估，不能返回现状而不更新。

用同一事件控制探针覆盖 query 返回前、下载中、Asset提交后、request更新后、Worker complete前的取消；每种都检查 Job/request/candidate/usage/task id 和 submit=1。复查结果：未修复、未运行。

## DU11-R1-04 Medium：候选发布崩溃后对账重复登记 Asset

### 位置与根因

`register_generated()` 使用随机 asset id，且生成 Asset 没有 request/task 级幂等键。`_save_candidate()` 在 Asset+project asset_refs 已提交后，才另一事务写 request.candidate_asset_id。两事务之间崩溃会留下真实候选，但 request 不知道它；恢复后 reconcile 仅看 request.candidate_asset_id，重新下载并创建第二个 Asset。

### 复现与实际值

独立 monkeypatch 仅在原 `register_generated()` 正常提交后抛出模拟进程故障，然后恢复原实现并执行 Worker recovery 和请求级 reconcile。

实际：崩溃后已有1个 generated Asset，request=`reconcile_required`且 candidate=null；对账后2个不同 Asset，request=`ready_for_review`并指向后者。`submit_calls=1`，没有第二次付费 submit。见 `PUBLISH_CRASH_*`。

### 影响

同一 request/provider task 出现重复候选、project asset_refs 和存储，来源审核与用量列表含混；属于发布幂等/资源治理缺陷。未观察到重复付费，故不定为真实计费事故。

### 最小修复方向与复查

以 request id（并核对 provider task/content hash）建立候选发布的持久幂等身份，或在对账时查找并绑定同 request 已发布且校验一致的 Asset；存储唯一键与数据库登记需有明确恢复协议。重放必须复用同一 Asset，不得只避免付费而重复媒体。

复查注入点需覆盖文件发布后、Asset事务提交后、request指针提交后，并断言 Asset数=1、project refs不重复、submit=1、候选可预览/采用。复查结果：未修复、未运行。

## DU11-R1-05 Medium：AssetPanel 不随生成/采用刷新

### 位置与根因

AssetPanel 自有 assets state 仅在 project_id、attempt、onUploadingChange 变化时调用 listAssets。GenerationPanel 的 onRefresh 只刷新 Workspace；WorkspacePage 没给 AssetPanel 任何生成/采用后的刷新信号，也没有把工作区最新 assets 传给它。官方 E2E 未断言素材库，故即使截图已为0也通过。

### 复现与实际值

最终 `review-asset-panel.spec.ts` 等待采用动作完全离开 busy 后同时读取 DOM、generation API、assets API，再 reload：

```text
beforeReload=0
uiStatus=正在插入
persistedStatus=adopting   # 此字段同时受 R11-01 影响
apiAssetCount=1, origins=[generated]
afterReload=1
```

证据：`e2e-asset-panel-final.log`、最终 before/after 截图与 trace。即使把 R11-01 单独修好，AssetPanel 缺少刷新依赖仍是独立问题。

### 影响

生成素材已经统一登记 API Asset，但实时素材库仍称“还没有素材”，来源标记只有刷新后才贯通到库；AT047 的当前交互不完整。Timeline 中已有 AI Clip 时这种矛盾尤其明显。

### 最小修复方向与复查

让 AssetPanel 使用同一最新工作区 Asset 快照，或接收按 project revision/asset版本变化的显式刷新信号，同时保留本地上传竞态保护。回归应在候选生成和采用后、无需 reload 即看到正确数量及“AI生成·非实拍·已采用/待评估”，再检查舍弃状态。复查结果：未修复、未运行。

## 逐项需求核对与正向证据

| 范围 | 独立核对结论 |
| --- | --- |
| R043 / AT043 | loopback 的 submit/query/download、能力拒绝与适配器/Timeline隔离有工程证据；真实Provider未执行，AT043未通过。Provider request_id 不作真实核验声明。 |
| R044 / AT044 | 会话/CSRF/owner、API用途拒绝、auto不授权、Worker submit前复核及普通关开关导出通过；R11-01/02使完整用例失败。 |
| R045 / AT045 | 独立重算指纹一致；覆盖prompt/negative/reference IDs+hash/purpose/mode/Timeline revision/target/provider/model/regeneration。授权与Job同事务、重放不重复submit、通用retry禁止、重生成新请求的现有断言通过；真实付费重放未验证。 |
| R046 / AT046 | 空/垃圾/错误尺寸/错误时长均拒绝且无Asset；未采用add/replace代码均有审查门；undo和真实FFmpeg导出可用；R11-01/03/04阻断完整通过。 |
| R047 / AT047 | API provenance含provider/model/local request/task/prompt摘要/reference hash/purpose/usage/license未知/is_real_footage=false；AI标识可见；R11-04/05未关闭。 |
| R048 / AT048 | 五种用途入口保留，图生/首尾帧无安全参考传输时提交前拒绝；没有真实各用途采用证据，明确未完成。 |
| R049 / AT049 | 原task对账不重新submit、通用cancel拒绝、queued关开关拦截等既有测试通过；R11-01～04说明失败治理仍不完整。 |
| G-02/G-03/G-07 | 前后端/构建/官方浏览器/真实FFmpeg有实际运行；Reviewer红色用例、skip=0、媒体hash与限制已归档。 |
| G-06/G-08 | 本报告是R-11-1且FAIL；无修复后R2，不进入或签HC11。 |

## 未运行项与最终结论

- 未运行真实 Provider/真实ASR、实际账单/许可条款、图生/首尾帧、AT048各用途完整采用、非Chromium、服务器/POSIX/UNC/2小时、新手或创作质量人审。
- Reviewer 未独立跑全仓 pytest；固定目标中的 Developer 全仓日志未完成。本报告不把受影响合集冒充全仓。
- HC10公开未签；DU11进入仅为顺序例外。HC11未执行，本审查不提供人类签字。

**最终结论：FAIL，退回本DU修复。** 至少关闭 R11-01～03 后才可重新评价核心闭环；R11-04/05也需修复或有明确同范围复查。修复后须给新固定提交并由 Reviewer 重跑红色探针及受影响回归。本FAIL不扩大为对真实Provider、HC10/HC11或第三阶段的签字。
