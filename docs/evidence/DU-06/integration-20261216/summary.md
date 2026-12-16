# DU06 已有候选接续集成

产品：`0fb26afdc095e9a1241471c866c3f6785b2d63df`，三方合并父提交977171f（既有DU06＋F02同步）与4cde044（DU05收敛产品e2d3c65及证据），共同祖先4180285。

新隔离worktree `AIclip-recovery-du06-integrated-20261216`，branch `feat/phase3-du06-integrated-20261216`；原DU06/Reviewer/DSP/DU09现场未修改。正式产品main 2d94641尚未合入，不当作已完成最新main整合。

## 冲突与字节核对

- 唯一产品冲突`server/artifacts.py`：保留DU06 `kind in {render,preview}`校验和预览640×360/正式1280×720 `_verify_output`选择，同时将size读取保留Storage的`io_path(output).stat()`；不删kind隔离和last_success保护。
- 文档ARCHITECTURE/RTM冲突合并双方说明，补当前上游与历史时点边界；无整文件ours/theirs覆盖。
- 实际`git diff --exit-code`核对：timeline/agent/effects/preview/timeline_models、全部web/contracts仍与977171f相同；core、timeline_recovery/subtitles/storage/assets、新正式深根测试与4cde044相同。自动合并timeline_render保留两侧语义，待实际媒体回归。
- 未增加新功能、Schema、依赖或放宽断言。

## 实测与原失败边界

- 复用此前暂停DU06 Reviewer的node_modules本地副本，无npm ci/锁文件改动。
- `frontend-first-01.log`：WorkspacePage.test.tsx **6 passed，9.59s**。
- `web-check-first-01.log/json`：完整 **91 passed，typecheck/build通过**；旧Reviewer首红“等不到重试工作流按钮”本次未复现。不直接认定纯环境或产品已修，不改前端/断言、不用本绿删除旧红；独立Reviewer继续裁定。
- 后端开始一次本集成默认TEMP/TMP累计，结果另存`root-default-01.*`，未重复三根矩阵，未预填结果。

## 后续

独立Review接续R026–029正式需求和现有边界/真实媒体/GUI、代理并发旧500与前端首红，保持最小必要验证，不新增能力。HC04～08仍延期未过，付费Qwen/ASR/服务器/UNC/POSIX及旧孤儿/Low边界不由本地工程测试替代。
