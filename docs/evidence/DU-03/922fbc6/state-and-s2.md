# DU-03 状态机、删除与 S2 回归记录

日期：2026-12-14。审计/修复起点：`922fbc613f256a419af6c1aeb7c648cf890fc436`。本记录为本地离线工程证据，不是真实 Qwen/ASR、独立 Reviewer 或 HC-03 通过。

## 探索性覆盖审计

负责人授权的 `deepseek/deepseek-flash#max` 只读会话 `ses_d8ae8efccffeMYuTKFHMJxkDEm` 阅读了正式需求、实现和测试，未修改文件、未读取 Key、未运行测试。发现状态机、删除、S2、字幕、缓存矩阵、权限负向、Validator 服务映射和资源上限等缺口。本切片先处理高优先级 F1/F2/F3、S2 绑定/真实性和一个实际浏览器竞态；其余项目不在文档中静默消失，继续在 D-03-3 处理。

## 失败优先证据

- `raw/state-tests-first.txt`：新增重试/旧任务 fencing 测试 **4 failed**。assessment/selection attempt 2 在批准后仍 waiting；旧 selection/render 在新目标提交后仍执行。
- `raw/delete-tests-first.txt`：删除测试 **3 failed**。queued/waiting 仅返回 202；真实 running Provider 晚响应后项目仍为 deleting。
- `raw/s2-tests-first.txt`：S2 正向发现 workspace 缺少 `asset_bindings`。
- `raw/s2-fabricated-first.txt`：无 source_ids 的缺口携带“已拍到”证据仍被接受为 waiting_approval。
- `raw/e2e-state-and-audio.txt`：一次完整 E2E 为 1 failed、11 passed。上传成功且预览出现，但上传前的空 Asset 列表晚回包使卡片消失。保留原始失败；随后把该时序变为每次必现的受控浏览器回归。
- `raw/pytest-all-state-fixes.txt`：一次与 E2E 并行启动的全量 pytest 只输出到 58% 即退出 1，没有完整测试报告，**不计为通过或产品失败**。之后单独完整重跑得到 124 passed + 9 subtests。

## 修复内容

1. 当前失败 assessment/selection/render 的 retry 在事务中更新对应 Job 指针；同键重放仍由幂等层返回既有 retry，旧失败历史不改写。
2. 新 assessment 创建时立即失效 selection/render 输入哈希、Job 指针和 EditPlan；上一成功 Artifact 指针保留。旧 queued 任务以 `stale_job` 失败，不能覆盖新目标阶段。
3. queued/waiting 删除在同一事务取消并可直达 204；running 删除返回 202，Worker 在最后的生产者退出后 finalize。删除 tombstone 保存内部 Job ID，用于可重试的 attempt 目录清理；只清目标项目 media/artifact/work，不影响其它项目或上传源文件。
4. CreationPlan/EditPlan 公开受控 `source_id/asset_id/content_hash` 绑定，不暴露 owner/storage_key/绝对路径。前端显示 source ID 与真实文件名，关联缺失或 hash 不符时明确标不可用。
5. 缺口节点禁止非空“已拍证据”；无效评估转为可理解的 `invalid_assessment`，不写 ready 缓存或 CreationPlan。
6. AssetPanel 合并上传后的新增 Asset 与较早列表响应；E2E 强制空列表晚于上传返回，卡片仍保留。新增 WAV 上传/音频预览/配乐选择真实浏览器路径。
7. 新目标没有 last_success 时，不把旧 revision 的历史 Artifact 回退显示成“当前成功成片”。

## 已执行结果

- 重试/旧任务专项：修复前 4/4 failed，修复后 **4 passed**；相关 DU-03 workflow/jobs **13 passed**。
- 删除专项：修复前 3/3 failed，修复后 **3 passed**；全部 `tests/p3` 当时 **50 passed**。
- 状态修复后单独全量：**124 passed、9 subtests passed、0 skipped**；完整 E2E **12 passed**。
- S2 专项：修复后 **2 passed**。验证稳定 ID/hash/storage_key、`video_03` 到 pickup 的绑定、旧批准 409、两个输入代际的 ready 缓存保留、第三次同输入 cached=true 且 Provider 不新增调用；虚构证据无计划/缓存/Artifact。
- Core + 工作流受影响回归：**19 passed**。
- 前端类型检查、**27/27** 组件测试和生产构建通过。

## 尚未完成

S1/S2 真实 Qwen/ASR、真实模型调用计数和创作质量仍被新授权配置阻塞。字幕采样/ASR 失败、缓存参数/重启矩阵、完整权限负向、Validator 服务映射、资源并发/超时和独立 Reviewer/HC-03 继续待做。未 push、未合并 PR #19。
