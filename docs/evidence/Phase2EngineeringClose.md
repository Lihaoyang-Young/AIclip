# 第二阶段工程收尾记录

日期：2026-12-11。代码分支：`fix/phase2-edit-continuity`。**本地工程收尾已完成**；远端 PR、合并和创作质量验收另行处理。本记录只处理软件运行、跨平台渲染、失败恢复和真实服务可用性，不改写第二阶段既有验收结论。

## 收尾范围

- 修复 PR #17 在 Linux 的 FFmpeg 片段裁切超时，确保错误可理解、原成片保护不被破坏。
- 复验 Streamlit 真实入口及健康接口。
- 充值后复验真实模型和语音识别，使用 S1 同任务对话改剪检查开场约束与旧成片保留。
- #14 的叙事情节、#15 的镜头衔接和模型选段质量不在本轮快速工程收尾范围内，保留原问题并转到第三阶段 DU-10 的三场景实证继续处理；不得据此宣称这些创作质量已通过。

## 修复与自动回归

修复提交：`6a1e053 fix: bound segment rendering and expose timeouts`。

1. 片段视频补帧从无限 `tpad stop=-1` 改为有限 `stop_duration`，并增加命令级 `-t` 与 `-frames:v`，不再让进程存活依赖音视频 EOF 的调度顺序。
2. `subprocess.TimeoutExpired` 转成包含处理阶段和重试建议的 `RuntimeError`；拼接失败仍只清理临时目录，不覆盖上次成功成片。
3. 增加有限滤镜/输出上限、可读超时和原“提前结束原声、保留画面”回归。`scripts/check_workspace.py --chat` 增加真实改剪复现入口。

| 检查 | 实测结果 | 原始证据 |
| --- | --- | --- |
| 修复前 Linux 同用例 | Ubuntu 26.04、FFmpeg 8.0.1，`95ce98e` 在首个 `audio_end` 用例中被外层 30 秒超时终止；原 GitHub CI 在同用例等待 900 秒失败 | `raw/phase2-close/linux-before.log` |
| 修复后 Linux 媒体组 | 同版本 Ubuntu/FFmpeg，6 项测试全部通过，16.533 秒 | `raw/phase2-close/linux-after.log` |
| Windows 全量 | 79 项测试及 9 个子测试通过，15.46 秒 | `raw/phase2-close/windows-pytest.log` |
| Linux 全量 | Ubuntu 26.04、Python 3.14.4、FFmpeg 8.0.1，79 项测试及 9 个子测试全部通过，136.50 秒；无跳过 | `raw/phase2-close/linux-pytest.log` |
| Streamlit 真实入口 | 显式回环地址启动后，首页 HTTP 200（7863 字节），`/_stcore/health` HTTP 200 / `ok`；README 已统一 `--server.address 127.0.0.1` | `raw/phase2-close/streamlit-health.log` |

Linux 全量环境准备保留了失败现场：全局动态库路径干扰 Python 模块加载、Windows 挂载目录 I/O 导致 120 秒环境超时、临时根目录误收集第三方依赖测试，以及 `/tmp` 环境被清理。最终改用 `$HOME` 下的原生环境、仅在 FFmpeg 包装命令内注入动态库路径，并显式执行 `pytest tests` 后全量通过。这些日志是测试环境排障记录，不是被删除或放宽的产品失败；见 `raw/phase2-close/linux-full-*.log`。

修复与证据已推送到 PR #17。`60f773e` 的 GitHub CI [run 48995241286](https://github.com/Lihaoyang-Young/AIclip/actions/runs/48995241286) 已成功；审核方 `yi-1127` 于 2026-12-13 在独立 Windows worktree 复跑同一提交，79 项测试及 9 个子测试通过。早期“尚未 push、远端仍失败”的文字只对应推送前状态，不再代表当前状态。

## 充值后的真实服务复验

状态：通过软件流程与媒体检查；不构成剪辑质量人工通过。

实际命令：

```powershell
.\.venv\Scripts\python.exe -m scripts.check_workspace samples/public-acceptance/S1/01-context.mp4 samples/public-acceptance/S1/02-match.mp4 samples/public-acceptance/S1/03-result.mp4 --target 38 --subtitles --chat --goal "Use video_01 from 19 seconds onward as venue setup, then video_02 for the match and video_03 for the result. Keep original audio and exclude the earlier award."
```

任务目录：`outputs/phase2-workspace-zpueei_i/20261211-210435-370985/`。真实分析使用 `qwen3.8-omni-flash`；两次评估响应分别为 82.6 秒和 97.421 秒，未出现欠费拒绝。真实 ASR 使用 `qwen-audio-3.1-asr-flash`，部分区间识别成功，video_01 与 video_02 的部分区间识别失败并按既有降级规则跳过对应字幕，不能表述为全部识别成功。

| 检查 | 初版 | 对话改剪版 |
| --- | --- | --- |
| 成片与修订 | `edit-2-u0hzzf4x/render-y3f70osj/output.mp4`，发布修订 5 | `edit-7-9g985go_/render-zsfauy3h/output.mp4`，发布修订 10 |
| FFprobe | 38.000 秒，H.264 1280×720/30fps/yuv420p，AAC 48kHz 双声道 | 同左 |
| 完整音视频解码 | 返回 0 | 返回 0 |
| SHA-256 | `4ba4fc4ec5679be44593f48fa2c6d62afa36ad833a02ad74cda33459a05d2cba` | `7f66b91f6bdb60461e63cff526dae8a9862300671584205776c5cde15bd5b775` |
| 改剪约束与旧片保留 | 初版在新评估和重试期间保持可访问 | `video_01` 仅 `[20.000, 23.000)`，累计 3.000 秒；初版文件仍存在且可读取 |

原始请求用量、方案、轨迹、FFprobe、ASR 状态、解码及哈希见 `raw/phase2-close/live-s1-chat/`。本次真实改剪未再次出现「结果收尾」错误节点；首次写错后重试恢复、连续错误保留旧成片的分支仍由离线回归覆盖。#16 的本地工程路径已恢复，远端 Issue 是否关闭仍需正常审查流程。没有采集到 Provider 请求 ID，实际费用由平台账单决定，本记录不填 0 或估算费用。

团队共享媒体位于证据分支 `evidence/pr17-engineering-close` 的提交 `a170f0e`：[初版 initial.mp4](https://github.com/Lihaoyang-Young/AIclip/blob/evidence/pr17-engineering-close/review-evidence/phase2-engineering-close/initial.mp4)（18,499,347 字节）和[对话改剪版 chat-edit.mp4](https://github.com/Lihaoyang-Young/AIclip/blob/evidence/pr17-engineering-close/review-evidence/phase2-engineering-close/chat-edit.mp4)（17,740,511 字节）。分支内 `manifest.json` 与 README 记录代码对应关系、哈希和生成条件。链接为私有仓库内长期内容地址，无额外有效期；访问者需要仓库读取权限。

## 工程收尾边界

真实服务、Windows 全量、Linux 媒体组、Linux 全量和真实页面入口均已完成，本地第二阶段工程收尾完成。远端合并、Issue 关闭和人工剪辑质量复审不属于本记录擅自执行的事项。
