# DU-03 R3 工具发现修复（Developer）

目标：`eed9a3789abd070bce601a58fe5d1ce207a5dc50`。本记录不是独立复审签署。

- **R3-F1**：真实页面工具只接受仓库 `runtime/` 的直接或间接子目录，路径越界在创建目录/启动浏览器前拒绝；不再持久化一次性本地账号密码。既有runtime中由本脚本创建的该精确文件名已清理，未读取内容。摘要将成片位置写成相对文件名。
- **R3-F2**：按现有公开契约接受选段1～4次真实调用，仍要求cached=false且整数；额外记录实际Provider事件和validation repairs，不改变正式验收断言。
- **R3-F3**：媒体工具以Artifact.job_id定位succeeded render，要求Artifact与edit plan revision一致；从冻结render_options读取字幕要求，缺VTT或有效cue时非0退出并显示warnings；报告记录render Job、warnings、subtitles_required，媒体仅写basename。post-cache错误快照给出清晰错误而非Traceback。

新增 `tests/p3/test_du03_acceptance_tools.py` 两项：输出目录拒绝；合成1秒真实FFmpeg媒体的正向/无字幕/错误快照。实测2项通过，全量 **156 passed + 9 subtests，0 skip**，见 `raw/pytest-after-review-tool-fixes.txt`。

同一Reviewer已在 `review-r3-closure.md` 关闭R3-F1～F4；真实S1/S2/ASR及HC-03未完成。
