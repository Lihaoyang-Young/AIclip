# DU10 输入复验 · 2026-12-17

基线 c3551d6，含既有本地工作区改动。10 条原片未修改，原 Markdown 备份在私有 outputs/du10-inputs/pre-edit-20261217。新版清单在 0257590266205Z 与 0259528474008Z 两轮预检中逐字节一致。前一轮用 du10_reference_preview.py 生成四条参考片，完整解码通过，均为标注参考，未计费。

|场景|必保时长（秒）|参考输出（秒）|
|---|---:|---:|
|S1|23.2|23.2|
|S2|23.5|23.5|
|口播|59.9|59.9|
|篮球|13.05|13.067|

篮球含可选回合的 17.05 秒方案已通过区间检查。逐一移除参考片的必保片段均被拒绝。预检曾误拒校园片头留白，已修复。测试首次缺少 FFmpeg 路径，加入后默认临时目录仍有一项渲染失败，指定短目录后以下 36 项通过，1 项依赖弃用警告。复现时将 FFmpeg 和 FFprobe 加入 PATH，使用全新临时目录。

```powershell
.venv/Scripts/python.exe -m pytest tests/p3/test_du10_freeze.py tests/p3/test_du10_acceptance_tools.py tests/p3/test_du10_events.py tests/p3/test_du10.py -q --basetemp "outputs/t-$([guid]::NewGuid())"
```

口播未完成逐句听审，尤其 S28/S29。未调用真实 Provider，未进行本轮独立验收或签署 HC-10。
