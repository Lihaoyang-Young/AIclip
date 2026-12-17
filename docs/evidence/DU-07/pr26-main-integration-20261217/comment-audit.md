# PR #23～#27 评论审计（2026-12-17）

## 抓取范围与完整性

通过GitHub GraphQL读取PR #23、#24、#25、#26、#27的顶层comments、reviews和reviewThreads；每个`reviewThreads.pageInfo.hasNextPage=false`。五个PR合计：顶层评论13、非空review 0、review thread 0，因而不存在被遗漏的未解决inline thread。CodeRabbit在这些PR均为状态/跳过信息，不能替代已有独立Reviewer。

原始抓取保留于会话外临时审计目录，未把token或私有媒体写入证据。本文件只记录公开评论URL与处置。

## 已闭合的历史反馈

- PR #23：早期DU03 CI阻断在后续固定集成版通过完整CI并由HC04回执确认；HC04明确通过，PR已合并。
- PR #24：HC05及明确范围真实Qwen裁切补验明确通过，最终`0cf8541`，PR已合并；正式ASR不在通过范围。
- PR #25：HC06手动体验明确通过，最终`6ac0a6c`，PR已合并；付费模型修改保护效果不在通过范围。
- PR #26 reviewer评论<https://github.com/Lihaoyang-Young/AIclip/pull/26#issuecomment-7790203017>是本次发现的实质遗漏：
  1. 要求同步main、解决冲突并跑完整CI；
  2. 要求排查#27 Linux CI的AAC样本差异，尤其`aac_sample_count_mismatch`。
  本轮以merge `eb64505`接入main `9ec9e06`，修复提交`1c0df21`，原始CI/本地首红、工具链探针和复测均归档。不得只回复冲突已解决而遗漏第二项。

## 仍登记的非阻断体验建议（未借本轮暗改）

1. PR #23 HC04：选中片段后自动显示或定位到编辑面板。
2. PR #23 HC04：导出完成后在时间轴附近明确提示并提供下载入口。
3. PR #24 HC05：在保存按钮附近同步显示失败原因、草稿保留状态和载入最新入口。
4. PR #25 HC06：预检JSON默认折叠，改用中文和秒数摘要。
5. PR #25 HC06：允许拖动调整预览、时间轴和编辑区大小。

这些是已验收PR中的非阻断改进，不应被伪称为本轮已修，也不修改已合并PR历史。后续应单列交互任务，由用户决定优先级。

PR #27除CodeRabbit状态外尚无人类评论；HC07/HC08均仍未通过。
