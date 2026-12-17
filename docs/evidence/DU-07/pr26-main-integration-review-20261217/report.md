# PR #26 main 整合 / Linux AAC CI 修复独立复核报告

## 结论

**固定 PR #26 整合与修复工程范围通过，未发现阻断项；无新增 Findings。** 固定产品/正式测试 `1c0df21c80b3df4b16f8e601366e3b6bd4ca32df`（最终证据 HEAD `156374ef7ab95d4563199faa8e98234d10b1fa54`）已解决普通 merge `eb645059cfbdd1dfd621b17cecbfaa08c6027273` 的6冲突并保留 main 与 DU07；Linux AAC 根因是 CI Ubuntu FFmpeg 8.0.1 的默认解码尾部 padding 行为，工作流/文档固定经独立探针复现的 `n9.1-53-gc00b149001` 构建且未放宽任何精确样本/priming/discard 断言；DSP 两产品模块未改；POSIX 适配保留 Windows 原断言，仅两个声明限制的 NTFS 强制源写 fence 测试在非 Windows skip，其余采用真实 OS 故障/别名验证并已在独立 Linux 定向复跑通过。

**不签** HC07/人耳听感、真实服务器/2h/盘满/UNC/跨账号、真实 Qwen/ASR/付费 Provider、完整第三阶段；**不凭本地结果签远端 CI**（查询时远端 PR #26 `tests` 仍 `IN_PROGRESS`，见下）。

## 固定对象与绑定

- 原 PR #26 候选 Head：`8e1c05981bd0bfa2fd01ea84c05d1ef503db0a0d`
- main：`9ec9e06550a63e1cf5b7ad19084db2c75706b890`（PR #25 merge，包含已合并 DU05/06/DU09）
- 普通 merge：`eb645059cfbdd1dfd621b17cecbfaa08c6027273`，`git rev-list --parents -n1` 确认为双亲 `[8e1c059, 9ec9e06]`；`merge-base --is-ancestor` 对 main 与候选均为0；非 rebase/squash。
- 固定修复/整合产品+正式测试：`1c0df21c80b3df4b16f8e601366e3b6bd4ca32df`
- 固定证据 HEAD：`156374ef7ab95d4563199faa8e98234d10b1fa54`；`1c0df21..156374e` 的 `core/server/tests/web/contracts/.github` diff 为空，仅 `docs/DECISIONS.md`、`ROADMAP.md`、`RTM.md`、`tasks/DU-07.md` 与本次 Developer 证据。
- Reviewer 新隔离树 `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-pr26-review-20261217`，分支 `review/phase3-du07-pr26-20261217`，从 `156374e` 新建（创建前确认 worktree/branch/path 不存在）；仅自有证据目录与 ignored runtime / 自有 WSL 目录为 Reviewer 产物。Developer 树 `AIclip-du07-pr26-main-20261217` 与 WSL 克隆 `/home/lpp/aiclip-pr26-linux` 未写入。

## 实际读取 PR #26 评论

- 用 `gh api repos/Lihaoyang-Young/AIclip/issues/comments/7790203017` 实际读取评论并保存公开内容（无 token）`pr26-comment-fetched.json`：评论链接 <https://github.com/Lihaoyang-Young/AIclip/pull/26#issuecomment-7790203017>、作者 `yi-1127`、时间 `2026-12-17T00:15:33Z`。正文明确要求两项：
  1. 当前 `8e1c059` 与 `main` 有合并冲突且唯一检查跳过，要求同步最新 main、解决冲突并在 #26 重跑完整 CI；
  2. 基于本分支的 #27 Linux CI 有48失败/84错误，其中129项集中 DU-07，多次 `aac_sample_count_mismatch`，要求在 DU-07 分支单独复测归一化/DSP，若复现则修复并回归（否则附环境与结果）。
- 已读取 Developer `summary.md`/`commands.log`/`comment-audit.md`/`review.md`/`human.md`、`aac_tail_probe.py`、`raw/main-merge-conflicts.log`、`windows-targeted-01`、`aac-probe-*`、`aac-tail-repro-*`、`linux-dsp-first`/`green-01`、`linux-root-1c0df21`/skips、`remote-pr26-status` 及实际 diff，不只信摘要。
- 远端状态查询（`gh pr view 26`）保存 `remote-pr26-status.json`：PR OPEN，headRefOid `156374e`，base main；`tests` 状态 `IN_PROGRESS`，CodeRabbit `SKIPPED`。因此**远端完整 CI 尚未通过/未由本Reviewer签认**。

## 1. Merge 冲突解决与 main/DU04～06/DU09 保留

- `raw/main-merge-conflicts.log` 6冲突：`README.md`、`contracts/openapi.json`、`docs/ROADMAP.md`、`docs/RTM.md`、`web/src/api/generated.ts`、`web/src/pages/WorkspacePage.tsx`。当前 tree 无冲突标记（`git grep '<<<<<<<'` 0）。
- main-only 文件未丢失/覆盖：`git diff 9ec9e06 eb64505 -- server/shooting.py server/shooting_models.py tests/p3/test_du09.py web/src/components/PlanningPanel.tsx web/src/components/planningProgress.ts web/src/api/shooting.ts web/src/workspaceSnapshot.ts tests/p3/test_du04.py tests/p3/test_du05_recovery_mapping.py tests/p3/test_du06.py tests/p3/test_du06_media.py web/e2e/du03.spec.ts web/e2e/du04.spec.ts web/e2e/du09.spec.ts` 等均为空；仅 WorkspacePage 与 styles 相对 main 有预期 DU07 增量/冲突合并。另核对 main-only 路径集合中仅 `tasks/DU-05.md` 在 merge 增加一条准确的“当前事实：HC05已通过0cf8541”说明（未删改 main 既有说明），不是功能/事实回退。
- `WorkspacePage.tsx:486` 同时保留 DU09 规划分支 `requestedStage === 'planning' ? '脚本、分镜与拍摄清单'` 与 DU07 时间轴 `audio_master.normalization === "normalize"` / 音频 `fade_in|fade_out|ducking` → `渲染预览` 判定；main 的其余 Workspace 规划代码、样式、PlanningPanel 等未被整文件择边覆盖。
- README/ROADMAP/RTM 最终文本保留 main 的 HC04/HC05/HC06/HC09 明确通过事实与 PR#22～25 已合并状态，同时记录 PR #26 DU07/HC07 未通过与当前整合状态；`docs/check_phase3.py` 通过（54历史/62映射/14DU/**1096** 当前链接），无遗失 main 事实。
- OpenAPI 由真实 app 独立核对：main 9ec9e06 有31 paths，merge/固定件有 **33 paths**，`missing_main=[]`，仅新增 `/normalization-scope-previews`、`/normalization-authorizations`（同时保留 main 的 shooting/plans 等）。Reviewer 亲跑 `scripts/export_openapi.py --check` → **CHECK OK paths=33**。
- 生成 TS：Reviewer 从真实 `contracts/openapi.json` 在 runtime 临时路径用锁一致 `openapi-typescript` 重新生成并比较，`file_equal=True`、normalized_equal=True，SHA `5b71da43890202df38f30f4ac94d17cafd971d867c57d05dbab5e91d5460f99b` 与 `web/src/api/generated.ts` 一致（`generated-ts-check-01/02.log`）。
- 前端定向：`npm run typecheck` 通过；Reviewer 独立跑 WorkspacePage/PlanningPanel/TimelinePreview 5个测试文件 **40 tests passed（7.31s）**；未机械重跑 Developer web124。

## 2. Linux AAC 根因、CI URL/SHA 与断言/DSP 完整性

- 工作流 `.github/workflows/tests.yml` 固定：
  - archive `ffmpeg-n9.1-53-gc00b149001-linux64-gpl-9.1.tar.xz`
  - URL `https://github.com/FFmpeg-Builds/FFmpeg-Builds/releases/download/autobuild-2026-12-16-13-58/ffmpeg-n9.1-53-gc00b149001-linux64-gpl-9.1.tar.xz`
  - SHA256 `940f44aa4b756eabbb9c0787b835dfb038ce8241d84d8f411495d9bda5a2fa23`
  - 下载后 `sha256sum --check --strict`、解包、`GITHUB_PATH`、`ffmpeg -version | grep -q 'n9.1-53-gc00b149001'`；YAML 可解析（`yaml.safe_load` 通过）。
- Reviewer 实地核对本地固定归档 `C:\...\ffmpeg-btbn-9.1-pinned\ffmpeg-n9.1-53-gc00b149001-linux64-gpl-9.1.tar.xz`（64,495,816B）SHA256 完全等于 `940f44...a2fa23`，名称与 URL basename 一致；WSL 解包 `/home/lpp/ffmpeg-btbn-9.1-pinned/bin/ffmpeg` 与 ffprobe 版本均为 `n9.1-53-gc00b149001-20261216`。
- Reviewer 独立在 WSL 新输出目录运行证据内 `aac_tail_probe.py`（不修改 Developer Linux 克隆；首次两次设置失败日志保留 `aac-probe-8.0.1-r2-path-setup-fail.log`/`-venv-fail.log`，最终 `*final.log/json`）：
  - **Ubuntu FFmpeg 8.0.1-3ubuntu2**（`/home/lpp/ffmpeg-ubuntu-8.0.1/rootfs`，Python3.14.4）：custom.m4a 与 native.m4a 默认解码均 **96,256** 样本（非96,000），95包，首 pts -1024/duration1024/skip1024/discard0，末 pts95232/duration768 无 discard side data，`initial_padding=0,duration_ts=96000`；与 Developer raw 证据一致，可解释 #27 `aac_sample_count_mismatch`。
  - **固定 FFmpeg n9.1-53-gc00b149001-20261216**：custom/native 均精确 **96,000** 样本、95包，首 pts -1024/skip1024、`initial_padding=1024`、`duration_ts=96000`，末 pts95232（custom duration768/native1024）带 **discard_padding=256**、skip0；与 Developer raw JSON/日志完全一致。根因是 FFmpeg 8.x 默认解码的尾部 padding/discard 行为，不是放宽产品断言。
- 精确断言未放宽：`git diff -U0 eb64505 1c0df21 -- tests/p3` 中无 `96000/96256/discard_padding/skip_samples/packet_count/initial_padding` 删除行；R031 测试文件未被本修复提交修改。DSP 两产品模块 `server/audio_dsp.py`、`server/audio_dsp_mux.py` 在 `8e1c059`/`eb64505`/`1c0df21`/`156374e` blob 完全一致（`67ba720c...`/`5717745c...`），相对 merge/原候选零改动。
- 4份正式 DSP tests 的改动仅用于跨平台故障注入/资源采样与两项 fence skip，不改变产品 DSP 逻辑或阈值；Windows 原断言保留（见下）。

## 3. POSIX 适配与 skip 清单

- 代码/测试 diff 审查：
  - Windows 原 NTFS deny-delete/winerror `(5,32)` 断言在 `test_r001_*` Windows分支保留；Reviewer Windows定向13项包含这些测试并全部通过。
  - POSIX 非空目录阻断 `os.replace`（真实 EACCES/EPERM/EISDIR/ENOTEMPTY）、父目录 chmod 0o555 使 rename 真实失败、`os.kill(payload_pid, SIGKILL)` 杀精确握手 worker、`/proc/{pid}/statm` 读取真实 RSS、hardlink/`..`/symlink 真实别名，均为真实 OS 操作并断言真实 errno/恢复，不是 mock 成功或跳过。
  - 仅 `test_r002_real_source_commit_fence_blocks_last_syscall_window[replace|inplace]` 在 `os.name != "nt"` 时 skip，reason `NTFS mandatory sharing fence; POSIX requires external source-writer coordination`，与既定平台限制一致。
- 全仓 skip 核对：Developer `linux-root-1c0df21.xml` 实际 testcase 652项（620 passed/32 skipped/0 failed/0 error），`linux-root-skips.json` 32项与 XML skipped 集合完全一致；DU07 仅上述2项，其余为 DU03/05/06/Windows存储路径/权限既有平台skip（storage_unicode17、storage_long9、du05_long2、du06_long1、du06_preview_long1、du07_review_fixes2）。
- Reviewer 独立在 WSL 原生新目录 `/home/lpp/pr26-review-linux-01`（从 `1c0df21` `git archive`，不改 Developer 克隆）用 Python3.14.4 + 固定 FFmpeg9.1 跑受影响定向：**12 passed, 2 skipped / 10.01s**（`linux-target-01.log/xml`）；两 skip 精确是 fence `[replace]`/`[inplace]`；其余 DU02 route、DU04 gate、POSIX 非空目录/父目录权限/SIGKILL//proc/别名全部真实执行通过。

## 4. DU02 路由与 DU04 gate

- `tests/p3/test_du02.py` diff 仅新增2个关闭集合路由字符串 `/normalization-authorizations`、`/normalization-scope-previews`，不删除旧路由；独立运行该测试通过，OpenAPI 33 paths 与 main 无遗漏。
- `tests/p3/test_du04_boundaries.py` diff 仅将 `gated_render` 签名与调用增加/透传 `**kwargs`；`started.wait(timeout=15)`、30s gate、后续历史Artifact/current/last_success/download/完整解码/edited revision 断言均未改；Reviewer Windows定向通过该测试，Linux定向也通过。

## 5. Reviewer 实际独立运行计数

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| Windows 13项定点（DU02 route、DU04 gate、DSP R001/R002/权限/互进程/别名等） | **13 passed，22.10s** | `windows-13.log/XML` |
| R030 strict 5项 | **5 passed，21.73s** | `r030-strict-01.log/XML` |
| R031 全22项 | **22 passed，97.49s** | `r031-22-01.log/XML` |
| Reviewer Linux定向（含真实POSIX适配与两skip） | **12 passed, 2 skipped，10.01s** | `linux-target-01.log/XML` |
| 独立 AAC 工具链对照（Ubuntu8.0.1 vs pinned9.1） | 8.0.1 96256；9.1 96000/首skip1024/末discard256 | `aac-probe-*.log/json` |
| OpenAPI / docs / workflow YAML | 33 paths一致；54/62/14DU/1096链接；YAML OK | `openapi-check-01.log`、`docs-check-01.log`、`workflow-yaml-check.log` |
| OpenAPI TS 真源再生成比对 | 字节完全一致，SHA `5b71da...` | `generated-ts-check-*.log` |
| Web 定向（typecheck + 5文件40 tests） | 通过 | `web-typecheck-01.log`、`web-targeted-01.log` |
| 远端 PR #26 CI | **IN_PROGRESS，未通过/未签认** | `remote-pr26-status.json` |

未机械重跑 Developer Linux全仓620、DSP245、web124或全E2E；采用独立定向 + 关键全量R031/R030 + 真实工具链对照。

## 未运行 / 限制

- 未签 HC07/人耳听感/真实服务器、真实2h/盘满、UNC/跨账号、真实 Qwen/ASR/付费 Provider、第三阶段；未运行远端 GitHub Actions 完整流程（查询时 `tests IN_PROGRESS`），本地通过不能冒充远端 CI 通过。
- 未重跑 Linux 全仓620（仅独立复核其 XML/跳过清单与证据一致性 + 自己的 Linux定向12 passed/2 skipped）；未跑 DSP245、web124 全量、全E2E。POSIX 仍不包含 NTFS 强制源写 fence 两项；不宣称完整 POSIX/所有平台认证。
- Reviewer 设置 AAC 探针时前两次仅因 WSL PATH/Python依赖环境失败（已保留唯一日志并改用只读锁一致 venv + 显式 PATH 成功）；未修改任何 Developer/产品/正式测试/旧证据。无 push/PR/merge/远端评论发送。

## Findings

- **无新增 Findings / 无阻断。** 原 PR #26 评论两项（main冲突同步并重跑CI；Linux AAC 根因排查/修复）在固定提交工程上已闭合；远端 CI 结果另待 GitHub 完成，不构成本地工程签核的伪通过。
