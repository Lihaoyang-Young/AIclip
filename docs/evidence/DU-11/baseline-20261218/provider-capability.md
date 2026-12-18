# DU11 外部生成能力验证记录

状态：**官方文档已读；loopback 编排已验证；真实 Provider 未验证。** 本记录不签 AT043/048 或 HC11。

- Provider、模型、API版本、区域、账号：DashScope / 默认`wan2.6-t2v` / 旧版异步HTTP契约；北京旧域名为默认适配，业务空间专属域名可配置；当前账号/区域未验证。
- 能力声明：文生视频为默认声明；图生视频、首尾帧保留mode和严格参考数量，但受控参考传输未配置，实际提交前拒绝；不支持项不得伪成功。
- 官方依据：[万相-文生视频API参考（2.1～2.6）](https://help.aliyun.com/zh/model-studio/legacy-wan-text-to-video-api-reference)，读取于2026-12-18。文档要求`X-DashScope-Async: enable`，返回`output.task_id`，以`GET /api/v1/tasks/{task_id}`查询，明确提示不要重复创建任务；结果URL有时效，应下载转存。
- 尺寸/时长：默认适配声明`1280*720`、`720*1280`、`960*960`及2～15整秒；实际账号支持情况未实测。测试仅使用1280×720、2秒。
- 异步/cancel：submit/query可用；cancel未验证，适配器明确不支持。本地取消不代表远端停止或费用确定。
- 授权：请求指纹覆盖prompt/参考hash/用途/Timeline revision/目标等；每次submit前必须存在已消费单次授权，重生成重新授权。
- loopback实际请求：Playwright Provider记录视频submit 1次；建议阶段0次。`prompt_extend=false`、`shot_type=single`、`watermark=true`、`size=1280*720`、`duration=2`。候选由本机FFmpeg生成，不是DashScope返回。
- 返回媒体：候选与导出经真实FFmpeg/FFprobe；见[媒体清单](media-manifest.json)。
- 重复/失败：授权和策略重放、未知提交、Worker中断后原任务对账、空文件拒绝均有自动测试；真实远端未知计费仍不可用0代替。
- 费用：未知。官方定价页信息没有转写成本账号实际费用，当前未调用付费视频生成。
- 人工预览/采用：真实Chromium中候选与操作区可见，采用后普通Timeline导出成功；这是离线候选交互验证，不是人类对真实Provider创作质量的签字。
- 条款、许可和留存：标记`provider_terms_unverified`；未核对具体账号条款。不得把生成候选称为实拍。
