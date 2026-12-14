# DU-03 中断恢复入口

**最新恢复点见 `music-pause.md`（配乐WIP，尚未复测）；本文件保留Asset/UI切片保存时的历史快照。**

保存时间：2026-12-14。用途：5小时额度中断/上下文压缩后，从真实Git状态继续，不依赖聊天记忆。

## 当前提交与分支

- 当前分支：`feat/phase3-du03`。
- 保存前HEAD：`8e0e1c45e74546dce7f6ada7dc23ca855521fa15`（React Asset上传/预览）。
- 保存前工作区干净；本文件及状态记录形成单独保存提交，恢复时先以 `git status`/`git log` 核对。
- 分支尚未push。DU-02 PR #19保持草稿、未合并；`origin/main`仍为DU-01 `b0b8551`，不要误称DU-02已在main。
- DU-03开工基线：已通过HC-02的 `dc2358d79506c831b2f81ef4aa9c48450ee8fb6f` / `du-02-human-approved`。

## 已完成的真实切片

1. `5ddf6f6`：D-03-1基线、实际调用链、API/Schema/Job/批准/发布契约、有效无效样例。
2. `be4d5cf`：SQLite v1→v2顺序迁移，v1 checksum不变，已有数据保留、一致性备份和v2中途失败回滚。
3. `dbc280a`：真实流式Asset上传、raw body/文件大小限额、SHA-256、FFprobe、稳定UUID、并发幂等/CAS、不可变媒体存储、鉴权GET/HEAD/Range；Windows扩展路径误报已修复并连续10次并发复测。
4. `8e0e1c4`：React逐文件上传进度、失败同键重试、真实Asset列表、原片 `<video>` 预览和刷新恢复；Playwright包含201已提交但浏览器丢响应→200不重复。

正式契约：`contract.md`；运行前样例：`samples.md`；原始hash：`raw/sample-inventory.json`；失败修复：`migration-fixes.md`、`asset-fixes.md`、`asset-ui.md`；实际命令：`commands.log`。

## 已执行验证

- 基线：100项后端+9子测试；前端22项。
- 迁移切片全量：101项+9子测试，0跳过。
- Asset后端最终全量：**105项+9子测试，0跳过，70.93秒**。
- React Asset最终：TypeScript、**23/23组件测试**、生产构建通过。
- 最终真实Chromium E2E：**10/10，32.0秒**，包含真实MP4上传、预览、刷新、完整GET/Range/HEAD和断线同键重试。
- 原始日志在本目录 `raw/`；实际Asset上传截图 `screenshots/asset-upload.png` 已人工查看。
- 这些结果不包含真实Qwen/ASR或DU-03完整粗剪通过。

## 下一切片：持久Job与Worker

从当前HEAD继续，优先实现：

1. `server/jobs.py` + `server/worker.py`：入队、查询、幂等/活跃输入去重、原子claim、lease_generation/fencing、心跳、取消、重试新attempt、启动interrupted对账。
2. 独立进程 `python -m server.worker`，与API共用隔离 `AICLIP_DATA_DIR`；模型/FFmpeg不占SQLite写事务。
3. 真实进程测试：双击一个Job、双Worker不重复领取、杀Worker→interrupted→retry、queued/running取消无半成品、项目删除与晚回包不复活。
4. 然后接 `core.analyzer`/CreationPlan/三模式批准、ASR、原片Renderer和不可变Artifact；不要提前实现DU-04 Timeline编辑。
5. React轮询/取消/重试、CreationPlan/EditPlan确认、上一成功成片和下载。HC-03前完成DU-02 AT004～006真实累计补验并回链。

详细错误/回滚边界已冻结在 `contract.md`，无需重新向人类逐个批准技术步骤。

## Provider与费用边界

- 阿里Qwen/ASR新有效授权配置仍缺失。不得读取/恢复旧Key，不得因编码子代理可用而替换产品主模型。
- 两个OpenCode free探索均因额度失败，已显式通知并保存 `raw/subagent-free-limit.log`。
- 负责人已明确授权DU-03必要子代理使用官方 `deepseek/deepseek-flash#max`，清单价输入$0.15/M、输出$0.60/M、缓存读$0.003/M。该授权仅限DU-03子代理探索/Review，不是Qwen/ASR业务调用授权。
- 已使用官方Flash max完成两个只读代码盘点；未读取实际账单，不虚构费用。后续Provider不可用必须显式通知，不静默替换。
- 真实Qwen/ASR不可用期间可做离线/FFmpeg/本地HTTP替身工程验证，但最终相关验收保持阻塞。

## 运行与数据保护

- 保存时停止了本工作区遗留的旧DU-02 API进程，Vite/E2E服务也已停止；没有删除 `runtime/du02` 或任何媒体/项目数据。
- 恢复开发按根README启动，使用新的隔离 `AICLIP_DATA_DIR`；不要在旧验收数据上运行测试。
- `history/**` 为只读原始字节；不要改写历史文件或删除旧失败日志。
- 如果恢复时HEAD与上述保存提交不同，先审查新增diff，不沿用旧测试结论。

## 尚未完成/不得提前宣称

真实素材评估、真实Qwen/ASR、持久Worker、计划批准、实际粗剪、Artifact下载、上一成功成片保护、DU-02累计补验、独立Reviewer和HC-03均未完成。当前只能宣称Asset/FFmpeg/React上传基础切片通过，不是DU-03通过。
