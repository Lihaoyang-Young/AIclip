# 独立 DSP 工程审查摘要

**结论：退修，模块不通过；不是 DU07/R07/AT030/AT031/HC07 通过。**

目标 `feat/phase3-du07@f3492b6af78f26bc59a1a1865d587ee0c8009c3c`，产品 `be719296`，D1 `3032358`，基线 `659497f`。隔离目录 `AIclip-recovery-du07-review-20261216`，分支 `review/phase3-du07-dsp-20261216`；未提交、未 push、未改产品/正式测试/共享文档/旧工作区。

## 实际结果

- 正式 42 项：**42 passed，188.84s**（6 纯函数、36 真实 FFmpeg/工程）。
- 新增独立 20 项：**5 failed / 13 passed / 2 skipped，77.59s**。符号链接因 Windows 权限 `1314` 未能创建，未绕过。
- 关键反例复跑 9 项：**5 failed / 4 passed，11.43s**；96 条原始子进程命令见 `followup-raw-commands.jsonl`。
- 120s / 5760000 帧真实线性处理成功：46.43s，staging 48974166 B、2 文件、最多 2 子进程，采样同时父+子工作集峰值 153407488 B；**未跑 2h，不外推通过**。

## 需修复

| ID | 严重度 | 事实 |
| --- | --- | --- |
| DSP-R001 | High / 阻断 | AAC 第二目标被真实文件锁占用，发布失败时 PCM 已替换成 384092 B 新文件，旧 AAC 保留；两个 replace 不是成对原子发布。 |
| DSP-R002 | High / 阻断，输入并发变化条件下 | 预检后换源仍签旧 hash 的 target_met；1s→30s 源变化使 489786 B 配额先写出 11520118 B 才失败，不能保证硬预算。 |
| DSP-R003 | Medium | 1001 位整数在 config/timeout/keyframe 引发 OverflowError 而非契约异常。 |

I03 的提交窄窗取消观察并入 R001，不额外声称“任何原子提交点之后取消都必须抢占”。普通双流比较的取消/超时确实回收两个真实子进程和全部读取线程，真实渲染中取消亦清理成功。off/旁路/短音频/多率 mono-stereo/JSON/高频 true-peak 安全失败已复测。

完整定位、复现值、适用前提、影响、修复要求和未运行项：[report.md](report.md)。命令：[commands.log](commands.log)。正式完整日志：[formal-02.log](formal-02.log)；新增首轮：[independent-01.log](independent-01.log)；重复反例：[followup-01.log](followup-01.log)；原始向量/命令/换行 hash 审计：[original-audit.json](original-audit.json)。

`allow_dynamic` 仅模块能力门，不是最终单次用户授权；所有产品集成、真实创作效果、累积产品回归与 HC 未验收。普通 `run_tool.communicate` 的 stdout/stderr 尚无硬 cap 是静态剩余观察，本机大 tag 样本未复现超 cap，不冒充新增实测缺陷。
