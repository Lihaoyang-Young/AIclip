# DU07 / HC07 Low F01：独立 R3 复查摘要

状态：**固定增量 PASS；DU07-HC07-R2-F01 独立关闭；无新发现、无阻断。** 不签 HC07、Edge 人工、人耳、真实服务器或远端 CI。

## 固定对象

- R2 原提交：`c2a931885302e35fd28aa725182a6ddf6b05502d`（未改写）
- R2 整合：`e95776cf6b1c8b2bb4f7b636abfb193733f452d2`
- Low 修复：`f288562b6a4cf47b75d168a8b193339cf5274a0b`
- R3 目标：`16e43ff5b176beac8d83290826d7e037d7ea3a03`
- 完整报告：[report.md](report.md)
- 命令与退出状态：[commands.log](commands.log)

## 修复核对

- 产品 `NormalizationConsent` reveal effect 由 `[]` 改为 `[scope]`，初次挂载及异步 scope 展开后均执行自己的 `scrollIntoView({block:"nearest"})`。
- 正式 HC07 helper 删除测量前 `dialog.scrollIntoView({block:"start"})`，改为等待 scope 可操作后直接测量；没有测试代滚。
- 增量仅 2 个前端文件；未改授权 purpose/token、revision/CAS、DSP/AAC、响度目标，未放宽视口、尺寸、媒体或旧成片断言。
- 已读取 R2 原始 F01 探针及 Developer 首红 **759>701**、修复日志和尺寸 JSON。

## 本人独立实测

| 项目 | 结果 |
| --- | --- |
| 完整 `npm run check --prefix web` | typecheck/build 通过；**21 files / 125 tests passed**，exit 0 |
| 正式严格 HC07 E2E（无辅助滚动） | **1 passed / 47.3s**，exit 0 |
| 正式 DU07 + R031 E2E | **2 passed / 33.9s**，exit 0 |

无辅助滚动时的独立尺寸：

| 视口 | dialog bottom | body | actions |
| --- | --- | --- | --- |
| 1440×700 export | **674px** | 240px | 41px |
| 1100×700 export | **675px** | 240px | 41px |
| 360×640 export | **567.28125px** | 302px | 80px |
| 360×640 preview retry | **640px** | 233px | 119px |

直接重试、动态 preview/export、旧成片保护均通过。动态媒体各 564 AAC packet、576000 samples、PCM 最大差 0；成功后再次失败时旧成片 API/交付页均 HTTP 200，315439 字节一致。独立 loudnorm 为 -16.03 LUFS / -1.12 dBTP。

## 边界

未运行全量 Python、全量 Playwright 或远端 CI；未做 Edge、人耳、真实服务器或付费 Provider 验收。后续仍需修复后远端 CI 和同一 HC07 人类复验，不进入 DU08。
