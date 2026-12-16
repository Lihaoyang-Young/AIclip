# DU07 DSP 独立 R2 摘要

**退修，模块R2不通过；不签DU07/AT/HC。**

固定HEAD `65f0d13964da3d8d6f7d8a6daac2ebfff400705b`，产品 `d7b6123b649088c85ee61be553bb4396b7ce45b4`。新worktree `AIclip-recovery-du07-r2review-20261216` / 分支 `review/phase3-du07-dsp-r2-20261216`；未改产品/正式测试/共享文档/原R1，未提交push。

- 亲自正式42 + 新81 + 原Reviewer迁移31/2skip：**154 passed / 2 skipped，567.04s**。
- 新增独立首轮：**7 failed / 14 passed**；重复加真实旧AAC补验：**8 failed / 14 passed**。
- 原R001/R002指定反例实质修复确认；R003关闭。v2旧文件/源只读整体保证仍被以下新增阻断打破：

| ID | 严重度 | 事实 |
| --- | --- | --- |
| DSP-R004 | High | Windows guard接管已有 `.audio.lock` 并delete-on-close；真实源同名时返回media_unreadable后原片已被删除。 |
| DSP-R005 | Medium | resolver接受错/缺hash、samples=false、同长损坏媒体，只按字节数认定pair。 |
| DSP-R006 | High | AAC hint与派生reference碰撞，target_met后覆盖旧实际可解码AAC为JSON。 |
| E001 | Medium/打包 | 固定65f0d13文档检查7处缺链接；主archive补齐7个原上下文附件经hash核对，但不是当前固定SHA自行通过。 |

并发reader、提交前/后deadline、真实新目的地锁/引用只读/进程退出、source冻结及硬配额/高日志边界均亲测。独立M4A box与原生mux解码对照7个极短/包边界N全部逐字节相同。1s/30s/180s实测保留，未跑2h；符号链接1314仍2skip；POSIX/断电/公网/播放器产品兼容未验收。

完整定位、原始值、适用前提、迁移等强分析、修复要求和未运行项：[report.md](report.md)。
首红：[extra-01.log](extra-01.log)；重复/增强：[extra-02.log](extra-02.log)；完整集合：[suite-01.log](suite-01.log)；
文档失败：[docs-check-fixed-01.log](docs-check-fixed-01.log)；命令：[commands.log](commands.log)。
