# DU05-R2-F01 · D1 历史字幕恢复契约（Developer，待独立复审）

基线 `5fbdd26774ea6bf8f42df3e1059464762c1ad30e`。原 R2 脚本复制后仅修改 runtime 根目录；
`repro-first-red.log` / `rebase-first-red.json` 保留原缺陷实跑结果，原现场不修改。
本轮只修 R018/AT018、R022/AT022 累计历史恢复语义；不处理上传500。

## 映射与覆盖

- ASR 结果是 Asset 源坐标文本，不能把当前输出坐标的 Clip 复制到历史。
  每份历史快照按自身视频实例 ID、Asset、source_in/out、timeline_start、playback_rate、
  linked_group_id 独立求交并映射。不同实例不得合并；已删除或已换源的视频不能收到旧源字幕。
- 文本只来自校验后的实际 transcript。识别覆盖不等于字幕覆盖：成功识别的空白区间也算已处理；
  失败/未请求的区间不算。以实际 transcription_meta 成功 chunk 登记覆盖，无音源可登记已处理。
- 在 Timeline metadata 保存版本化源 transcript/识别覆盖与新增 cue ID，随不可变历史副本持久化。
  历史未覆盖区间明确列入 `legacy_subtitle_recovery_gaps`，`legacy_subtitles_pending=true`；
  已知部分正确映射，不补造缺失文本。导出仍409，用户在恢复到该历史后使用既有显式恢复入口，
  继续受当前开剪批准、CAS/lease/取消约束。undo/redo/GET 不调用 ASR。
- 下一次显式恢复合并已有源缓存，只纳入新覆盖部分的识别文本，不重复叠加旧字幕。
  同源 move/volume 及覆盖内 trim 不需要额外 ASR。不同 trim 区间/Asset 缺覆盖不能假标完成。
- 保留每份快照独立手写字幕、受保护文本/时间与显式删除，撤销仍只撤销其原操作。
  已非 pending 的旧快照不重复回灌系统字幕。恢复不是新 undo 步。

## 持久化与验证

不改公开请求/响应 Schema、SQLite DDL、主模型、默认端口或旧证据。旧快照和原始收据不修改；
新历史副本、栈引用、恢复快照/收据、授权失效与项目CAS均在同一短事务；任意写失败全回滚。
恢复不得更改上次成功 Artifact。必须实跑 move/trim/replace/delete undo/linked delete redo、
独立字幕与显式改字、同源多实例、成功空 transcript/失败覆盖、重启及故障回滚。
可导出状态做真实 FFmpeg 解码、时长（≤2帧）、VTT（≤1帧）、非字幕区色卡帧检查；
缺覆盖状态验证409，再通过显式恢复补齐并真实导出。旧 volume-only 与混合 Agent/授权回归保留。
loopback HTTP 只是工程测试，非付费 Qwen/ASR 正式验收；R2/HC05 未通过，DU05 未完成。
