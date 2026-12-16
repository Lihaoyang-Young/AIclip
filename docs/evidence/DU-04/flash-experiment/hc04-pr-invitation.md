# DU-04 多轨时间轴：请组员审查并执行 HC-04

## 当前结论与审查请求

**本 PR 提交 DU-04 实现与体验要求，请组员进行代码审查，并由负责 HC-04 的组员实际操作、看画面、听声音后记录人类结论。当前仅独立 AI 技术复审通过，HC-04 尚未执行；请勿直接合并或把 CI/AI 通过当作人类通过。**

- 独立技术通过的产品提交：`ad24d2f6a7229a8e7b8a13cf393015c8c3c65fa7`。
- 开发基线：DU-03 合并点 `269241e45f9a72c0ae2b0efde15709988bc158b8`；已同步文档 main `1e1d601`。
- 后续提交只整理文档/证据和本体验邀请，不改变上述产品代码。查看 PR 最新 HEAD，并核对 `git diff ad24d2f -- server tests contracts web` 为空。
- 本 PR 只负责 DU-04；DU-09 由其他组员负责，不包含其产品代码，不要求合并另一线或跳过各自 HC。

## 已实现内容与技术证据

统一 Timeline IR；视频/原声/音乐/字幕四轨；添加、裁切、移动、排序、替换、删除；字幕文字与时间、音乐位置/长度与音量；原片/代理即时预览；CAS/幂等/批次原子写；旧计划一次迁移及旧字幕恢复；真实 FFmpeg 导出与上次成功成片保护。

独立 Reviewer 对同一产品提交实际复测：

| 检查 | 实际结果 |
| --- | --- |
| 全量后端 | 214 passed + 9 subtests passed，无 skip |
| 前端 | 65 tests passed，typecheck/build 通过 |
| 官方 Chromium E2E | 18 passed，含逐项编辑后的 10 次真实导出 |
| 重复导航 | 5/5 通过 |
| 媒体 | 真实 FFprobe、完整解码、抽帧、PCM/频谱及旧字幕恢复 UI 检查通过 |

- [独立 R2 完整结论](review-r2.md)（R1 六项全部关闭，原失败仍保留）
- [证据/需求覆盖索引](summary.md)
- [唯一 HC-04 记录](human.md)
- [Flash 子智能体分工、耗时及返修观察](experiment.md)

## 审核机启动（Windows PowerShell）

开发者的 `127.0.0.1:18004` 只在开发者本机有效，组员请在自己的干净检出/隔离目录启动。不要强制切换、清空或覆盖已有工作；不要删除旧账号、项目、SQLite 或媒体。

环境需要 Python 3.13、Node.js 24/npm、PATH 中可用的 FFmpeg/FFprobe。

```powershell
git fetch origin
git switch --track origin/feat/phase3-du04
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
npm ci --prefix web
npm --prefix web run build
```

如果本地已存在该分支，请自行核对后更新，勿用强制 checkout/reset 覆盖自己的改动。本 PR 不要求公网部署或改远端保护。

**窗口一：API 与已构建页面**

```powershell
$env:AICLIP_DATA_DIR = "$PWD\runtime\hc04-review"
$env:AICLIP_SECURE_COOKIES = '0'
$env:DASHSCOPE_API_KEY = ''
$env:AICLIP_BUILD_COMMIT = (git rev-parse HEAD).Trim()
.\.venv\Scripts\python.exe -m uvicorn server.app:app --host 127.0.0.1 --port 8000
```

**窗口二：Worker（同一仓库目录，必须设置同一数据目录）**

```powershell
$env:AICLIP_DATA_DIR = "$PWD\runtime\hc04-review"
$env:AICLIP_SECURE_COOKIES = '0'
$env:DASHSCOPE_API_KEY = ''
.\.venv\Scripts\python.exe -m server.worker
```

打开 <http://127.0.0.1:8000>，注册自己的本机测试账号。此 HC 纯手动剪辑不需要 Key，不需要“开始素材评估”或付费调用；不得读取旧 Key。`Secure Cookie=0` 仅用于本机 HTTP。

### 样例

优先使用自己有权使用的两段短视频及一段音乐，检查真实音画感受；媒体留在本机，不把私有视频、密码、Cookie 或 Key 发到 PR。

没有素材时可运行下列命令生成公开算法合成的测试图/音调，仅用于验证剪辑变化，不替代真实作品的创作质量评价：

```powershell
New-Item -ItemType Directory -Force runtime\hc04-samples | Out-Null
ffmpeg -nostdin -v error -xerror -y -f lavfi -i "testsrc2=size=640x360:rate=30:duration=4" -f lavfi -i "sine=frequency=600:sample_rate=48000:duration=4" -map 0:v:0 -map 1:a:0 -c:v libx264 -pix_fmt yuv420p -c:a aac runtime\hc04-samples\pattern-a.mp4
ffmpeg -nostdin -v error -xerror -y -f lavfi -i "smptebars=size=640x360:rate=30:duration=3" -f lavfi -i "sine=frequency=900:sample_rate=48000:duration=3" -map 0:v:0 -map 1:a:0 -c:v libx264 -pix_fmt yuv420p -c:a aac runtime\hc04-samples\pattern-b.mp4
ffmpeg -nostdin -v error -xerror -y -f lavfi -i "sine=frequency=320:sample_rate=44100:duration=5" runtime\hc04-samples\music.wav
```

## HC-04 六步体验要求

1. **建项目与上传**：从素材入口建项目，上传两视频一音乐，进入“智能剪辑”。在“选择素材”中把同一视频加入两次，再加入另一视频与音乐。预期出现四轨，原片仍可单独查看。
2. **裁切、移动与排序**：选第一段修改“保留原片从/到”并保存，确认第二次使用的同一素材不被一起改坏；调整成片位置，再使用前移/后移改变顺序。预期联动原声跟随，独立音乐不被无提示推动。
3. **替换与删除**：用另一视频替换一个片段，再删除一个片段。预期原素材不删除；删除保留黑场/静音空隙，排序则明确紧密排列。确认这些规则容易理解、结果符合页面提示。
4. **字幕与音频**：添加并修改字幕文字和显示时间，改变音乐位置、保留区间/长度与原声音量；试用“保持联动/仅编辑当前轨”。预期字幕内容/时间正确，其他独立轨不意外错位。
5. **即时预览**：拖动播放位置并完整播放，检查顺序、裁切、字幕、音量、空隙及音画同步；无需每次等待全片渲染，页面显示当前 Timeline revision。若感觉卡顿、听不到声音、字幕漂移或规则不清楚，请如实记录。
6. **导出与复开**：点击“导出当前 Timeline”，完成后到“成片交付”播放、下载，与即时预览对比；刷新并重新打开项目，确认编辑、字幕、配乐及成功成片保留。请实际看片听音，不只看任务显示“完成”。

技术故障请提供错误提示、操作与必要脱敏截图，由 AI 先排障；不要求人类修改代码或降低验收标准。若需要真实 ASR/旧生产数据升级等额外验证，请先说明所需的新授权和数据范围，不自行恢复旧 Key 或清理数据。

## 请在本 PR 回评

```text
HC-04：通过 / 不通过
审核人员：
时间：
实际检出的完整 SHA：
使用素材：自有/公开短素材/合成样例（不要上传私有视频）
六步体验完成情况：
界面和操作是否容易理解：
预览与下载的顺序/裁切/字幕/音乐/音量是否一致：
音画与创作质量是否可接受：
问题、复现步骤与脱敏截图：
明确接受的已知限制（如有）：
是否允许进入 DU-05：是 / 否
```

普通代码 Review 可另列技术发现；**只有明确的人类 HC-04 结论才可推进下一 DU**。本次请求发布 PR 与审查，不包含合并授权。

## 已知限制

- R04-R2-F01 Low：项目删除与进行中代理发布恰好同时发生时，派生缓存/空目录可能延迟到下次 `recover()` 清理；删除标记仍阻止 API 访问，未发现跨用户暴露。该残余已登记，没有冒称完全无竞态。
- 本轮没有新付费 Qwen/ASR 调用；旧字幕升级按旧状态形状、本地 loopback 与真实 FFmpeg 验证，未做真实旧生产 SQLite 备份升级演练。
- AI 对话直接编辑、undo/redo 属 DU-05，当前页面明确尚未接入，不要求在本 HC 使用。
- 未验证 Firefox/WebKit、正式公网/HTTPS 部署与大文件性能；此 PR 不代表第三阶段完成。
