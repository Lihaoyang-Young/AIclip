# DU-03 配乐边界修复与复测

日期：2026-12-14。基线保存提交：`6818978518122066a83bc8d95b833d5ac44ebb84`。本记录只证明本地受控 Provider + 真实 FastAPI/SQLite/FFmpeg 的工程行为，不是真实 Qwen/ASR 或 HC-03 通过。

## 首次失败（原样保留）

- `raw/pytest-du03-assets.txt`：5 failed、1 passed。新增 `media_type` 后 INSERT 占位符多一个，视频上传 500；音频探测强制 `-f mov`，合法 WAV 返回 422。
- `raw/pytest-music-first.txt`：2 failed，均在前置视频上传阶段，尚未执行频谱/淡黑断言。
- `raw/pytest-music-after-upload-fix.txt`：上传修复后仍为 2 failed。Core 要求配乐在当前 attempt 目录内，直接传媒体库路径使 assessment 以 internal_error 结束。
- 第一次 `npm run check`：TypeScript 快照缺少 `music_asset_id`，`Job.result` 为 unknown；随后 Vitest 精确请求断言发现新增 `music_asset_id` 未登记。未删除或放宽这些检查。

## 修复

1. 修正 Asset INSERT 参数数；音频 FFprobe 按真实内容自动识别，再限制 WAV/MP3/MOV 和完整音频元数据。
2. 每个 Job attempt 将所选音乐复制到独立工作目录，冻结 Core 输入。复制失败使用不存在的任务内路径，由 Renderer 输出可见回退；损坏文件由真实 FFmpeg 读取失败回退。
3. 重新导出真实 OpenAPI 与 TypeScript 类型；`Job.result.warnings` 经 unknown 运行时收窄后显示。
4. 前端测试同时验证：audio Asset 不进入分析 `asset_ids`、所选 `music_asset_id` 被提交、配乐回退 warning 可见。

## 修复后实测

| 命令 | 结果 | 原始输出 |
| --- | --- | --- |
| `python -m pytest tests/p3/test_du03.py -q` | 6 passed | 终端实测；完整结果同时见全量日志 |
| `python -m pytest tests/p3/test_du03_workflow.py -k music -q` | 2 passed、3 deselected | 终端实测；完整结果同时见全量日志 |
| `python -m pytest tests/p3/test_du03.py tests/p3/test_du03_workflow.py tests/p3/test_du03_jobs.py -q` | 15 passed | 终端实测 |
| `npm --prefix web run check` | 类型检查、26/26、生产构建通过 | `raw/web-check-after-music-fix.txt` |
| `python -m pytest -q` | **117 passed、9 subtests passed、0 skipped** | `raw/pytest-all-after-music-fix.txt` |
| 使用项目 `.venv` 执行 `npm --prefix web run test:e2e` | **11 passed** | `raw/e2e-after-music-fix-venv.txt` |

`raw/e2e-after-music-fix.txt` 保留一次环境启动失败：Playwright 未继承项目 `.venv`，系统 Python 缺少 jsonschema，0 个用例执行。显式把 `.venv/Scripts` 放入 PATH 后重跑通过；这不是产品用例失败或通过。

## 真实媒体断言

两个参数化用例均以 FFmpeg 现场生成 2 秒视频和 330 Hz WAV，使用本地 HTTP Provider 产生两个 1 秒片段，经持久 assessment/selection/render Job 和人工批准：

- FFprobe 时长为 2 秒，容差保持最多 2 个 30fps 输出帧。
- 对导出音频实际解码为 48kHz PCM 并做 FFT；330 Hz 分量大于 1000 Hz 原声分量的 5%，证明配乐进入成片。
- 对接缝 1.0 秒和 0.2 秒实际取帧；接缝暗帧 `max < 80`，对照帧 `max > 100`，总时长不延长。
- 分别删除和损坏内部音乐文件后重新执行完整流程；render succeeded，Job warning 包含“配乐不存在或无法读取”，新成片可解码，上一成功 Artifact 仍通过 hash/size/Range 校验。

## 未完成边界

真实 Qwen/ASR 新授权配置仍缺失；S1/S2 真实模型验收、DU-02 AT006 的真实模型调用计数、独立 Reviewer 和 HC-03 均未完成。媒体替换缓存矩阵、S2 缺口/补拍和运行中删除累计补验继续在本 DU 内推进。未 push、未合并 PR #19。
