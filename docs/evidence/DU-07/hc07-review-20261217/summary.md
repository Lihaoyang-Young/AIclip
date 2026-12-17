# HC07 修复独立审查摘要

- 固定目标：`8fa14533a84b219955e177c0389a3825df870d4b`。
- 完整恢复：`3aec742` tree 与 PR26 `586cb04` tree 完全一致；目标仅改预期 8 文件；两个 DSP 文件 blob 未变。
- 工具：Windows、FFmpeg/ffprobe 9.0.2，ZIP SHA256 与官方给定值一致；锁定 Python 3.13.14；本树 `npm ci`。
- Reviewer 实测：后端定向 **10 passed**；新 HC07 E2E **1 passed**；前端定向 **21 passed**；完整前端 **124 passed + typecheck/build**；独立严格性探针 **20/20**。
- 自己生成并审计的 preview/export：末包均 `duration=512`、`discard_padding=512`、PTS 连续、priming 1024、decoded/presented 均 `576000`，PCM 字节及 SHA256 一致，全音视频可解码。
- 360×640 四张截图已打开审查；失败状态、配置按钮、长保护字段滚动换行和固定操作区可见。
- preview/export 授权 ID 不同；原动态授权单次消费、错用途/重放拒绝及旧产物字节保护实测通过。
- Findings：**无阻断，无未决非阻断产品 Finding**。
- **仅签 `8fa1453` 这项本地工程修复；不签远端 CI、HC07、人耳听感、真实服务器或完整第三阶段。**
- 42 项受影响后端及两条既有 DU07 E2E 仅读取 Developer 回执，未由本 Reviewer 重跑；全仓后端未跑。

详见 `report.md`、`commands.log`、`raw/` 与 `screenshots.md`。
