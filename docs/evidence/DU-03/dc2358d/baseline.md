# DU-03 开工基线

日期：2026-12-14。状态：D-03-1基线与[实施契约](contract.md)已核对，[样例](samples.md)已在运行前冻结；不代表DU-03任何真实业务用例已通过。

## Git与进入条件

- 分支：`feat/phase3-du03`。
- 开工HEAD：`dc2358d79506c831b2f81ef4aa9c48450ee8fb6f`，与本地Tag `du-02-human-approved` 一致。
- 建分支前工作区干净；当前变更仅为DU-03状态/决策与本证据。
- DU-02已通过Developer、独立Reviewer、HC-02和最终远端CI。人类结论：[PR #19评论](https://github.com/Lihaoyang-Young/AIclip/pull/19#issuecomment-7689665095)。
- `origin/main` 仍为 `b0b855147d97ed91a43ec04d5f7f244f0d148335`；DU-02 PR #19尚未合并。因此本基线是已验收DU-02 HEAD，不冒充main。
- 第二阶段固定计划基线、历史Tag和 `history/**` 原始字节保护不变。

## 实际环境与基线复测

- Windows；Python 3.13.14；Node 24.22.1；npm 11.19.1。
- FFmpeg/FFprobe：`2026-10-22-git-bf0e831606-full_build-www.gyan.dev`。
- 本地全量：**100 passed、9 subtests、0 failed、0 skipped**，37.18秒；1项既有Starlette TestClient弃用警告。
- 前端：TypeScript、2文件**22/22**组件测试、生产构建通过，无skip。
- pip check：无依赖冲突。
- DU-02通过时HEAD与最终收口HEAD的远端CI分别见 run `49223446420`、`49228187009`；本DU不会把历史CI当作新功能CI。

原始输出：`raw/baseline-pytest.log`、`raw/baseline-pytest.xml`、`raw/baseline-web-check.log`。

## 已知边界与阻塞

- 当前第三阶段只有DU-01/02的8条真实API路径；上传、真实分析、ASR、Job执行、渲染和下载API尚未实现。
- DU-03必须交付真实React上传→评估→确认→FFmpeg粗剪→预览下载，以及持久Job、取消、重试、重启中断和上一成功成片保护。
- HC-03前必须累计补齐DU-02的AT-004真实素材/Range/Job/下载越权、AT-005真实运行Job停止/删除/晚回包、AT-006真实分析计数与缓存失效，并回链DU-02证据。
- 阿里Qwen/ASR新授权配置尚未提供；不读取、恢复或记录旧Key。真实模型路径在配置可用前保持阻塞，不以Mock、历史输出或固定计划冒充通过。
- 第二阶段创作质量Issue #14/#15仍归DU-10；可解码不等于质量通过。
- Firefox/WebKit、生产部署和真实服务器均不在当前已通过范围内。

## 子代理Provider记录

两个OpenCode free Flash探索会话均返回 `Free usage limit reached`，未产出盘点、未产生业务模型调用。负责人随后明确授权DU-03必要子代理使用官方 `deepseek/deepseek-flash#max`，清单价输入$0.15/M、输出$0.60/M、缓存读$0.003/M。实际账单/用量未读取，不虚构金额。该授权不包含阿里Qwen/ASR配置。

原始记录：`raw/subagent-free-limit.log`；决策见 `docs/DECISIONS.md`。

## 恢复

只读回到开工基线可使用 `git switch --detach du-02-human-approved`；不要在含未提交工作的检出上强制reset。DU-03后续状态以活动任务、ROADMAP和本目录后续证据为准。
