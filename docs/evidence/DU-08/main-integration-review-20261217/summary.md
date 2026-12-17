# DU08 / main 整合独立 Reviewer 摘要

**结论：PASS。固定 `2af8a0a63c6e355aaaac59ffdb9442ab40ff432c` 的 DU08 / HC07-main 整合技术范围无阻断发现；发现 ID 列表为空。** 不签 HC08、人耳/创作质量、真实 Provider/ASR、真实服务器、远端 CI 或第三阶段，不授权 merge/push/DU10。

- 独立树：`AIclip-du08-main-review-20261217`；分支：`review/phase3-du08-main-integration-20261217`；仅新增本证据目录。
- 七个冲突同时保留规划页、Timeline 渲染预览超集、DU07 音频提示与 DU08 扩展画面；PR29 授权布局/retry、DSP 模块和正式 HC07 文件与 main blob 相同。
- OpenAPI 真实重建 33 paths，生成 TS 幂等无 diff；相对 main 所有路由定义和 securitySchemes 相同，仅 14 个预期 DU08 Schema 变化；purpose/token/retry/revision/CAS 关键 Schema 不变。
- 预检成功由产品 reveal 确认区；失败在转场按钮同一操作区显示并 reveal。官方 DU08 E2E 使用 `toBeInViewport`，无测试代滚，未删改弱既有断言。
- 原 R2 三项修复源码 blob 未变；原反例＋扩展 **6/6**、protection60 **1/1** 复跑通过，所有历史/本轮首败保留。

## Reviewer 实测

| 检查 | 结果 |
| --- | --- |
| 完整 Web check | **21 files / 131 tests passed**，typecheck/build 通过 |
| DU08 后端全量 | **8 passed**，44.09s |
| DU07＋R030＋R031 全量 | **42 passed**，246.40s |
| DU05/DU06 契约＋DU09 后端 | **56 passed**，49.96s |
| 正式 DU06/07/08/09 E2E | **12 passed**，2.5m；专用端口前后 0 listener，reuse=false |
| 原 R2 反例/扩展/protection60 | **6＋1 passed** |
| OpenAPI/TS/docs/媒体 | OpenAPI 33 paths 与 TS 无 diff；独立媒体审计 PASS；54 Tag blobs、62 需求映射、14 DU、1219 链接检查通过 |

上述通过套件均 **0 failed / 0 skipped**；仅 FastAPI TestClient 依赖弃用 warning。Reviewer 的 basetemp、probe PYTHONPATH、媒体脚本 ROOT 和复制链接首败均原样保留，修正仅限 Reviewer 环境/证据，不属产品失败。

## 独立媒体实核

本树 E2E 新媒体与固定 Developer 媒体逐字节同 SHA-256。preview/final 均 **105 帧 / 3.5 秒 / 168000 个 48k 立体声样本帧 / 166 AAC 包**；尺寸分别 **640×360 / 1280×720**，H.264/yuv420p。末包 pts 167936、duration 64、discard 960、呈现终点 168000；preview/final PCM 最大差 **0.0**。像素与联系表确认多层 PIP、旋转起中末、调色/模糊组合、2x 后 1 秒结束、淡白中间帧和晚段绿色不冻结。

完整证据、逐项位置/影响、首败和未运行边界见 [report.md](report.md)；命令与实际退出结果见 [commands.log](commands.log)；原始日志在 `raw/`，新媒体与截图在 `media/`。
