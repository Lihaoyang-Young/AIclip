# DU-07 · HC-07 人类验收记录

本DU唯一常规Human Checkpoint；首次失败修复后复验同一HC07，不新设常规关卡。

- 首次验收commit：`586cb04e9371f3bb5e21986bfd82e4608b0d645b`。
- 人类验收者：组员`yi-1127`；反馈时间2026-12-17 02:37:16 UTC（02:42后续恢复说明）。
- 环境：Windows，FFmpeg/FFprobe9.0.2。
- 人类原文：[HC07暂未通过](https://github.com/Lihaoyang-Young/AIclip/pull/26#issuecomment-7793024895)、[恢复及禁止提前合并要求](https://github.com/Lihaoyang-Young/AIclip/pull/26#issuecomment-7793123418)。

## 首次实际体验与结论

人类明确反馈交叉淡化和音乐自动避让听感正常，但以下两项阻断：

1. 两段约5/6秒有声视频、原声交叉淡化1秒、12秒配乐音量2、默认避让、revision9；允许动态限幅后低清预览报`invalid_artifact`“归一化成片AAC包时长/起始pts不符合要求”。独立12秒AAC首包PTS-1024，末包duration512/discard512。
2. 小窗口中保护列表与风险说明溢出，文字对比不清；失败状态文字和配置按钮挤成竖排。组员只能临时改构建样式后继续。

**结论：不通过，返回DU07修复。** 这不是Developer自签，原始评论已保存于[pr26-comments.json](raw/pr26-comments.json)。

## 修复后复验

- 固定产品修复：`8fa14533a84b219955e177c0389a3825df870d4b`。
- Developer/独立Reviewer工程证据：见[summary.md](summary.md)及后续独立review链接。
- 实际复验入口：[HC07_RECHECK_20261217.md](HC07_RECHECK_20261217.md)。
- 人类复验者、时间、素材类型、听感和UI观察：**待组员在新PR填写**。
- 复验结论：**未执行 / HC07仍未通过**。CI、AI审查、合成音频数据均不代签。
- 只有组员在新PR明确回复“HC-07验收通过”才可由授权人考虑合并；当前禁止合并和自动合并，不进入DU08的新工作。
