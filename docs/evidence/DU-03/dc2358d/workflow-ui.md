# DU-03 React真实粗剪闭环

## 实现

- `WorkflowPanel` 提供真实目标、整数秒目标、auto/collaborative/fine模式、字幕/原声/淡黑设置、评估、CreationPlan/缺口、EditPlan clips/reason/preferences、批准、取消和失败/中断重试。
- 工作区从 `/workspace` 聚合真实Project/Asset/Job/Artifact/计划/对话；目标修改保存为版本化conversation，不把系统提示冒充模型回复。
- queued/running才轮询，AbortController丢弃旧响应；操作前后读取最新工作区，批准使用最新plan revision/hash和项目CAS。
- 操作期间禁用阶段导航，避免与后续Job创建交错。服务端对“同一计划+纯导航revision变化”安全重试一次，计划已变则拒绝旧任务。
- 交付页仅展示ready+Job succeeded+hash/size校验的Artifact；支持真实视频预览、下载和上一成功版本保留。
- E2E显式启动本地Node Provider与真实 `python -m server.worker`；该配置不属于生产或默认开发入口。

## 失败与修复

1. 首次E2E在素材页寻找只于剪辑页展示的计划正文；改为等待确认后切换阶段，产品状态没有失败。
2. 阶段导航后批准曾使用旧revision并409；改为操作前重新读取最新Workspace。组件测试验证操作前后刷新且API只写一次。
3. Node Provider未先解析JSON转义，未识别中文选段提示而返回评估结构。修正为JSON.parse后识别，恢复正式Worker复测。
4. 确认开剪时立即切换交付阶段，导航与Render创建发生CAS交错。修复前端busy导航保护及服务端同计划安全重试，不放宽CAS。
5. 没有删除既有用例、提高10人上限或以离线Provider宣称真实模型通过。

## 实测

- WorkflowPanel组件：完整评估参数、批准hash/revision、失败旧成片预览/下载和retry新attempt；前端累计26项通过。
- Chromium完整点击上传→评估→确认计划→确认开剪→真实Worker FFmpeg→预览→Range下载。
- 最终累计全量/前端/E2E原始输出见 `raw/ui-workflow-*`。
- 真实Qwen/ASR、S1/S2真实模型结果和HC-03仍未执行；当前证据为离线工程与真实FFmpeg/Chromium路径。
