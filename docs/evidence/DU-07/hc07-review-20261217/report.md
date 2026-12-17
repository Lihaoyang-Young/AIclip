# DU-07 HC07 修复独立 Reviewer 报告

## 结论与签字边界

- 固定工程目标：`8fa14533a84b219955e177c0389a3825df870d4b`（`8fa1453`）。
- 独立审查分支：`review/phase3-du07-hc07-20261217`。
- 独立 worktree：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-hc07-review-20261217`。
- **结论：PASS，无阻断发现。仅签署 `8fa1453` 本次 Windows 本地工程修复。**
- 不签署：远端 CI、HC07、人耳听感/创作质量、真实服务器部署、完整 R030/R031 或完整第三阶段。本报告不是 Human Checkpoint 记录。

## 独立读取与基线核对

已直接读取：

- `tasks/DU-07.md`；`docs/PRD.md` P3-R030/R031；`docs/ACCEPTANCE.md` G-01～G-08、P3-AT030/AT031。
- `3aec742..8fa1453` 完整 diff，保存于 `raw/3aec742-to-8fa1453.diff`。
- PR26 评论 `7793024895`（Windows 9.0.2 动态预览 `invalid_artifact` 与窄窗口授权 UI）和 `7793123418`（从最新 main 恢复完整 DU07、开新 PR、HC07 明确通过前不得合并），原始 API 响应在 `raw/pr26-comment-*.json`。
- Developer 原始首红、迭代及成功日志；它们只作回执，不作为本次通过的替代。

完整性实测见 `raw/source-integrity.log`：

1. `3aec742` 的 parent 是回退提交 `ecdddc86408fbdbdbff81e2fa3ce07ce601b63be`。
2. `3aec742` tree `f5bb8f5c81de0e72524750e5dd045fc779b85aa3` 与 PR26 固定 `586cb04` tree 完全相同，`git diff --exit-code 3aec742 586cb04` 返回 0，确认完整恢复而非仅增量补丁。
3. `8fa1453` parent 为 `3aec742`；修复 diff 恰好只有预期 8 文件：渲染校验、2 个后端测试、3 个 E2E、授权组件和 CSS。
4. `server/audio_dsp.py` blob `67ba720c...`、`server/audio_dsp_mux.py` blob `5717745c...` 在恢复与目标提交中完全一致，DSP 未改。
5. Reviewer 未修改产品或正式测试；`git diff --name-only` 在证据写入前为空，所有新增内容均位于本证据目录。

## 工具链与隔离

- Windows；锁定 Python `3.13.14`：`C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-phase3-du05\.venv\Scripts\python.exe`。
- 所有 Python 运行的 `PYTHONPATH` 均为本 review 树。
- FFmpeg/ffprobe：`9.0.2-full_build-www.gyan.dev`。
- GyanD ZIP 实测 SHA256 `759d0a9831c436a0eb331ad36f236c06cb04aaa0005da46571f0e9d3d9206f6b`，与给定官方值完全一致。
- Node `v24.22.1`，npm `11.19.1`；在本树 `web/` 执行 `npm ci`，134 包按锁安装，0 vulnerabilities。
- E2E 专用端口：Web `35173`、API `35180`、本地离线 Provider `35191`。配置中三个 `reuseExistingServer` 均为 `false`；运行前后六次数值检查均为未监听，端口已清理。
- 未读取 `.env`、旧 Key 或私有媒体；未调用付费 Provider。E2E 仅使用测试生成的合成媒体与本地回环离线 Provider。

## 独立实际运行

| 项目 | 实测结果 | 原始证据 |
| --- | --- | --- |
| R031 后端定向 | **10 passed, 21 deselected, 1 warning, 49.82s** | `raw/backend-targeted-902.log`、`.xml` |
| 新 HC07 E2E 整条 | **1 passed (1.1m)**，测试本体 43.3s | `raw/e2e-hc07-902.log` |
| 授权/预览三组件定向 | **3 files / 21 tests passed** | `raw/frontend-targeted.log` |
| 完整前端 check | typecheck、**21 files / 124 tests**、production build 全过 | `raw/web-check.log` |
| 独立 AAC 严格性探针 | **20/20 passed** | `raw/validation-audit.json`、`.log` |
| 独立媒体解码/包/PCM/截图审计 | 全部断言通过 | `raw/media-audit.json`、`.log` |

后端 10 项实际包含：2 个合法末包形态（full `1024 + discard256`、trimmed `768 + discard256`）、6 个非法末包值、原动态拒绝/单次授权/不可重放/旧产物保护路径、真实 12 秒动态 preview/export 路径。deselected 是 `-k` 选择结果，不是 skip。

## AAC 精确性与授权/旧产物保护

代码审查和独立负向探针确认：

- 仅允许末包 `1024`（配合精确 discard）或 `1024-expected_discard` 两种形态；`0/1/767/769/1023/1025` 在 96000 样本样例中均仍被 `422 invalid_artifact` 拒绝。
- 其他包仍必须 `duration=1024`；首 PTS `-1024`，后续 PTS 每次严格增加 1024；首包 priming/skip、stream `initial_padding`、`duration_ts`、末包 discard、中间包 skip/discard、包数均严格。
- 完整解码样本数与 Timeline 精确值一致，且最终 AAC 解码 PCM SHA256 必须等于 DSP AAC 解码 PCM SHA256。PTS 跳变、priming 错、discard 错、包数错、final/source 样本数错、PCM hash 不一致均实测拒绝。
- 因而本次不是放宽为“任意短末包”，而是增加精确的第二种 muxer 表示，并用 presented endpoint、完整解码及 hash 共同约束。

原动态授权测试独立通过，覆盖：线性不可行时拒绝、scope digest 错误 409、export 授权不能用于 preview、授权消费后重用 409、普通 retry 不复制动态许可、旧成功导出字节仍完全一致。真实 12 秒后端测试与 E2E 均分别创建 preview/export 授权；E2E 实测两个不同 ID：

- preview：`norm-auth-f0fb36d29be44edda2bafc43`
- export：`norm-auth-4047e3e7452f4731b23eea50`

## 真实媒体审计（本 Reviewer 自己生成）

E2E 原始媒体及测试 metrics 在 `raw/e2e-hc07-media/`；Reviewer 另行从媒体调用 ffprobe/ffmpeg，结果在 `raw/media-audit.json`，不是只引用测试摘要。

| 实测项 | 低清 preview | 正式 export |
| --- | ---: | ---: |
| 尺寸 | 640×360 | 1280×720 |
| AAC / 采样率 / 声道 | AAC / 48000 / 2 | AAC / 48000 / 2 |
| packet count | 564 | 564 |
| first / last PTS | -1024 / 575488 | -1024 / 575488 |
| 末包 duration | **512** | **512** |
| 末包 discard_padding | **512** | **512** |
| presented_end_samples | **576000** | **576000** |
| 完整解码样本/声道 | **576000** | **576000** |
| decoded PCM SHA256 | `03087947b9cf89db4bcf68004320b3905f2bcc7ac1adfba2aa3615eefb233d20` | 同左 |
| 全音视频解码 | passed | passed |

preview/export PCM **逐字节一致**，E2E 浮点比较 `maxPcmDifference=0`；Reviewer 独立解码 hash 也一致。两者均实际走到 Windows 9.0.2 的 shortened-tail 分支，而非误走 full-tail 分支。

## 窄窗口 UI 审计

整条新 E2E 在 360×640 下实际覆盖并通过：

- 线性-only 失败状态及“配置本次归一化许可”按钮保持横排、在视口内可操作。
- 动态许可正文白底深色字、长 digest/Clip ID/受保护属性换行，无水平溢出。
- 保护列表可滚动；滚动后三个操作按钮仍可见；preview 与 export 两种用途分别确认。
- Reviewer 已实际打开本人生成的四张 PNG，而不仅检查文件存在。逐图观察与 hash 见 `screenshots.md`。

此项仅是工程/自动布局与可见性复核，不代替 HC07 的人类交互和听感判断。

## Developer 首红与回执（非独立通过依据）

`developer-receipts/` 保留：

- 修复前同版动态测试：1 failed / 17.66s；同版 AAC 探针为精确 96000 样本、末包 768 + discard256。
- UI 首红 `02`：对话框底 `950.96875 > 641`；迭代 `03`、`04` 分别为等待预览可见失败、预览 Job failed；最终 `05` 为 1 passed。
- 修复后 Developer 回执：后端定向 10、受影响后端 42、前端 124、既有 DU07 E2E 2、新 E2E 1 通过。

上述首红均保留并纳入审查，没有遗漏或用最终成功覆盖历史。

## Findings

**无。** 本次范围内未发现新的阻断或非阻断产品缺陷，因此没有需要列位置/repro/impact 的未决 Finding。首次 source-integrity PowerShell 包装命令因 Reviewer 命令构造错误退出 1、未生成日志；随后用更正命令完整重跑并通过，详见 `commands.log`，不属于产品失败。

## 未运行与保留事项

- 未独立机械重跑 Developer 的 42 项受影响后端组合及既有 `du07.spec.ts`/`du07-r031.spec.ts` 两条 E2E；只读取其原始回执。本报告不把它们写成 Reviewer 实测。
- 未跑全仓后端、远端 CI、真实服务器/公网部署或付费 Provider。
- 未做人耳试听，不签 HC07，也不声明 R030/R031 全部验收或第三阶段完成。
