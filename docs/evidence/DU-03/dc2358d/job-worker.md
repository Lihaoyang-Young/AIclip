# DU-03 持久Job与独立Worker切片

## 实现

- `server/jobs.py`：严格JSON输入、幂等键/request hash、同项目同类型同输入活跃去重、项目CAS、取消、失败/中断后新attempt重试、事件轨迹。
- 原子claim使用 `BEGIN IMMEDIATE`；运行Job带lease owner、到期时间和递增lease_generation。心跳、完成、失败、待批准和删除晚回包均复核fencing。
- queued/waiting_approval取消立即进入cancelled；running取消由Worker检查点协作完成。终态取消拒绝，已取消重复调用幂等。
- 过期running由启动对账标为interrupted；旧Worker不能覆盖新attempt或复活删除项目。
- `server/worker.py` 是独立进程，支持配置总/分析/渲染并发（默认1）、后台心跳、取消事件和处理器注册。未知类型明确failed，不伪造业务成功。
- 尚未把Analyzer/ASR/Renderer注册为正式处理器；当前只完成队列与恢复基础设施。

## 实测

`tests/p3/test_du03_jobs.py`：**4 passed**，10.63秒。

1. 同键同输入/活跃输入去重、同键不同输入409、两用户/错误项目404、queued/running取消、失败保留、retry新attempt且原Job不改写。
2. 双Worker不能重复领取；错误owner/旧generation写入被fencing拒绝；到期running→interrupted→retry成功。
3. Worker成功/中文结果、waiting_approval→批准requeue→成功、协作取消、未知类型失败。
4. 真实独立Python Worker进程：第一attempt持续运行，杀进程后无完成标记；恢复为interrupted，retry启动新进程并写出新Job ID，原失败历史保持。

真实进程测试使用 `tests/p3/worker_fixture.py` 的临时文件处理器，仅验证队列和故障恢复，不是产品模型/FFmpeg验收。最终全量结果另存 `raw/jobs-pytest.*`。
