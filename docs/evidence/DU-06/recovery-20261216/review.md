# 独立审查状态

本目录是新 DU06 Developer 的恢复/实现/自测证据，不是独立 Reviewer 报告。
本会话按明确指令不派子代理、不恢复旧 Reviewer 会话，不签 R06 或 DU06 通过。
独立 Reviewer 由主会话安排，须直接读取需求/验收、固定产品 SHA、双父 diff、
原始日志与真实媒体，复测正向、负向与当前仍开放的共享问题。

- 计划基线：`7bdbd350568eac7f90bbe74253e5bc8818bc9aea`。
- 本次恢复双父：`f2f187056889ee8fed1e712dd99b5c668bb487fd` /
  `5fbdd26774ea6bf8f42df3e1059464762c1ad30e`。
- 恢复合并：`e56736d97a2e762af8569767d5fb4ef4e30d584d`；
  最终候选以 summary 与 raw 命令元数据的固定 SHA 为准。
- 主会话 R2 提前发现原文只读拷贝见 [upstream-findings-early](upstream-findings-early.md)，
  SHA256 `53472171a231ba0ab84e69104fba6e2005a03a4793d39c760abde550778a8e7c`。
  DU05-R2-F01 / High / E6 的4180285候选已整合进c4460b3，
  独立R2仍待结论，不能由Developer或volume-only绿测签关闭。
- Windows 长路径上传 500 由主会话另分支处理；本分支没有修改 storage.py，
  未整合其修复前，即使默认 tmp_path 根回归全绿也不签该问题关闭。

真实付费 Qwen/ASR、目标服务器、Firefox/WebKit、人工听看和创作质量未复测。
loopback HTTP 与 FFmpeg 只证明本地工程路径，不能代替以上验收。

Developer最终工程回归：同c4460b3根295 passed/9 subtests、定向67、
web91/check、官方E2E21均通过。先前根代理并发500仍保留并交主会话，
独立Reviewer须核对它，不能只读取最终绿日志。实际值见[summary](summary.md)。
