# 第二阶段交付记录

## 交付基线

- 代码：`main` 的 [`4fba41f`](https://github.com/Lihaoyang-Young/AIclip/commit/4fba41f377b48928738f826f1296a31e05ead352)，合并自 [PR #12](https://github.com/Lihaoyang-Young/AIclip/pull/12)。
- 合并后 [GitHub CI](https://github.com/Lihaoyang-Young/AIclip/actions/runs/47844658146)：72 项通过，无跳过。
- 核心功能和降级结论见[需求关联矩阵](../RTM.md)。校园活动为演示主线；口播句尾完整性和篮球动作起止仍按扩展演示交付。

## 复现

按 [README](../../README.md#本地启动) 安装 Python、FFmpeg 和开发依赖，配置 DashScope 密钥。在仓库根目录运行：

```powershell
.\scripts\prepare_public_footage.ps1
python -m scripts.check_workspace samples/public-acceptance/S1/01-context.mp4 samples/public-acceptance/S1/02-match.mp4 samples/public-acceptance/S1/03-result.mp4 --target 38 --subtitles --goal 'Use video_01 from 19 seconds onward as venue setup, then video_02 for the match and video_03 for the result. Keep original audio and exclude the earlier award.'
```

也可在页面按以下步骤复现同一组设置：

1. 打开「创作工作区」，选择「校园 Vlog」和「协作」，按 `01-context.mp4`、`02-match.mp4`、`03-result.mp4` 的顺序上传素材。
2. 在「成片偏好」中将目标时长设为 **38 秒**，勾选「添加对白字幕」和「保留原声」，保持配乐与淡黑转场关闭。
3. 在「剪辑目标」中粘贴与命令行相同的目标：

   > Use video_01 from 19 seconds onward as venue setup, then video_02 for the match and video_03 for the result. Keep original audio and exclude the earlier award.

4. 点击「评估素材 → 确认创作计划 → 确认开剪」，再预览和下载。

素材来源、原片区间和人工反馈见[公开素材复验](PublicFootage.md#发布前复验)。

## 合并后复验（2026-12-07）

在 `4fba41f` 上实跑，选段依次为 `video_01` 19.000–24.024 秒、`video_02` 0.033–16.000 秒及 `video_03` 6.000–23.023 秒。页面提供预览和下载，输出为 38.000 秒，字幕直接显示在画面上，FFmpeg 完整解码通过。

本次从头重跑的字幕未重新通过人工抽查。开场区间有一次语音识别失败，页面提示后跳过；尾段原先人工确认的 “Team Red takes it all!” 在这次重跑中变成了 “Zebra takes it all!”。这次运行可证明流程可复现，也记录了语音输出波动。现场演示采用已人工抽查的成片。

| 用途 | 代码版本 | 团队下载 |
| --- | --- | --- |
| 正式演示，字幕已人工抽查 | `78368c7` 的 S1 成片，按 `6ad3f05` 的画面字幕方式重导出 | [已抽查的演示 MP4](https://github.com/Lihaoyang-Young/AIclip/blob/c7bbd85e3c918d9f72ae13cbb813d7a723e3a9e0/review-evidence/S1/demo/S1-reviewed.mp4) |
| 合并后复验，用于核对流程和字幕波动 | `main` · `4fba41f` | [成片、校验后剪辑方案、字幕、FFprobe 和工具执行记录](https://github.com/Lihaoyang-Young/AIclip/tree/c7bbd85e3c918d9f72ae13cbb813d7a723e3a9e0/review-evidence/S1/merged-4fba41f) |

以上文件存放在同一私有仓库的证据分支，有仓库读取权限即可访问。PR #12 的[早期复核产物](https://github.com/Lihaoyang-Young/AIclip/tree/evidence/pr12-s1-e7fdc13/review-evidence/S1)来自合并前的 `e7fdc13`。
