# DU-02 · D-02-1 实施契约与风险

状态：设计契约已整理，未实现。负责人已于 2026-12-13 选择 DU-03 累计补验，正式时序见 ACCEPTANCE 的“DU-02 / DU-03 累计补验安排”；总验收标准不降低。

## 真实现状与调用链

当前 `server/app.py` 只有 health/meta、未知 API 404 和 SPA 回退；没有数据库、认证或项目路由。新 API 必须注册在 `/api/{unhandled_path:path}` 之前。`core/workspace.py` 的对象状态、`RLock` 和直接 JSON 写入不能用于跨进程持久化；旧 `core/schemas.py` 不包含用户、ProjectState、资源归属或 Timeline IR。

目标真实调用链：

1. React 认证页 → 同源 Cookie/CSRF 防护 → FastAPI 会话依赖 → SQLite 短事务 → 设置随机会话 Cookie。
2. React 项目首页 → FastAPI 项目服务 → 带当前用户 ID 的项目仓储查询 → SQLite 项目索引和版本化 JSON → 项目级深链。
3. 工作区阶段切换 → 同会话、同项目 ID、expected_revision → 单个事务更新项目索引与 JSON → 返回新 revision 和保存状态。
4. 删除 → 所有权与 revision 检查 → 删除状态/tombstone → 协调活跃 Job → 删除关联资源；晚回包不得复活项目。

旧 Streamlit `session_state`、`outputs` 与内存 Workspace 只作历史参考，不迁入新后端作为第二真源。

## 最小持久化实体

推荐使用 Python 标准库 `sqlite3` 和受版本管理的迁移；数据库启用 foreign_keys、busy_timeout，WAL 备份使用 SQLite backup API。

| 实体 | 本DU职责与关键约束 |
| --- | --- |
| `schema_migrations` | version、checksum、applied_at、app_build；历史迁移不可改写，未来 schema 或 checksum 变化拒绝启动写入 |
| `users` | 随机 user_id、显示名/规范名唯一、加盐密码哈希、算法和参数版本；不存明文、不开放自选角色 |
| `sessions` | 随机会话 ID、令牌和 CSRF 的哈希、user_id、创建/过期/撤销时间；原令牌只存在 Cookie，不进数据库或 localStorage |
| `projects` | project_id、owner_id、name、start_mode、active/deleting/deleted、active_stage、project_revision、state_schema_version、state_json、时间戳和创建幂等键；索引与 state_json 同事务更新 |
| `project_documents` | project_id、owner_id、kind、revision、schema_version、payload_json/hash；保存计划、CreationPlan、对话和 Timeline 版本，不把全部历史复制进列表行 |
| `assets` | 随机 asset_id、project/owner、媒体类型、origin、服务端 storage_key、内容 hash、probe 和来源；同内容不作为跨项目唯一键 |
| `analysis_cache` | 项目归属、cache_key、分析类型、有序输入清单/hash、模型、完整 prompt hash、Skill 版本/快照、相关参数、分析器/结果 Schema 版本、结果与状态 |
| `jobs` | project/owner、type、状态、input_revision/hash、attempt、进度、取消和 lease 字段；本DU用于归属/删除协调，不开放伪执行接口 |
| `artifacts` | project/owner、job、kind、revision、不可变 storage_key、hash、大小、状态；下载必须同时满足数据库成功和文件有效 |

资源行通过复合外键或等价约束保证项目与 owner 一致。目录名、请求中的 owner_id、角色或磁盘路径都不是权限凭据。

ProjectState 至少含 C-01 的 schema_version、project/owner、name、active_stage、project_revision、Skill 快照、计划/对话/Timeline/素材引用、导出与生成设置、上次成功 Artifact 和时间戳。名称、阶段和 revision 的数据库索引与 JSON 必须同事务保持一致。

## 本DU实际 API 设计

| API | 关键约束 |
| --- | --- |
| `POST /api/auth/register` | JSON/同源检查、失败节流；`BEGIN IMMEDIATE` 内复核规范用户名和用户数 `<10`；201 建立新会话；超额/冲突不产生500 |
| `POST /api/auth/login` | 统一错误凭据401、节流429；成功后轮换会话，安全 Cookie |
| `GET /api/auth/me` | 有效且未撤销会话200；无、畸形、过期或退出会话401 |
| `POST /api/auth/logout` | 会话+CSRF/同源；撤销当前会话并清 Cookie，幂等 |
| `GET/POST /api/projects` | 只查询当前用户；创建时 owner 从会话产生；两种入口初始阶段分别为 planning/assets；幂等键防双击 |
| `GET/PATCH/DELETE /api/projects/{id}` | 会话、所有权、状态和白名单字段；修改带 expected_revision，陈旧提交409；他人和未知ID统一404 |

Cookie 至少 HttpOnly、明确 SameSite 和受控 Path；生产 Secure，本地非 Secure 只能是显式开发配置。修改型请求需要会话绑定 CSRF 或等价严格同源检查。前端需要统一处理 401/403/404/409/422/429，保留非敏感编辑草稿。

## 权限和未来接口防后门

- 当前项目 API 必须实测用户 A 正查成功、用户 B 与随机未知 ID 的响应一致。
- 服务层用真实 SQLite 行分别验证 A 的 Asset/Job/Artifact 正查成功、B 被拒，以及同用户不同项目的嵌套 ID 关系。
- 未实现的未来 API 保持 404，不增加测试用户、固定 Cookie、跳过 owner 的环境变量或测试下载旁路。
- 私有运行时目录、数据库和用户媒体目录不得经 StaticFiles 或 SPA 文件解析公开；前端构建 `/assets` 与用户 Asset 是不同概念。
- DU-03 的真实素材、Range、Job、Artifact 路由出现后，必须在 API 层重新执行越权测试；未实现路由的共同404不算权限通过。

## 缓存与恢复

缓存键使用规范化 JSON 的完整 SHA-256，至少覆盖缓存 Schema、分析类型、有序媒体内容 hash/所选流/源区间、模型和可获修订、完整 prompt hash、Skill ID/版本/快照、目标与相关参数、分析器实现及结果 Schema。文件名、大小、修改时间不能代替内容 hash；多素材不能只取第一个文件。会话、Job ID、超时和临时目录不应导致失效。

缓存仍按项目隔离；命中前复核每个 Asset 的当前归属。只有 ready、Schema 可解析且结果 hash/引用有效的记录可命中。项目改名/阶段切换不使缓存失效；替换媒体、模型、prompt、Skill 或相关参数生成新键。旧缓存保留审计，不必立即删除。

权威 JSON 优先存 SQLite，并用 expected_revision 做 CAS。若大结果必须落文件：同目录唯一临时文件→完整写入/flush/fsync→重读验证→不可变原子发布→数据库登记 ready。启动对账只隔离无引用临时/孤儿文件，不删除被引用的有效结果；数据库成功但文件缺失/hash 错误不得返回成功。

迁移前阻止写入竞争，使用 SQLite backup API 创建含 WAL 内容的一致性备份并校验；DDL、数据和版本更新在短事务中回滚。部分建表、备份失败、磁盘只读/空间不足、未来版本和 checksum 变化均不能留下半升级数据库。旧 outputs/Streamlit/EditPlan 不在本DU自动导入。

## 前端改造边界

- 新增登录/注册、会话启动加载、受保护路由、退出和会话过期提示。
- 工作区改为项目级深链 `/projects/{id}/workspace/{stage}`；旧无项目 ID 的深链不得随意选择或隐式新建项目。
- 首页两种入口改为真实创建，项目卡支持继续、重命名和危险删除确认。
- 工作区显示真实名称、revision、保存中/已保存/失败/冲突；阶段导航保留项目 ID并持久化。
- DU-01 的四阶段、面板、请求失败和静态深链断言迁移到真实项目上下文，不删除旧断言。
- E2E 必须使用隔离数据目录，不能污染真实账号或10人上限，也不能复用旧配置服务器。

## 明确的 DU-03/后续边界

DU-03 才实现真实 MP4 上传/探测、Qwen 评估、ASR、Validator、FFmpeg 粗剪与发布下载、Worker/Job 队列、租约恢复、真实分析调用计数与单次去重。DU-04/05 才实现多轨编辑和完整 Agent 事务。

本DU不以固定 JSON 冒充分析、不以测试 Asset/Artifact 冒充真实用户成片、不以静态进度冒充 Job，也不以“打开无分析功能的项目没有调用”证明缓存复用。

## 已决定的验收时序（2026-12-13）

P3-AT004 包含真实素材、Job 和下载 ID 的 API 越权；P3-AT005 包含真实运行任务的安全停止后删除；P3-AT006 包含真实分析调用计数与替换媒体失效。按当前任务边界，这些真实路径在 DU-03 才存在。

可选择的处理是：

1. **保持总验收标准，拆分执行时序**：DU-02 验项目 API 与资源服务层基础，DU-03 在真实路径上补齐上述子项并回链 DU-02，HC-02 不提前宣称这些子项通过。
2. **扩大 DU-02 实现范围**：提前交付部分真实素材/Job/下载与分析路径。工作量和风险显著增加，并与当前 DU-03 边界重叠。

负责人明确选择第 1 项：DU-02 先完成当前真实账号/项目范围和 HC-02；DU-03 在 HC-03 前补齐上述真实子项并回链。RTM 的聚合需求在 DU-02 后保持“部分通过/待DU-03补验”，最终发布仍要求全部子项通过。
