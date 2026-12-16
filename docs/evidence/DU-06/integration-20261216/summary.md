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

## 累计首红与最小修复

0fb26af默认TEMP/TMP累计根`root-default-01.*`：**3 failed / 376 passed / 3 skipped / 9 subtests passed，723.30s，exit1**。失败为两项DU05深根恢复后的export及长根timeline_export，不是恢复metadata再次回退。首红全部保留。

独立R1证据f792ed4455c3b01fc032f78168c49f3e3e01fd8e同样退修High R06-INT-R1-F01；主会话`trace_export.py`仅在诊断时包装render重抛前打印trace，没有改变产品/正式断言，`export-trace-first-01.log`定位WinError267：DU06 `_video_clip`的`cwd=output.parent`仍使用深目录，CreateProcess启动FFmpeg失败。

最小修复产品**4b5a8b5ad89ed1b645d71e5a26c265f8f3f2ad01**：取消该process cwd依赖，crop/opacity命令文件由io_path写入，sendcmd引用复用既有字幕filename/filtergraph转义生成绝对路径。保留原关键帧算法/曲线，未修改core._run、API/Schema/前端/权限。新增一项普通深root>=340且含`quote's [bracket];commands`、crop+opacity同时启用的真实decode/RGB回归。

修后`deep-fix-01.log/xml`：原失败3项＋新命令文件效果回归**4 passed，27.98s**。修复后的单次必要累计根`root-fixed-02.*`实际**380 passed / 3 skipped / 9 subtests passed，1 warning，729.59s（wall731.684s），exit0**，默认TEMP/TMP；未再跑三根矩阵。

独立R2证据0a6d89a22b7c98c616968f0176cf5d960231d0a9关闭原process cwd发现于实际导出范围，但新增High R06-INT-R2-F01：`server/preview.py:87`持久preview目录仍用原始mkdir，普通>=340字符data_dir下在renderer之前失败，故4b5a8b5整体仍退修。不能用本380绿色抵消未覆盖的深preview入口。

主会话因本根当时在跑而另建`AIclip-recovery-du06-previewfix-20261216` / `fix/phase3-du06-preview-longpath-20261216`，产品db0c88f仅适配该preview mkdir，新增一项深API真实预览回归，证据在该分支单独保存；当前工作区不混入后续修复，不冒称db0c88f全量根已跑。

## 后续

独立Review接续R026–029正式需求和现有边界/真实媒体/GUI、代理并发旧500与前端首红，保持最小必要验证，不新增能力。HC04～08仍延期未过，付费Qwen/ASR/服务器/UNC/POSIX及旧孤儿/Low边界不由本地工程测试替代。
