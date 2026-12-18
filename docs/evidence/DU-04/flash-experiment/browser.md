# 主代理本地浏览器中间验证

状态：Developer中间验证，不是独立R-04或HC-04结论。

2026-12-15在本机API18004/Vite15174、专用`runtime/du04-hc-20261215`中注册临时测试账号并准备项目。所有媒体由FFmpeg lavfi生成，不含私人素材；没有执行素材评估/ASR/生成任务。

实际页面完成：上传两视频一音乐 → 进入智能剪辑 → 分别加入时间轴 → 添加0.5～2.5秒字幕 → 音乐音量设0.15 → 导出当前Timeline。导出Job成功，Timeline revision 6；下载对应文件经FFprobe和完整FFmpeg解码通过，7秒/210帧、H.264/yuv420p/AAC、720p30/48k立体声。浏览器控制台检查无error。

中间证据：

- [预览截图](browser-preview-intermediate.png)：1秒位置显示实际动态图与字幕。
- [IR](browser-ir-intermediate.json)、[FFprobe](browser-probe-intermediate.json)、[媒体清单/hash](browser-media-intermediate.json)。
- 实际成片位于清单列出的本地runtime路径，不把完整媒体嵌入可分享仓库。

浏览器工具的坐标点击两次返回`DOM.getNodeForLocation: No node found at given location`；检查页面确认未发生加入后，用同一DOM按钮的`click()`事件完成操作。上传/选择/输入仍使用浏览器工具。此项不是“真实指针点击通过”的证据；Playwright另做完整交互验证。

截图时代码仍在并行修复，不把这些中间产物冒充最终候选提交或最终验证。真实听音、主观同步与创作质量留给HC-04。
