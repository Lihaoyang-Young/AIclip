# DU-03 真实 S1 成功验收（Developer）

状态：**真实页面路径、真实模型/ASR、独立媒体技术与AI画面检查通过；人工听音/创作质量与HC-03未签。**

## 运行身份与真实用量

- 证据HEAD：`5161caa27c7045a06bf149cef57aeaf4d08443bb`；产品代码：`d7755ff11d519b9348a6fb94fccfa2bcb163d5b4`。
- 项目 `ff13a446-6cec-46df-8e21-27fef5b21c08`；正式React/Chromium、API和14:01重启的授权Worker。
- 评估 `a73aaa637151459ea01f213888161956`：Qwen一次，14114 total tokens；活跃同输入重放返回同Job，0新增Provider调用。
- 选段 `3be3cae314fd4a51be53059582c82407`：Qwen一次，12524 total tokens；一处BOUNDARY_ROUNDING，获准EditPlan revision 2。
- 渲染 `96eb6b53f042417cbde7c5da0accc896`：成功发布 `b20665c9d1124a2da67698bfb81a00d6`。
- 完成后缓存评估 `ef8e858ab2954d07b0f558b13a725505`：新Job，`cached=true`、`provider_calls=0`，无Provider事件，旧Artifact仍ready/current且下载hash不变。
- Qwen合计26638 total tokens。ASR成功用量347+187=534 total tokens；失败段用量未知。请求ID和实际费用未持久化/未知，不填0。

## 独立媒体结果

下载MP4 SHA-256 `ff707d6db2793b01d8549f8f73ccae0fcd93a740288d709a8f312adc4f12729a`，18498309 bytes。独立脚本实际结果：

- 38.033333秒，等于获准量化计划；距38秒1帧，容差2帧。
- 完整FFmpeg解码通过；1141帧等于计划1141帧。
- H.264/yuv420p，1280×720，30fps；AAC 48kHz立体声。
- 5条WEBVTT字幕均可解析，并逐条在12.113、17.233、24.373、26.673、32.673秒抽帧确认实际烧录可见。
- 音轨客观非静音：mean_volume约-16.0dB，max_volume 0.0dB；这不等于人工听音或音质通过。

## ASR与画面事实

真实 `qwen-audio-3.1-asr-flash`：video_02 5–26秒成功、347 tokens；video_03 8–20秒成功、187 tokens；video_01 19–24.024秒失败，无伪造字幕，结果明确警告“video_01 的部分音频识别失败，对应字幕已跳过”。不得写成三段全部成功。

AI抽帧顺序：0–5.033秒为video_01 19秒后的现场观众/场地，无早期颁奖；5.033–26.033秒为机器人比赛；26.033–38.033秒为RED WINS、Finals Match 2的76:110、WINNER和庆祝。片段理由、Asset ID/hash和EditPlan绑定可追溯。

原始MP4只保留在忽略目录 `runtime/du03-real-acceptance/s1-20261215-04/S1-real.mp4`，不嵌入Git证据；raw保存hash、FFprobe、完整解码、字幕和代表帧。

## 待办边界

独立Reviewer签署见 `review-s1.md`。S1-F1低严重度重复对话待修。人工需要实际看片/听声，核对ASR措辞与时间、声画和创作质量；本记录不是HC-03。
