# DU07 HC-07 同关卡修复：失败布局、直接重试与宽屏导出许可

状态：**独立 R2/R3 均 PASS，R2 的 Low F01 已在 R3 独立关闭，无新发现、无阻断。最终远端 CI 和组员 HC-07 复验仍未通过。PR29 保持开放，不合并。**

## 固定对象与范围

- 基线及人类复验 Head：`0d6dfab4969c780134db35ac4fe61c71678f2261`。
- 首轮固定产品/正式测试：`0bb829965762f821917a2e696f8d33636e708191`；独立 R2 目标为 `1fdbbf6a3a267cef54908054541db6da80b0fa04`。
- Low 修复产品/正式测试：`f288562b6a4cf47b75d168a8b193339cf5274a0b`；相对基线仍仅同一组 5 个前端产品/测试文件变化。
- 人类原始反馈与三项阻断见 [human.md](human.md)。
- 仅处理同一 HC-07 的预览失败布局、失败后无需刷新重试、宽屏导出许可和旧成功成片保护。
- 不修改 DSP/封装算法、响度目标、AAC 精确末包契约、OpenAPI、授权 purpose/token 单次语义；不进入 DU08/09/10。

## 首红证据

在修改产品前扩展 `web/e2e/du07-hc07.spec.ts`，以真实本地服务、Worker、Chromium 和 Windows FFmpeg 9.0.2 运行：

- `raw/hc07-r2-e2e-first-red-01.log` 是全局 FastAPI 0.162.0 导致的服务启动环境失败；随后改用项目既有 FastAPI 0.167.0 虚拟环境。
- `raw/hc07-r2-e2e-first-red-02.log` 是真实产品首红：1440×700 的重配按钮高 108px；1100×700 的失败详情不可见。数值和截图保存在 `first-red-media/`，自动失败上下文/trace 保存在 `raw/first-red-playwright/`。
- 原代码上的新增组件测试 4/4 通过，说明请求 busy 状态可以复位；这不抵消真实浏览器中面板不可见造成的交互阻断。

## 产品修复

1. `RenderedPreview.tsx` / `styles.css`：顶部状态与主按钮使用可换行工具区；失败详情和重配按钮使用独立反馈区；不再落入固定高度 Grid 的隐式行。预览容器可纵向滚动，文字和按钮不收缩成竖条。
2. `NormalizationConsent.tsx`：许可面板在挂载及异步 scope 展开后滚动到最近可见位置，只改变可见性，不改变授权状态或范围；关闭 Reviewer 的 Low F01。
3. `styles.css`：预览及时间轴内的许可面板禁止 flex 纵向压缩；宽屏时间轴许可使用视口高度上限，正文内部滚动，操作区固定且按钮最小宽 80px；窄屏继续换行/单列。

## 回归覆盖

同一条正式 E2E 现在覆盖：

- 线性归一化真实失败后，在 1440×700、1100×700、360×640 测量状态、详情和重配按钮的可见性、尺寸与二维矩形不重叠。
- 不刷新、不用另一个快捷按钮，直接再次点击主“渲染低清预览”，重新读取范围、勾选动态、单次授权并成功生成新 Job。
- 1440×700 与 1100×700 导出许可的对话框边界、正文高度、动态勾选可达性、固定操作区及全部按钮尺寸；随后检查 360×640。
- 动态 12 秒 preview/export 的精确 AAC 包、decoded/presented 样本数和 PCM 一致性继续原样断言。
- 成功导出后再发起线性导出并真实失败；检查 `last_success_artifact_id` 不变、旧下载 URL 字节一致、交付页仍指向并可下载旧成功成片。

## Developer 实测结果

| 检查 | 实际结果 | 原始证据 |
| --- | --- | --- |
| 新综合真实浏览器场景，Windows FFmpeg 9.0.2 | **1 passed / 44.1s**（场景31.8s） | [日志](raw/hc07-r2-e2e-fix-03.log) |
| DU07既有＋R031＋新综合累计E2E | **3 passed / 1.2m** | [日志](raw/du07-e2e-cumulative-01.log) |
| Low首红：正式E2E禁止辅助滚动 | 原产品稳定复现 **759 > 701** | [首红](raw/hc07-r3-no-helper-first-red-01.log) |
| Low修复后严格综合E2E | **1 passed / 46.5s**，测试不辅助滚动 | [日志](raw/hc07-r3-no-helper-fix-01.log) |
| Low修复后DU07＋R031＋严格综合累计 | **3 passed / 1.1m** | [日志](raw/du07-e2e-cumulative-r3-01.log) |
| 完整Web typecheck、单测、生产build | 首轮及Low修复后均为 **21 files / 125 tests passed**，build成功 | [首轮](raw/web-check-after-01.log) / [Low修复后](raw/web-check-r3-01.log) |
| 旧产物保护＋动态单次授权后端定向 | **2 passed / 13.82s / 0 skip**；1个既有Starlette弃用警告 | [日志](raw/backend-artifact-authorization-01.log) |
| 文档、历史、ID和链接检查 | 通过 | [日志](raw/docs-check-after-01.log) |

最终浏览器数值：

- 1440×700导出许可：dialog高315、正文240、操作区41px，面板底659px；1100×700同为正文240、操作区41px，面板底639px。两者的正文、动态勾选、全部操作按钮与横向溢出断言通过。
- 1440×700、1100×700、360×640失败状态/详情/重配按钮均可见，宽度与二维不重叠断言通过；从主按钮直接重试并完成动态预览，无刷新。
- 动态preview/export各564包、末包512/discard512、decoded/presented576000，PCM最大逐样本差0；授权ID不同，既有精确AAC断言原样保留。
- 成功导出后再真实失败，`last_success_artifact_id`保持原值；旧成片API和交付页下载均HTTP200，315439字节逐字节一致。

原始截图、尺寸JSON、媒体和旧成片保护结果见[首轮最终媒体清单](fix-03-media/du07-hc07-metrics.json)及[旧成片保护](fix-03-media/du07-hc07-old-artifact-safety.json)。

## 独立 R2 与 Low 闭环

- [独立 R2 报告](../hc07-layout-retry-r2-review-20261217/report.md)：固定目标 `1fdbbf6` 工程PASS，无阻断，1项Low；独立原提交 `c2a931885302e35fd28aa725182a6ddf6b05502d`，整合提交 `e95776cf6b1c8b2bb4f7b636abfb193733f452d2`。
- Low F01 的 Reviewer 原始负向探针和 Developer 正式首红均保留。`f288562` 只增加 scope 更新后的 reveal，并移除正式 helper 的代滚；没有放宽任何视口、尺寸或媒体断言。
- 最新严格场景实测：1440×700 面板底674px、1100×700底675px、360×640底567.28125px；正文分别240/240/302px，操作区41/41/80px。见[严格场景媒体与尺寸](r3-fix-media/du07-hc07-export-consent-wide-1440.json)。
- [独立 R3 报告](../hc07-layout-retry-r3-review-20261217/report.md)：固定目标 `16e43ff5b176beac8d83290826d7e037d7ea3a03` 增量PASS，F01独立关闭，无新发现、无阻断；Reviewer原提交 `4feaa6fdfccd031b8d3e376cf57954c2adbe8cb4`，整合提交 `874f6ff6d5f732408c4789e47af4c4af51010c54`。
- R3独立复测完整Web125、严格HC07 E2E 1及DU07/R031 E2E 2通过；未运行全量Python/全量Playwright，最终覆盖以即将运行的完整远端CI为准。

## 限制与后续

完整命令和中间失败见 [commands.log](commands.log)。Chromium不是组员Edge实测，合成媒体不代替真实校园对白/音乐听感；Developer结果不代签独立Review、远端CI或HC07。真实服务器、付费Provider、全平台/全播放器仍未验。只有组员明确回复“HC-07验收通过”后才可考虑合并；当前不进入DU08。
