# DU-03 d7755ff证据汇总

- 真实页面评估和选段各一次Qwen成功，合计25849 total tokens；刷新活跃重放0新增调用。
- 首次渲染在ASR/FFmpeg前因浮点/整数微秒往返失败，无Artifact；失败与原始计划均保留。
- 产品修复 `d7755ff11d519b9348a6fb94fccfa2bcb163d5b4`，独立Reviewer签署并做真实篡改矩阵。
- 新增真实FFmpeg回归修复前失败、后通过；全量157项+9子测试，0 skip。
- 当前仍待Worker加载修复并执行正式S1重试；真实ASR、成片、完成后应用缓存、S2和HC-03未通过。

文件：`real-render-failure.md`、`review.md`、`commands.log`、raw。证据无Key、Cookie、本地账号密码、Base64或整段媒体。
