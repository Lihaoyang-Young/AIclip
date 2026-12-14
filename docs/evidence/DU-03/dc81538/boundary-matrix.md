# DU-03 边界、缓存与恢复矩阵

日期：2026-12-14～15。基线提交：`dc81538d68594dfe3b191643e5acc6bb65fb1d30`。本文件汇总其后的离线工程补验；不构成独立 Reviewer、真实 Qwen/ASR 或 HC-03 通过。

## 失败与修复证据

- `raw/cache-matrix-first.txt`：语义失效组通过；仅字幕开关变化错误地新增 Provider 调用。修复：渲染选项/模式不再进入分析缓存键，字幕不再修改分析 Skill 快照。
- `raw/subtitle-audio-tests-first.txt`：3个字幕用例缺 `subtitles_vtt`；短配乐330Hz在0.25秒循环下因4Hz周期边界发生频谱泄漏。保留该失败，改用每循环整数周期的320Hz后仍要求第二秒主频与原声1000Hz消失，不删除频谱断言。
- `raw/validator-tests-first.txt`：边界修复无持久事件，未知ID/NaN/越界及阶段外工具均泛化为internal_error。修复后明确invalid_edit_plan并记录validation事件。
- `raw/timeout-test-first.txt`：真实HTTP超时为internal_error；修复为provider_timeout，随后同服务重试到达waiting_approval。
- `raw/late-idempotency-first.txt`：较旧评估键在后续目标提交后重放返回409；修复为先核对原Job/request_hash，再决定是否需要写对话，重放不再受旧CAS影响。

## 实测覆盖

| 范围 | 当前 Developer 离线证据 | 未覆盖/阻塞 |
| --- | --- | --- |
| AT004 权限 | 真实Asset/Job/Artifact读写路由、跨项目嵌套、匿名401、CSRF403、他人/未知404等价；拒写前后revision和Job不变 | 等Reviewer复测；真实S1/S2素材权限随真实路径复核 |
| AT005 删除 | queued/waiting直接取消并204；真实running晚响应先202后由Worker finalize；目标DB/media/work清理，另一项目与上传源不变 | 等Reviewer复测；公网部署不在本DU |
| AT006 缓存/持久化 | 实际重建FastAPI+重新登录；计划/对话/Job/Artifact恢复；媒体、prompt、target、Skill、模型ID/revision逐项失效；纯渲染/模式/元数据与空白prompt命中；旧键延迟重放 | **真实Qwen调用计数仍被新配置阻塞** |
| AT007 多素材 | 稳定ID/hash/storage、同名、无音/双轨/长音短画/坏文件、音频Asset；S2三素材评估与绑定 | 真实S1/S2新结果未执行 |
| AT008 粗剪 | 三模式、真实Worker/FFmpeg、理由与Asset绑定、custom prompt UI与空白默认、失败/重试、Range | 真实S1 Qwen与创作质量阻塞 |
| AT009 字幕原声 | 持久WebVTT 0.25～0.75秒映射、实际烧录帧、无音0次ASR+合法静音、ASR失败warning+原声可解码 | 真实ASR文字/时间人工抽查阻塞 |
| AT010 配乐淡黑 | FFT混音、淡黑暗帧/时长、缺失/损坏回退、短音乐循环、关闭原声、单片段/过短淡黑warning | S1同计划人工音画评价未执行 |
| AT011 Validator | 0.05秒修复入事件并渲染；未知ID/NaN/越界两次有界重试、第二请求带错误码、无新缓存/计划/成片、旧成片可下载 | 等Reviewer独立复测 |
| AT012 三模式 | auto/collaborative/fine等待点；retry指针；新目标立即fence旧selection/render；运行中旧渲染只可为非当前历史；阶段外工具拒绝 | 等Reviewer；HC才判断交互 |
| AT013 S2 | 离线合成小样缺口action/purpose/fallback、虚构证据拒绝、补拍video_03绑定、旧批准409、缓存代际保留/命中 | **真实S2与真实模型仍阻塞** |
| AT014 工作区恢复 | 完整成功项目重建后计划/对话/prompt/Job/Artifact一致，hash/Range下载；新目标不误显示历史为当前；失败保留旧成片 | 等Reviewer与HC |
| AT015 Job资源 | 同键并发200/201且单Job/对话；真实独立Worker E2E；进程崩溃恢复；分析2/渲染1/总4上限；pending/孤儿对账；超时重试 | 等Reviewer；目标服务器资源实测属DU-14 |

## 当前回归结果

- 边界矩阵阶段全量：143 passed + 9 subtests；加入延迟幂等、完整重启、Artifact对账和v1边界后再次全量：**145 passed + 9 subtests，0 skipped**，见 `raw/pytest-all-recovery.txt`。
- 前端类型检查、**28/28** 组件测试、生产构建通过。
- 真实FastAPI + 独立 `python -m server.worker` + Chromium + FFmpeg：**12/12 E2E**，见 `raw/e2e-boundary-matrix.txt`。
- 唯一环境警告为Starlette TestClient的httpx弃用提示；没有skip被当成通过。

## 验收边界与后续

真实Qwen/ASR新授权配置仍缺失，不能执行冻结S1/S2真实路径、真实模型计数或创作质量结论。独立Reviewer尚未对本切片出具结论，HC-03未执行。RTM因此只记录Developer离线证据，不标DU通过。未push、未合并PR #19。
