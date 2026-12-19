# DU11 D1 基线与生成契约

状态：Developer 设计中；尚未实现、未执行真实 Provider、未独立复核、HC11 未开放。

## 固定基线与现有真实入口

- 原始 main：`e61e4481f7ad60d029c9b9abdb65c8c3461e7f23`；文档交接提交：`57e08535685aa63477d9db6830662ded75fa19ae`。
- 工作树：`AIclip-du11-local-20261218`；分支：`feat/phase3-du11-local-20261218`。进入例外与 DU10 遗留项见[核对记录](../../PR27_PR28_HANDOFF_20261218.md)。
- `server/services.py` 的项目初始状态已经包含 `generation_policy={enabled:false,allowed_purposes:[]}`。
- `server/database.py` 的 Job 已有 `provider_job_id`、`cost_json`、幂等键、租约与 fencing；不另建内存任务真源。
- `server/assets.py` 负责流式媒体、hash、FFprobe、不可变发布；Asset 已有 `origin=upload|generated` 和内部 `provenance_json`。
- `server/timeline.py` 的 `add_clip` 与 `execute()` 已提供统一 Asset 校验、Timeline CAS、撤销/重做和真实导出衔接。
- `server/agent.py` 提供既有 Qwen 兼容文本调用，模型 HTTP 必须在 Worker 事务外执行。
- `server/worker.py` 负责持久 Job 领取、心跳、取消与恢复；生成处理器必须接入该进程，而不是在 HTTP 请求中轮询。

## 需求拆项与实现边界

| 需求 | 本DU必须实现的行为 | 故障/负向边界 |
| --- | --- | --- |
| R043 | Provider能力声明、submit/query/cancel能力、请求校验和适配器隔离 | 未声明能力在付费调用前拒绝；换适配器不改Timeline |
| R044 | 项目级总开关与用途白名单；API、建议任务、Worker提交前均复核 | 关开关/取消用途后未发请求被拦；普通上传、剪辑、导出不依赖生成 |
| R045 | 先建待批准请求，再以完整指纹单独授权；每次submit对应一次不可复用授权 | auto/collaborative/fine均不自动批准；重放返回原Job；重生成新请求和新授权 |
| R046 | 下载后校验非空、大小、视频流、时长和可解码性；预览后采用/舍弃/重生成 | 空文件/非法媒体不入Asset；未采用不入Clip；采用复用统一add_clip |
| R047 | 生成Asset保存Provider/model/request/prompt摘要/参考hash/用途/许可未知状态；显示AI用量 | 不把候选称为实拍；许可/费用未知不填0或已许可 |
| R048 | 保留空镜、转场、片头片尾、解释、图转视频入口；按模型能力声明 | 图生/首尾帧需要受控参考传输；未验证能力明确不可提交，不做假文件 |
| R049 | 持久Provider task id、异步查询、取消、显式对账、用量记录 | submit超时或查询未知时禁止自动重试；通用Job retry不得复制生成授权 |

## API 契约草案（以实际 OpenAPI 导出为准）

- `GET /api/generation/providers`：返回当前Provider/model的mode、时长、尺寸、异步query/cancel和configured状态；不返回Key。
- `GET /api/projects/{id}/generation`：返回policy、生成请求、候选及真实/生成/已采用生成时长用量。
- `POST /api/projects/{id}/generation/policy`：`{enabled,allowed_purposes,expected_revision,idempotency_key}`；项目CAS。
- `POST /api/projects/{id}/generation/suggestion-jobs`：显式创建文本建议Job；只返回建议，绝不提交视频生成。
- `POST /api/projects/{id}/generation/requests`：冻结purpose/mode/prompt/负向提示/整数微秒时长/size/参考Asset及内容hash/目标Timeline和插入位置，返回`awaiting_approval`与request_fingerprint；不创建Provider任务。
- `POST /api/projects/{id}/generation/requests/{request_id}/authorize`：指纹、项目和Timeline revision再次匹配后，在同一事务写单次授权消费、请求状态和持久Job。
- `POST .../{request_id}/cancel`：本地取消与Provider能力分开；不保证不支持cancel的远端已经停止计费。
- `POST .../{request_id}/reconcile`：只对已有provider_task_id查询，不重新submit，不消耗新生成授权。
- `POST .../{request_id}/adopt`：采用候选并调用同一Timeline命令引擎；固定派生幂等键防止重试重复插入。
- `POST .../{request_id}/discard`：仅标记候选舍弃，不删除已采用Clip或历史媒体。

所有写接口继续使用会话、同源和CSRF；所有嵌套ID校验项目/owner。请求/授权/状态使用受管`project_documents`，Job使用现有表，不增加第二套存储。

## 请求指纹与有效样例

指纹输入为严格规范JSON的SHA-256，至少覆盖owner/project、purpose、mode、完整prompt/negative_prompt、duration_us、size、参考Asset ID+内容hash、Timeline ID/revision、目标轨/位置、Provider/model和regeneration_of。授权后任何字段或revision变化都必须新建请求。

有效文生样例（只用于离线测试，不会自动发送）：

```json
{
  "purpose": "broll",
  "mode": "text_to_video",
  "prompt": "校园图书馆窗边，书本被轻轻翻开，固定空镜，无人物正脸",
  "duration_us": 2000000,
  "size": "1280*720",
  "reference_asset_ids": [],
  "target_track_id": "video-v1",
  "target_timeline_start": null
}
```

无效样例：空prompt、非整数秒、0/负时长、未加入白名单的purpose、其他项目Asset、参考内容hash变化、陈旧revision、重放指纹不匹配、候选空文件、未采用generated Asset直接add_clip。

## Provider事实与未知项

已阅读阿里云官方《万相-文生视频API参考（2.1～2.6）》：`POST .../api/v1/services/aigc/video-generation/video-synthesis`需要`X-DashScope-Async: enable`；成功返回`output.task_id`；使用`GET .../api/v1/tasks/{task_id}`查询，官方明确提示不要重复创建任务；成功结果含限时`video_url`和usage，需及时下载转存。文档同时说明模型、Endpoint、Key必须同地域。

首个默认适配目标为`wan2.6-t2v`文生视频，时长2～15秒，显式`size=1280*720`；默认关闭prompt扩展并使用单镜头，避免授权文本被暗中改写。该声明来自文档，不等于当前账号已验证。

图生/首尾帧的模式和校验会保留，但本地Asset到Provider的安全参考传输、具体模型参数和真实能力尚未验证；未配置可靠传输时返回明确能力错误。cancel能力同样标为未支持/未验证，不能显示“远端已取消”。真实费用在授权卡展示为未知或经核实的配置值，不把文档单价当作账号实际账单。

## D2最短真实纵切片

使用独立loopback Provider仅验证编排：Worker通过真实HTTP submit/query/download取得由真实FFmpeg生成的非私有测试MP4；API形成候选Asset，预览后采用到Timeline，再执行正式FFmpeg导出。该证据明确标为离线工程验证，不替代至少一个真实Provider的正式闭环。

## D3累计与保留项

- 后端：开关/用途/权限/CSRF、auto不授权、批准重放、重生成新授权、Worker提交前复核、未知计费、取消、恢复、空文件、来源、采用/舍弃、真导出。
- 前端：类型、组件、构建；真实Chromium覆盖建议→确认→候选预览→采用→导出及关闭后普通剪辑。
- 累计：DU03 Job恢复/失败保旧、DU05 CAS/保护/undo、DU06～08统一渲染。真实Provider/账号/预算缺失必须单列阻塞，不能签DU11完成。
