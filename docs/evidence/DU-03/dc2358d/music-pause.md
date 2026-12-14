# DU-03 配乐边界 WIP 中断保存

**恢复后修复与复测已完成，见 `../6818978/music-verification.md`；以下保留保存点当时的未验收状态，不再代表当前最新进度。**

保存时间：2026-12-14。用途：上下文压缩/额度中断后恢复。当前是**已写代码、尚未完成配乐专项复测**的工作状态，不是DU-03通过。

## Git与最后已验证版本

- 分支：`feat/phase3-du03`。
- 保存前最后一个完整验证提交：`2022cbdd21790225f1fa76efff2a4301cacf64b1`（React真实粗剪闭环）。
- 该版本实测：后端114项+9子测试、前端26项、真实E2E 11项全部通过。
- 本次保存提交将包含配乐/音频WIP；本地恢复Tag：`du-03-music-paused-20261214`。
- 不push、不合并PR #19，不改变main。

## 本次未提交改动的内容

- Asset新增audio类型：真实WAV/MP3/MOV探测、hash、大小、权限读取；视频字段对audio为null，保留完整音频流元数据。
- React新增独立音频上传、音频预览和本地配乐选择；视频才进入分析Asset列表。
- AnalysisService把音乐Asset引用冻结到渲染输入；Renderer从本地音乐路径混音。音乐文件不做会阻止回退的预校验，缺失/损坏由现有Renderer回退。
- Artifact发布保留render warnings/effects到Job结果，页面显示回退warning。
- 新测试：真实音频上传/下载；两段FFmpeg淡黑、330Hz频谱混入；missing/corrupt音乐回退、可解码输出和上一成功Artifact保留。

## 已执行与未执行

- 保存前执行 `py_compile` 覆盖所有改动Python文件和 `git diff --check`：**通过**。
- **没有运行**新增音频/配乐测试，没有运行保存点的全量、前端或E2E；不能沿用2022cbd的通过结论覆盖这些改动。
- 没有真实Qwen/ASR调用，没有新成片质量或HC-03通过结论。

## 恢复后首先执行

1. `git status --short --branch` 与 `git log`；核对Tag和最新diff，不覆盖新增工作。
2. `python -m pytest tests/p3/test_du03.py -q`，重点检查audio Asset回归。
3. `python -m pytest tests/p3/test_du03_workflow.py -k music -q`，修复真实失败，不删除频谱/淡黑/回退断言。
4. 修复后重跑DU-03专项、全量pytest、`npm --prefix web run check` 和完整E2E。
5. 继续媒体替换后的缓存失效、S2缺口/补拍和DU-02 AT004～006累计补验；真实Qwen/ASR仍需新授权配置。
6. 独立Reviewer与HC-03尚未执行。

## Provider与数据边界

- DU-03子代理已获授权使用官方 `deepseek/deepseek-flash#max`；不使用它替换产品Qwen。
- 阿里Qwen/ASR新配置仍缺失；不读取/恢复旧Key。本地Provider结果只作离线工程证据。
- 不删除runtime、原片、旧成片或历史失败证据。保存时没有启动新持久服务。
