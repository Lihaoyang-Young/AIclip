# DU-03 独立 Reviewer：真实失败修复审查

Reviewer：同一独立会话 `ses_d8aa6a497ffeFZPK39XnzctKXO`，官方 Flash max。目标 `5fd55debedc3a743bc1a382db78e266649b01ea3`，并检查随后形成的证据工具问题。未改文件、未push、未读Key或local-auth、未调用真实Qwen/ASR。

## 产品修复结论

**`server/analysis.py` 的 custom-prompt 契约修复签署通过，可继续真实验收。** Reviewer独立脚本确认完整custom、goal、精确节点枚举及顺序均进入真实请求payload；custom/default的SQLite prompt hash都与完整发送文本一致；完成后相同输入均cached=true、provider_calls=0；旧式prompt hash自然变化。

Reviewer实际运行：相关prompt/cache/selection测试7项通过（37.35秒）、Analyzer prompt测试3项通过、Node语法和独立媒体脚本合成样例。未重跑全量154或E2E，未把这些未运行项写成通过。

## 新发现

### R3-F1 低：本地账号密码可能写出runtime

验收脚本接受任意输出目录并写 `local-auth.do-not-share.json`；若指定证据目录可能泄露一次性本地账号密码。没有Provider Key泄露，也没有tracked证据包含该文件。要求路径限制或不保存密码。

### R3-F2 中：选段真实调用计数上限写错

脚本只接受1～2次，但 `prepare_edit` 有两个Validator attempt，每个 `_select` 可有inspect/assemble两turn，合法上限为4。需要按1～4记录，并另查validation repair事件；不得因合法重试误失败。

### R3-F3 低：媒体校验可能静默接受无字幕

脚本用最后一个Job取VTT，post-cache快照会定位错误；无字幕时仍以0退出且技术通过，warnings未记录，报告含绝对媒体路径。要求按Artifact.job_id绑定succeeded render，核对revision，冻结选项要求字幕时必须存在有效VTT，记录warnings并避免绝对路径进入报告。

## 边界

产品修复签署不等于DU-03通过。真实S1成片、ASR、S2、人工音画和HC-03仍未完成。工具修复须针对复审后才能作为最终证据。
