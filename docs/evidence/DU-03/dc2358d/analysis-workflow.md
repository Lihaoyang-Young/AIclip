# DU-03 真实Core/FFmpeg工作流切片（本地Provider）

## 实现边界

- `AnalysisService` 使用显式服务端Qwen/ASR配置，禁止读取仓库旧 `.env`；生产URL默认仅DashScope，回环HTTP只在测试配置允许。
- 每次Worker执行都从SQLite重建临时Workspace适配器，素材使用独立工作目录中的 `video_01...` 映射；Asset UUID/hash和绑定持久化，旧内存状态不是权威。
- `PlanService` 持久化CreationPlan、EditPlan、三模式批准和后续Job；批准绑定当前revision/hash/mode，重复批准可恢复后续Job而不重复分析。
- `AnalysisCacheService` 接真实评估和选段；命中不调用Provider，SQLite故障不再被当作miss。中文material/result回归保留。
- `Workspace.prepare_edit` 保留inspect_sources/工具白名单、0.05秒修复、一次模型重提和偏好语义；EditPlan保存微秒clips、raw_plan、repairs/preferences和Asset绑定。
- `ArtifactService` 对Worker产物独立FFprobe规格检查+完整FFmpeg解码，随后不可变发布，并在同一事务完成Job/Artifact/当前last_success。取消、删除、旧revision和孤儿文件均有处理。
- FastAPI新增真实workspace、assessment、approval、Job查询/取消/retry、Artifact列表/Range下载；OpenAPI 19条路径。

## 首次失败与修复

- 三个本地Provider用例首轮均在selection失败；auto没有后续render，fine停在prepare_edit。
- 通过仓库外/一次性调试Worker保留真实异常，定位为适配器恢复了creation/approval但漏设 `workspace.stage="prepare_edit"`，旧状态机正确拒绝。
- 补齐阶段后全部通过，没有删除旧校验、放宽断言或用固定成片替代。
- 另在评审中修正：Artifact发布后Worker不重复heartbeat/complete；pending/孤儿文件启动对账；ASR使用所选音轨且取消不落入普通warning。

## 实际通过用例

`tests/p3/test_du03_workflow.py`：**3 passed，15.30秒**。

1. collaborative：真实上传→本地HTTP分析→creation确认→选段→cut确认→ASR→FFmpeg成片→Range下载。缓存重开0新增HTTP；新目标渲染注入失败，上一成功Artifact仍下载，retry新attempt产生新Artifact。
2. auto：服务端自动creation/cut批准，三个独立Worker步骤完成，无人工伪造automatic。
3. fine：目标偏差产生preference；先cut被409且不创建render，preference→cut后真实渲染成功。

本地HTTP返回固定结构仅作离线工程替身；真实Qwen/ASR、S1/S2和HC-03仍未执行。最终全量/前端/E2E以 `raw/analysis-*` 为准。
