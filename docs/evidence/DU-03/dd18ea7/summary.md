# DU-03 当前证据汇总

状态：**离线工程 Developer + 独立Reviewer R2通过；真实Qwen/ASR验收阻塞；HC-03未执行；DU-03未完成。**

## 版本与环境

- DU-03开工基线：`dc2358d79506c831b2f81ef4aa9c48450ee8fb6f`（HC-02已通过，但PR #19未合并）。
- 当前固定提交：`dd18ea7a668462f33554dc6246013ac06511d049`；分支 `feat/phase3-du03`，未push。
- 环境：Windows、Python 3.13.14、Node 24.22.1、FFmpeg 2026-10-22、Chromium；pip check无依赖冲突。
- 样例：FFmpeg现场生成的合成视频/WAV及本地HTTP Provider；真实S1/S2没有新执行。模型/费用：真实调用未执行，不能填0成本；本地子代理计费不属于产品模型用量。

## 已交付并实测的真实工程入口

React上传视频/音频→FastAPI持久评估→creation/cut批准→独立Worker→原片FFmpeg粗剪→完整校验→Range预览/下载。包含三模式、custom prompt、缺口/补拍、Asset绑定、字幕/原声、配乐/淡黑、失败重试、取消、崩溃恢复、删除与对账。

最终Reviewer复测为153项后端+9子测试、28项前端、12项E2E全部通过，0 skip；详见 `review-r2-closure.md` 及其raw日志。历史失败、修复和复审链分别保留在 `../bc7ca84`、`../2408524`，没有删除失败或放宽断言。

## 当前必须完成的下一步

由授权人员在运行环境中提供新的有效 Alibaba/DashScope 配置（不读取旧Key、不把Key写入聊天/证据），再按 `../dc2358d/samples.md` 执行真实S1/S2、ASR、调用计数、完整解码及人工音画验收。完成后仍需核对全部AI门槛，才能决定是否进入唯一HC-03。

当前没有真实模型结果，不能生成HC-03通过结论，也不能启动DU-04。
