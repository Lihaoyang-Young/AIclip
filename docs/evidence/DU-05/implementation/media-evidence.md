# DU-05 真实FFmpeg输出与信号验证记录（合成测试媒体）

日期：2026-12-16。以下媒体均由测试代码用本机真实FFmpeg从合成lavfi源（红/蓝色卡+1kHz正弦音）与真实Timeline导出，经真实FFprobe、完整解码、抽帧RGB均值与DFT/正弦投影幅度检查；不含私有素材，仅记录hash/实测值，不把二进制媒体提交进Git。前两个文件来自最终后端全量运行（pytest临时目录保留现场）中的`test_du05_vertical_manual_volume_agent_trim_undo_redo_and_real_export`，第三个来自完整Playwright E2E的`e2e/du05.spec.ts`。

## 1. Agent裁切 + 手改保护音量（Timeline revision 10）

- 文件：`agent-trimmed-r10.mp4`，12072 bytes
- sha256：`2edc74634b11adb5894af94dc666f4c7a77d77b48a98a5cbb0a8a123ae8821d7`
- ffprobe：duration `0.500000`；视频 `h264 / yuv420p / 1280x720 / 30/1 / nb_read_frames=15`；音频 `aac / 48000 / 2 channels`
- 完整解码：`ffmpeg -v error -xerror -i ... -f null -` exit 0
- 0.1s帧RGB均值：`[253.0, 0.0, 0.0]`
- 1kHz正弦投影幅度（0.10–0.25s）：`1160.53`

## 2. 撤销Agent与手动音量后（Timeline revision 12）

- 文件：`manual-full-r12.mp4`，49717 bytes
- sha256：`3763877b3d55544dff34e3ce4d8f8dda2f1a834549388927bb933f16e0084a75`
- ffprobe：duration `2.000000`；视频 `h264 / yuv420p / 1280x720 / 30/1 / nb_read_frames=60`；音频 `aac / 48000 / 2 channels`
- 完整解码：exit 0
- 0.1s帧RGB均值：`[253.0, 0.0, 0.0]`
- 1kHz正弦投影幅度（0.10–0.25s）：`2901.79`

**信号结论**：Agent裁切版本经过受保护音量0.4增益 vs 撤销后音量1.0版本，测得幅度比 `1160.53 / 2901.79 = 0.3999`，落在测试预先断言的`0.32–0.48`范围，验证受保护手动音量在允许的Agent裁切后保留，且撤销恢复真实音频状态；两次下载hash均与Artifact `content_hash`一致。

## 3. 完整E2E混合GUI/Agent最终revision真实导出

- 文件：`du05-final-r11.mp4`，37290 bytes
- sha256：`0625fb5136c4dbaba367930a7bb1beab6db81de4f96b88ba34b4f29a6608a3e3`
- ffprobe：duration `1.500000`；视频 `h264 / yuv420p / 1280x720 / 30/1 / nb_read_frames=45`；音频 `aac / 48000 / 2 channels`
- 完整解码：exit 0
- E2E断言：Artifact下载sha256与`content_hash`一致；0.2s帧裁剪区域RGB均值红通道>180、蓝通道<20；1kHz音频幅度>250（防止静音/丢音轨）。
- 场景包含：手动音量保护 → Agent裁切一次提交/一次撤销重做 → 逐字段授权消费一次提交 → 刷新重开后撤销 → 移除上下文芯片后Provider请求不含被移除Clip ID → 延迟Agent运行期间手动裁切使Agent迟到结果409冲突不覆盖 → 最终真实FFmpeg导出。

## 4. 复现方式

后端：`.venv\Scripts\python.exe -m pytest tests/p3/test_du05.py::test_du05_vertical_manual_volume_agent_trim_undo_redo_and_real_export -q`（沿用既有FFmpeg/FFprobe在PATH）；
E2E：`$env:Path="$PWD\.venv\Scripts;$env:Path"; npm --prefix web run test:e2e -- e2e/du05.spec.ts`。临时输出目录不登记绝对路径；媒体hash与断言值见上。正式Qwen/ASR真实模型验收仍未执行（阻塞见summary.md）。
