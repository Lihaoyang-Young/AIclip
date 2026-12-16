# R-05-1 实际 FFmpeg 媒体检查记录（合成测试媒体）

日期：2026-12-16。全部由 Reviewer 的 `runtime/du05-review-r1/repro_http_e2e.py` 通过真实独立 Worker 进程、真实 FastAPI 上传/导出/下载链路生成；输入为 ffmpeg lavfi 合成的 2s 红色 320x180@30 + 1kHz/48k 正弦测试视频。未使用私有素材、旧 Key 或付费 Provider。

## 导出文件（位于 runtime，不提交二进制）

| 文件 | Timeline revision | 大小 bytes | sha256（与 Artifact.content_hash 一致） |
| --- | --- | --- | --- |
| `runtime/du05-review-r1/m/012335/out/vol04.mp4` | 3（手动音量 0.4） | 50223 | `b6889070b3b03a58d2b77466250320f1efeb06fed2c586d105c6cefb083cb84b` |
| `runtime/du05-review-r1/m/012335/out/vol10.mp4` | 4（手动音量 1.0） | 49717 | `3763877b3d55544dff34e3ce4d8f8dda2f1a834549388927bb933f16e0084a75` |
| `runtime/du05-review-r1/m/012335/out/trim05.mp4` | 5（联动裁切到 0.5s） | 11614 | `616300caf17c664c62a26d1a472e64bf429e320b4e70a40955fc33d28192962d` |

## 独立实测值（脚本实际 ffprobe / ffmpeg / numpy 输出，详见 `review-http-e2e-3.txt` 的 I1/I2）

- `vol04.mp4`：format duration `2.0s`；视频 `h264 / yuv420p / 1280x720 / avg_frame_rate 30/1 / nb_read_frames 60`；音频 `aac / 48000Hz / 2 channels`；`ffmpeg -v error -xerror -f null` 完整解码 exit 0；0.1s 抽帧 RGB 均值 `[253.0, 0.0, 0.0]`；0.10–0.25s 1kHz PCM 投影幅度 `1160.52816`。
- `vol10.mp4`：format duration `2.0s`；视频 `h264 / yuv420p / 1280x720 / 30/1 / 60 frames`；音频 `aac / 48000Hz / 2 channels`；完整解码 exit 0；RGB 均值 `[253.0, 0.0, 0.0]`；1kHz 幅度 `2901.79274`。
- 响度比：`1160.52816 / 2901.79274 = 0.3999`（Test 预注册接受范围 0.30–0.50），实际导出音频随 0.4/1.0 音量变化约 0.4 倍，非静音/非仅JSON。
- `trim05.mp4`：format duration `0.5s`；`h264 / yuv420p / 1280x720 / 30/1 / 15 frames`；音频 `aac / 48000Hz / 2 channels`；完整解码 exit 0；RGB 均值 `[253.0, 0.0, 0.0]`；1kHz 幅度 `2901.79274`；下载 sha256 与 Artifact hash 一致。
- 正式 Playwright 全量中 `web/e2e/du05.spec.ts` 测试体 13.0s 通过（其内部也做 FFprobe/完整解码/0.2s 抽帧/音频幅度断言）；上表为 Reviewer 独立脚本自行生成并独立测量的媒体，不是采信 Developer hash。

## 限制

- 全部为合成媒体/隔离 loopback Provider 工程证据；正式真实 Qwen/ASR 模型验收因无授权/配置仍阻塞，不能以此代替。
- 仅 Windows 本机实测，无目标服务器性能/并发基准、无 Firefox/WebKit/移动端测试。
