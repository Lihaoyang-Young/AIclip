# PR #26 main 整合 / Linux AAC CI 修复独立复核摘要

**结论：固定 PR #26 整合与修复工程范围通过；无阻断/新增 Findings；不签 HC07/听感/真实服务器/真实Provider/第三阶段；不凭本地结果签远端 CI（查询时 PR #26 tests 仍 IN_PROGRESS）。**

- 固定产品/正式测试：`1c0df21c80b3df4b16f8e601366e3b6bd4ca32df`；证据 HEAD `156374ef7ab95d4563199faa8e98234d10b1fa54`；原候选 `8e1c059`；main `9ec9e06550a63e1cf5b7ad19084db2c75706b890`；普通 merge `eb64505`（双亲 `[8e1c059,9ec9e06]`，均祖先）。
- 实际读取 PR #26 评论 `#issuecomment-7790203017` 并保存公开内容 `pr26-comment-fetched.json`；两项要求为同步 main/解决冲突/跑完整 CI，及排查 #27 Linux AAC `aac_sample_count_mismatch`。
- `1c0df21..156374e` core/server/tests/web/contracts/.github diff为空；DSP两产品模块在8e1c059/merge/fix/evidence blob一致。

## 核对结果

1. **Merge**：6冲突解决，无残留标记；main-only DU09/DU04～06文件未被覆盖；`WorkspacePage.tsx:486` 同时保留规划文案 `脚本、分镜与拍摄清单` 与 DU07 normalize/ducking/fade `渲染预览`；OpenAPI真实app独立check **33 paths**（main31全保留+2归一化路径）；真实 openapi-typescript 再生成与 `web/src/api/generated.ts` 字节一致（SHA `5b71da...`）。
2. **AAC/CI**：workflow URL/archive/SHA256 `940f44aa...a2fa23` 与本地归档64,495,816B实算一致；WSL解包版本 `n9.1-53-gc00b149001-20261216`。Reviewer独立WSL探针：Ubuntu8.0.1 custom/native均96256样本（无尾discard）；pinned9.1均精确96000、首skip1024/initial_padding1024、末discard256（custom/native）。精确断言无放宽，DSP两模块未改。
3. **POSIX适配**：Windows原NTFS/winerror断言保留；除两项既有NTFS强制源写fence在非Windows skip外，其余使用真实非空目录/父目录chmod/SIGKILL//proc/真实symlink+dotdot别名并断言真实错误；Developer全仓skip32项与XML集合一致、DU07仅2项；Reviewer独立Linux原生新克隆定点 **12 passed,2 skipped**（skip精确两项fence）。
4. **DU02/DU04**：DU02仅补2个新路由到闭合集合；DU04 gate仅透传`**kwargs`，15s started门槛及历史Artifact/current/download/解码断言不变。

## Reviewer 实际独立计数

| 检查 | 结果 |
| --- | --- |
| Windows 13项定点 | **13 passed，22.10s** |
| R030 strict 5 | **5 passed，21.73s** |
| R031 全22 | **22 passed，97.49s** |
| Linux 独立新克隆定向 | **12 passed，2 skipped，10.01s** |
| AAC独立Linux探针 | 8.0.1 96256；9.1 96000/首skip1024/末discard256 |
| OpenAPI/docs/YAML | paths=33一致；54/62/14DU/1096链接；YAML OK |
| OpenAPI TS再生成 | 字节一致 SHA `5b71da...` |
| Web 定向 | typecheck通过；5文件 **40 passed** |
| 远端CI | `tests IN_PROGRESS`，未签认 |

## 未运行/限制

未重跑Developer Linux全仓620/DSP245/web124全量/全E2E；未签远端CI、HC07、听感、真实服务器/2h/盘满/UNC/跨账号、真实Provider/ASR、第三阶段。详见 [report.md](report.md)。
