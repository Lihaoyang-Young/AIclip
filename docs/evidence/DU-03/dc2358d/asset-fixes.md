# DU-03 真实Asset切片失败与修复

## 实现边界

- 新增流式单文件上传、运行时大小限制、SHA-256、真实FFprobe、不可变媒体存储和项目state CAS。
- Asset使用服务端UUID；同名不覆盖，追加不重编号。所选视频/音频流和整数微秒可剪区间持久化。
- 新增真实列表、完整GET、HEAD、单段Range、inline/attachment和两用户/跨项目权限。
- 上传在认证/CSRF后解析；同幂等键同内容返回原Asset，不同内容409；并发共用旧revision只能一个新上传提交，失败方可重试。
- 这些是离线真实媒体/FFmpeg验证，不是真实Qwen/ASR或完整粗剪通过。

## 首次失败与修复

### HEAD 404

- 首轮 `tests/p3/test_du03.py`：2 passed、2 failed。
- 实际完整GET/Range正常，但HEAD返回404。FastAPI的GET注册未自动提供本路由HEAD。
- 修复：对同一真实媒体处理函数显式注册HEAD且不额外加入OpenAPI；保留HEAD 200、Content-Length和空body断言。

### 故障注入类型不准确

- 首轮另一失败：预期通用 `internal_error`，实际为 `injected_commit_failure`。
- 根因：测试故意抛出 `ServiceError(500, ...)`，应用按设计返回该业务code，并非未知异常。
- 修复：故障注入改为真实 `sqlite3.IntegrityError`，继续断言通用500、事务回滚和新发布孤儿文件清理，未放宽业务断言。

### 修复后

- DU-03专项（迁移+真实媒体）：**5 passed**，8.55秒。
- 真实覆盖普通/同名MP4、无音轨、长音短画、双视频轨、幂等、并发CAS、Range/HEAD、B用户/未登录/CSRF拒绝、空/坏/超限文件、DB失败清理与损坏媒体410。
## 全量暴露的间歇并发500

- 首次Asset全量：104 passed、1 failed。并发同幂等上传实际为201+500，而专项曾通过。
- 专项连续复现到第5次失败。仓库外临时调试副本捕获到真实原因：Windows可能给并发创建父目录后的目标 `Path.resolve()` 添加 `\\\\?\\` 扩展前缀，而已解析root没有该前缀，导致 `relative_to` 误报逃逸。
- 修复：`AtomicFileStore` 仅在安全包含比较时规范化双方扩展前缀，实际I/O仍使用原解析目标；路径穿越、反斜杠、盘符等拒绝逻辑不变。
- 修复后真实并发用例连续 **10/10通过**。最终全量仍需重跑，不能把专项连续通过替代累计回归。
- 最终全量：**105 passed、9 subtests、0 skipped**，70.93秒；前端22/22、TypeScript/构建通过；既有真实E2E 8/8，37.9秒。原始输出见 `raw/assets-*`。
