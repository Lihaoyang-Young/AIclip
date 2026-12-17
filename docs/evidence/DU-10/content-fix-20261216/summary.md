# DU10 实际动作选段失败与重复区间保护

2026-12-16，当前工作区基线 HEAD c3551d6176f7ffb650727ac59db13c73c8974fdd。原始私有证据：`outputs/du10-real-20261216T134235Z/basketball`，不覆盖或改写。较早毫秒精度修复已使本轮通过范围校验，本次不是同一失败。

本轮真实规划成功，6份真实视频分析响应及匹配版本已保存。两个分镜同时选取b1的0–8秒、0–9.300958秒，分别声称一对一跳投和传切；人工标注要求第一回合结果保留到9.25秒、第二回合来自b3。冻结检查拒绝 b1_result 被切断；离线完整诊断进一步发现b3的准备/动作/结果全部遗漏，且两次选择的源区间重叠。见 [diagnosis.json](diagnosis.json)。这是模型理解与选段质量未通过，不能通过容差、截长、替换为标注结果或重跑碰运气签通过。

当前增量：自动选取的重叠源区间标记 needs_review 并阻止导出；读旧存档同样计算保护，不改写数据库、不请求模型。人工逐项保存确认可明确采用重复片段；人工绑定因语义变化触发的旧复核标记仍保留。UI区分自动重复与人工区间变化。新增只读 `--inspect-run` 使用冻结清单、matches和bindings，列出截断、遗漏、重叠和失败原因，不读取.env、不调用模型、不修改原始证据。真实验收失败现在打印阶段和本地门槛原因；仍不回显Provider原始错误。

验证：相关pytest 43 passed，包含严格范围、真实FFmpeg、重复片段拦截与明确人工确认、新离线诊断；见 [tests.log](tests.log)。前端typecheck、51项测试、生产构建通过。独立复核三个新增测试3 passed，并只读重放真实旧数据库，确认两行needs_review=true且导出被matching_review_required拒绝，原始证据与数据库字节哈希不变，见 [review.md](review.md)。

初轮相关回归42 passed/1 failed：旧合成片渲染用例隐含自动重复可直接导出，现增加拒绝断言并明确确认初始自动区间后再走真实FFmpeg，未删除或放宽断言。浏览器初次未使用项目venv而API启动失败，随后使用venv启动正常，但默认浏览器缓存不存在；改用已验证存在的宿主缓存路径继续复测，最终结果另附。

本轮未发起新的真实模型请求，未生成或声称通过新的AI成片。当前增量是诊断与导出保护修复；模型动作误判、自动选择遗漏、P3-AT041、HC-10仍待解决，禁止标为语义选段修复完成。

浏览器最终复测：设置项目venv/FFmpeg的PATH及已存在的 `C:\Users\xuyin\AppData\Local\ms-playwright` 浏览器缓存，DU10闭环1 passed（9.9秒），正常退出；含重复片段逐项人工确认和真实FFmpeg。见 [e2e.log](e2e.log)。使用本地loopback测试Provider，不是真实模型内容复验。

零计费只读诊断命令（退出码1表示冻结质量门槛未通过，属于预期）：

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts\du10_real_acceptance.py --inspect-run outputs\du10-real-20261216T134235Z\basketball
```
