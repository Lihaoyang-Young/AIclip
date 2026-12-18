# DU11 独立主审证据摘要（2026-12-18）

状态：**FAIL / 退回修复。** 固定目标 `c71f46c4e312006ce648e78a50b97250aa168361` 存在 3 项 High 和 2 项 Medium 发现；详见 [review.md](review.md)。本结论仅针对固定技术范围，不签真实 Provider、HC10、HC11 或第三阶段完成。

## 固定对象与边界

- diff 基线：`e61e4481f7ad60d029c9b9abdb65c8c3461e7f23`；目标：`c71f46c4e312006ce648e78a50b97250aa168361`；merge-base 与基线一致。
- 独立分支 `review/phase3-du11-20261218`，独立 worktree `AIclip-du11-review-20261218`。未改 Developer 产品代码、旧证据、main 或远端。
- 阅读了任务、R043–R049、AT043–049、G-01–G-08、C06/C07/C09、DU11 实际架构、PR27/28 交接、Developer 原始日志及完整 63 文件 diff；生成 OpenAPI/TS 用语义与再生成审计。
- Windows / Python 3.13.14 / Node 24.22.1 / npm 11.19.1 / FFmpeg 9.0.2 / Chromium 1280×800。
- 没有真实/付费 Provider 或 ASR 调用。所有任务 ID、usage、候选均来自 fake 或 loopback；实际费用未知，许可仍为 `provider_terms_unverified`。

## 独立实测

| 项目 | 实际结果 | 原始证据 |
| --- | --- | --- |
| `tests/p3/test_du11.py` 全量 | 12 passed / 0 failed / 0 skipped | [log](pytest-du11.log) |
| OpenAPI/Job/Timeline/DU01/02/03/05/06/08 受影响合集 | 67 passed / 0 failed / 0 skipped（含上述12项，不重复计数） | [log](pytest-affected.log) |
| Web typecheck + unit + production build | 23 files / 137 tests passed；类型和构建通过 | [log](web-check.log) |
| 官方 DU11 Chromium + Vite/Uvicorn/Worker/FFmpeg | 1 passed；专用16611/18611/19611；全部停止 | [log](e2e-du11.log) |
| Reviewer 后端边界探针 | **5 passed / 6 failed**；红项对应 R11-01～04 | [final log](review-probes-final.log) |
| Reviewer Provider 离线边界 | 8 passed；HTTP 全替换，无网络 | [log](provider-boundaries.log) |
| Reviewer 持久状态/素材库 Chromium 探针 | **1 failed**；busy 结束后仍为 adopting/素材库0，刷新后素材库1 | [final log](e2e-asset-panel-final.log) |
| OpenAPI / generated TS | 46 paths；旧路径/定义无删除或改写；TS再生成无diff | [audit](openapi-diff-audit.log)、[check](openapi-check.log) |
| 文档静态检查 | 62需求、14 DU、1320活动链接通过 | [log](check-phase3.log) |

Reviewer 未独立执行全仓 pytest；Developer 在固定目标中保存的 `pytest-full.log` 仍只到 46%，因此本报告不声称全仓通过。没有 skip 被当作通过。

## 发现摘要

| ID | 严重度 | 实际结果 |
| --- | --- | --- |
| DU11-R1-01 | High | adopt/discard/cancel 的响应状态被后续旧 payload 写回：adopted→adopting、discarded→ready_for_review、cancelled→queued；舍弃后采用实际返回200并插入联动Clip |
| DU11-R1-02 | High | 已提交任务查询未知后关闭总开关，原任务对账变成 failed/generation_disabled，无法正常查询/恢复 |
| DU11-R1-03 | High | Provider 查询途中取消，最终 Job=cancelled 但 request=ready_for_review 且发布候选，违反取消/对账状态一致性 |
| DU11-R1-04 | Medium | Asset 已提交、request candidate 指针未提交时崩溃，原 task 对账后同一请求产生2个候选Asset；submit仍为1 |
| DU11-R1-05 | Medium | 采用后实时素材库仍为0，API已有generated Asset；仅页面刷新后才显示1及AI来源 |

## 已确认可用的局部行为

- 会话/CSRF/owner 的现有测试与独立探针通过；auto 不自动授权、授权/策略重放不重复 submit、通用 generation retry 禁止、排队后关开关阻止 submit。
- 指纹独立按规范 JSON 重算一致，覆盖 prompt、负向提示、用途/mode、参考ID+hash、Timeline ID/revision、目标、provider/model、regeneration_of。
- 空文件、垃圾字节、错误尺寸、错误时长均 `invalid_media`，未登记 Asset；真实 FFmpeg 导出、采用后 undo、丢失采用响应不重复插入的既有测试通过。
- Provider 离线能力声明、URL/task ID/下载大小边界 8 项通过；未据此推断真实 DashScope 账号能力。
- 候选与采用按钮的 `toBeInViewport` 是真实 Chromium 断言，未新增测试代滚；AI候选/非实拍与用量文案实际可见。

上述局部通过不抵消独立红项。

## 媒体与截图

- Developer 与独立 E2E 的 MP4 均为 54,928 bytes，SHA-256 `dc494fbe9bacc4afdb8cc26560e84106538df652f1160a951dd4bdc3ca8e59e6`。
- H.264/yuv420p、1280×720、30fps、60帧、2.000000秒；AAC 48kHz 立体声、2.000000秒；两次 `ffmpeg -xerror ... -f null -` 均 exit 0。
- 实际打开 Developer 候选/关开关截图、独立对应截图、采用前后素材库截图，以及导出起/中/末帧。画面为预期合成 navy 测试内容；这不是创作质量或真实 Provider 人审。
- 规格、解码、hash 见 [媒体清单](media-manifest.json)、[hash清单](media-file-hashes.json)及两份 probe/decode 文件。

## 未运行与限制

真实 Provider submit/query/cancel、真实 request ID/账单/条款、图生/首尾帧及 AT048 各用途采用、全仓 pytest、非 Chromium 浏览器、服务器/POSIX/UNC/2小时、HC11 均未执行或未通过。DU10 的公开 HC10 仍未签；进入 DU11 只是用户明确顺序例外。

最小修复方向、逐项复现和所需复查见 [review.md](review.md)。修复后必须针对新固定提交重跑本目录红色探针、官方 DU11/E2E 和受影响累计回归。
