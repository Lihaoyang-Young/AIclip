# DU-03 R3 独立复审关闭结论

**产品prompt修复及验收工具R3-F1～F4：全部关闭，允许继续真实验收。DU-03、真实S1/S2/ASR和HC-03仍未完成。**

Reviewer为同一独立会话 `ses_d8aa6a497ffeFZPK39XnzctKXO`，官方Flash max。代码目标 `eed9a3789abd070bce601a58fe5d1ce207a5dc50`，最终路径脱敏目标 `bb046b67054936c14097c36c4067625e6d8a346f`；证据HEAD `70e4ce3447a5a44446ea44a40ed1527fe544dff8`。Reviewer未编辑/push、未读Key或.env、未调用真实Provider。

## 逐项结论

- **F1关闭**：运行目录必须是仓库runtime的严格子目录，越界/穿越均在创建前拒绝；本地一次性密码只在内存和注册表单，不再持久化或记录；runtime无tracked文件。
- **F2关闭**：选段接受整数1～4次，精确对应2个Validator attempt×每attempt最多inspect/assemble两turn；cached=false仍强制，没有放宽正式验收。
- **F3关闭**：媒体验证按Artifact.job_id绑定succeeded render并核对revision；冻结字幕选项为true时缺VTT/有效cue即失败；记录warnings；post-cache快照清晰拒绝；报告媒体为basename。
- **F4关闭**：命令日志仅写basename；FFmpeg/FFprobe stdout/stderr的native、forward-slash和JSON-escaped路径均脱敏；ffprobe.json移除format.filename。Reviewer逐项检查生成目录，无C盘或用户路径，实际验证仍使用原resolved媒体且帧数/字幕检查保持。

## Reviewer实测

- `tests/p3/test_du03_acceptance_tools.py`：独立两轮均 **2 passed**（2.46秒、3.20秒）。
- 三个越界/穿越Node调用均exit 1且不创建目录。
- 合成真实FFmpeg媒体验证保持60帧、字幕解析、warnings和必需字幕检查；所有生成log/json无工作站路径。
- 无新增具体工具缺陷。

本结论不代替真实S1/S2、ASR、媒体创作质量、人审或HC-03。真实复跑仍等待用户在原授权Worker窗口重启并加载产品修复。
