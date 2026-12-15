# DU-03 真实 S1 评估/选段通过与渲染失败

状态：**真实 Qwen 评估和选段通过；首次渲染因整数微秒往返问题失败；修复已获独立Reviewer签署。真实ASR/Artifact、S2和HC-03未完成。**

## 正式页面路径与真实调用

运行目录 `runtime/du03-real-acceptance/s1-20261215-03`，正式API/Worker、真实Chromium、冻结S1三素材和自定义prompt。项目 `1c4ec640-52c9-4915-b938-77aaaf217229`。三素材完整SHA-256、Range下载和原片round-trip均通过。

- 评估 `37a894ecd4c441269db52edfd241f771`：cached=false、provider_calls=1，creation revision 1；13258 total tokens，prompt 10725、completion 2533，约39秒。计划使用合法节点 `开场交代/活动经过/结果或收尾`，引用video_01 19秒后、video_02比赛、video_03比分结果。
- 页面刷新后以新幂等键重复同一活跃输入：HTTP 200、created=false、同Job、无第二个assessment、Provider调用不增加。这是活跃Job去重，不冒称应用缓存命中。
- 选段 `79722cfa4dcb4d26951614e6d4c6cc0a`：cached=false、provider_calls=1，edit revision 2；12591 total tokens。DashScope内部prompt缓存10752 tokens不等于应用结果缓存。两处BOUNDARY_ROUNDING，preferences为空。
- 获准片段：video_01 19.000000–24.024000；video_02 0.033367–23.033000；video_03 6.000000–16.000000。量化1141帧，预期约38.033333秒，与38秒目标相差1帧，在冻结2帧容差内。
- 两次Qwen均有provider_started/completed与usage，详见 `raw/provider-events.json`。请求ID未持久化；实际费用未知，不能填0。

## 首次渲染失败

渲染 `30e5a5cf13b7456b92e8dd27d02d6c9a` 仅created→claimed→failed，无ASR/FFmpeg/tool事件，无Artifact或半成品发布。原片与已批准计划保留。

隔离无网络诊断准确复现：FFprobe终点为 `24.023999999999997`，已批准API计划为整数微秒 `24024000`（24.024秒）。原 `_validation` 用浮点精确边界比较，误报TIME_RANGE。即便越过此步，raw Validator的浮点plan与持久微秒plan也需按统一时间域比较。

修复 `d7755ff11d519b9348a6fb94fccfa2bcb163d5b4` 的完整设计和回归见 `review.md`。真实raw plan修复后无网络预检：revision2、两处repair、无preference、完整微秒指纹相等。正式S1仍需Worker加载修复后整页重跑，本记录不是成片通过。
