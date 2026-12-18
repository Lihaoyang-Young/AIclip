# DU11 独立测试交接

对应 [Draft PR #30](https://github.com/Lihaoyang-Young/AIclip/pull/30) 和 [DU11 任务书](../tasks/DU-11.md)。本轮请独立复测并记录结果。等开发检查和独立复核全部通过，再签 HC-11。

## 已有结果

2026-12-18 开发者在 48a7072 加本次建议修复的本地环境中完成了真实补充空镜流程。最初两次建议格式校验失败，未保存模型原文，无法确定原始字段。修复后建议成功，来源关联和授权指纹匹配，一次授权已消耗，wan2.6-t2v 返回一条 5 秒视频。用户采用并导出，H.264 1280×720、30 fps、150 帧、AAC 48 kHz，完整解码及文件哈希通过。服务返回用量，实际账单未核定。只验证了生成素材本身，仍需检查与实拍的融合。

本次修复通过 30 项 DU11 后端测试、141 项前端测试、类型检查、OpenAPI 检查及浏览器失败重试流程。模拟回复中以秒表示的时长可转换为微秒，冲突单位、越界用途和无效素材仍被拒绝。旧提交的 CI 不能代替本次提交的 CI。

## 独立启动

使用新目录，准备 Python 3.13、Node.js 24、Git、FFmpeg 和 FFprobe。对 AAC 逐样本校验应使用仓库 CI 固定的 FFmpeg 构建。以下命令在 PowerShell 和 macOS 终端通用，Python 命令按下方平台选择。

~~~sh
git clone --branch feat/phase3-du11-local-20261218 --single-branch https://github.com/Lihaoyang-Young/AIclip.git AIclip-du11-test
cd AIclip-du11-test
git rev-parse HEAD
ffmpeg -version
ffprobe -version
npm ci --prefix web
npm run build --prefix web
~~~

Windows PowerShell

~~~powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.\.venv\Scripts\python.exe scripts\du11_acceptance.py --check
~~~

macOS / Linux

~~~sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python scripts/du11_acceptance.py --check
~~~

看到 DU11 API + SPA + Worker ready 并正常退出即为离线自检通过。该模式使用临时目录，不读真实密钥。可再执行 npm run test:e2e --prefix web -- du11.spec.ts 验证失败重试、授权与导出，需要先在 web 目录执行 npx playwright install chromium。

真实验收时仅使用获准的测试账号和预算。在仓库根目录私有 .env 中配置 DASHSCOPE_API_KEY，已有同名环境变量优先。把上面的 --check 改为 --real 运行。浏览器打开 http://127.0.0.1:18112，注册本地测试账号。数据保存在 data/du11-acceptance，重启会继续处理已批准的排队任务。待任务结束再按 Ctrl+C 停止。勿提交 .env、账号、签名下载链接、原始日志或私人媒体。

## 复测顺序

1. 新建素材项目，上传可用于测试的短实拍片段并放入时间轴。保持生成关闭，确认能普通剪辑、导出。记录原时间轴和成片。
2. 在素材准备中开启生成，只勾选本次用途并保存。获取建议会调用文字模型，可能计费。检查等待提示、失败原因和重试。采用建议后刷新页面，点“继续核对这次请求”，核对提示词、时长、用途和指纹。确认前不得提交视频任务。
3. 有预算时每次仅点一次“确认并生成这一次”。超时或状态不明时先查询原任务和账单，禁止直接重提。取消本地等待不保证远端停止收费。
4. 播放候选，确认标有 AI 生成且未自动插入。采用后检查时间轴、素材来源和实拍衔接。关闭生成后再次导出，检查画面、声音、时长和历史成片。分别记录下表各用途结果。
5. 舍弃、取消和重新生成可先用离线测试覆盖。若使用真实候选，舍弃前确认不再需要；重新生成须重新授权。无额外预算时记录未测，勿为补记录重复付费。

| 用途 | 建议输入 | 重点 |
| --- | --- | --- |
| 补充空镜 | 校园图书馆外景，午后阳光，固定机位，无人物字幕，5 秒 | 已有真实样例，独立检查与实拍的融合 |
| 转场素材 | 镜头缓慢穿过树荫，画面由暗到亮，5 秒 | 前后镜头亮度和运动方向 |
| 片头片尾 | 校园晨光，全景缓慢推进，画面上方留白，无文字，5 秒 | 留白、节奏和插入位置 |
| 解释性画面 | 简洁示意动画，三个圆点沿同一轨迹依次移动，无文字，5 秒 | 动作能否表达顺序 |
| 图转视频及首尾帧 | 只检查能力提示和阻断 | 当前参考图传输未开启，记录受限，不用文生结果替代 |

## 回传模板

记录提交 SHA、系统和 FFmpeg 版本、时间、用途、操作、预期、实际结果、是否通过及问题复现步骤。真实任务另记脱敏任务标识、提交次数、授权次数、采用状态、用量与账单是否已核对。保留可授权共享的前后截图或成片供独立复核。未执行项注明原因。完整 R2、AT048 及 HC-11 仍待确认。
