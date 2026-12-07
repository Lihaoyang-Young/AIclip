# 公开赛事验收素材

2026-12-07 下载了 DVIDS 两场独立的学生机器人比赛。素材保存在 `samples/public-acceptance/`。六段测试输入按下表从发布方素材包取样，保留原有视频与音频，统一转成 720p MP4。所有文件均经 FFprobe 确认有视频和音轨。

| 样例 | 本地文件 | 发布方素材及区间 | 检查内容 |
| --- | --- | --- | --- |
| S1 完整事件 | `S1/01-context.mp4` | `school-broll.mp4`，90–114 秒 | 赛事场地与现场介绍 |
| S1 完整事件 | `S1/02-match.mp4` | `school-broll.mp4`，221–254 秒 | 机器人在场地中活动 |
| S1 完整事件 | `S1/03-result.mp4` | `school-broll.mp4`，274–297 秒 | 现场比分屏和红方胜出的画面 |
| S2 缺失样例 | `S2/01-interview.mp4` | `maxwell-interview.mp4`，0–36 秒 | 主办方英文采访 |
| S2 缺失样例 | `S2/02-venue.mp4` | `maxwell-broll.mp4`，0–22 秒 | 场馆全景、参赛人员和比赛场地 |
| S2 补拍样例 | `S2/03-pickup.mp4` | `maxwell-broll.mp4`，25–48 秒 | 比赛场内机器人的近景和操作过程 |

S1 是德国凯泽斯劳滕高中举办的 FIRST 机器人锦标赛，发布方标记为公共领域，署名 Christian Conrad、Kevin Henderson，经 DVIDS 发布。[项目页面](https://www.dvidshub.net/video/914149/first-robotics-tournament-b-roll-1080p)

S2 是美国阿拉巴马州 Maxwell 举办的本地学校机器人比赛。采访和现场素材来自同一场活动，发布方标记为公共领域，署名 Elizabeth Figueroa 等，经 DVIDS 发布。[采访](https://www.dvidshub.net/video/954363/maxwell-hosts-robotics-competition-local-schools-b-roll-package) · [现场素材](https://www.dvidshub.net/video/954353/maxwell-host-robotics-competition-local-schools-b-roll-package) · [使用条款](https://www.dvidshub.net/about/copyright)

Cinestudy 的纪录片项目提供同场活动采访和现场画面。Google Drive 可读取文件清单，实际下载请求超时。Stray Cinema 的旧域名已跳转到其他站点。[Cinestudy 项目](https://cinestudy.org/2026/02/20/edit-this-podcast-documentary/)

在 Windows 仓库根目录运行 `.\scripts\prepare_public_footage.ps1`，可从 DVIDS 重新下载并核对原片哈希，再生成六个测试片段。原片合计约 660 MB，媒体保存在 Git 忽略的 `samples/public-acceptance/`。

## S1 实跑

用 `scripts.check_workspace` 从页面上传三段素材，指定 38 秒、保留现场声并开启字幕。真实模型生成的方案使用了三个输入，包含现场与比赛画面，以及可见的最终比分。页面完成两次确认并导出 38.000 秒 MP4。FFprobe 确认有视频、音频和字幕轨，FFmpeg 完整解码通过。

成片位于 `outputs/phase2-workspace-onyefm8w/20261207-152331-d35028/edit-2-5mr2bu0l/render-8jyjj9qs/output.mp4`。待人工复核开场使用颁奖画面是否打乱赛事顺序，以及英语播报字幕是否和原话一致。

## S2 补拍对照

两轮使用相同剪辑目标，要求尽量以机器人实际操作的近景收尾。第一轮仅上传采访和场馆素材。AI 找到可以临时收尾的场地镜头，同时指出缺少机器人工作特写，建议补拍抓取或搬运动作及同期声。第二轮加入 `03-pickup.mp4` 后，计划改用 `video_03` 的抓取道具镜头收尾。两轮分别导出 30.033 秒和 32.000 秒，均有字幕轨，音视频完整解码通过。

本次对照在两个独立任务中执行。同一任务追加素材后的状态更新已有自动化回归覆盖。补拍前模型将已有的备选素材填入结果节点，补拍建议保存在该节点的降级说明中。工作区已增加对这类建议的展示。

- 补拍前产物 `outputs/phase2-workspace-ynbt2db3/20261207-152557-0e083d/edit-2-n5i35iqd/render-qd_0w7ae/output.mp4`
- 补拍后产物 `outputs/phase2-workspace-i3s_ko54/20261207-152816-b3054f/edit-2-vudwtv1z/render-lxezvfdg/output.mp4`

## 发布前复验

S1 按场地、比赛、比分的顺序重新剪辑。校验后的方案从第一段原片的 19.000 秒开始，排除了前面的颁奖画面。成片 38.033 秒，保留原声和三条英文字幕，音视频完整解码通过。字幕文本和语音识别时间已提取，仍需按原声人工抽查。

- 成片与字幕保存在 `outputs/phase2-workspace-inuaw4hx/20261207-155837-6648f1/edit-2-s_o_nu9e/render-p5imd3ro/`。
- 建议抽查成片 16.473–17.833 秒的 “Guys, what are you doing?” 和 34.633–36.393 秒的 “Team Red takes it all!”。

S2 用 `scripts.check_workspace --pickup` 在一个页面会话内两次评估、确认并导出。补拍前模型明确指出缺少操作特写，并用场地画面暂时收尾。追加素材后原始两份素材的编号和路径保留，新增素材登记为 `video_03`。创作计划由第 1 版更新到第 3 版，新剪辑方案用机器人操作近景收尾，两版成片分别为 27.033 秒和 30.000 秒。脚本验证了重新评估时仍能获得上一版成片，以及新导出后旧文件仍可访问。两版均有字幕且通过音视频解码。

- 同一任务的计划、两版成片和 `pickup_check.json` 保存在 `outputs/phase2-workspace-qq57qayq/20261207-155247-df0b02/`。
- `python -m pytest -q` 通过 66 项测试和 9 个子测试。

人工看片确认补拍后收尾更清楚。S1 看片反馈字幕不可见：旧版有三条识别结果，保存为可选字幕轨，在所用播放器中未直接显示。现改为启用字幕时直接写入画面。用原复验成片和同一份识别结果重导出，35 秒截图可见 “Team Red takes it all!”；FFmpeg 完整解码和实际帧像素回归通过。新版位于同一 `edit-2-s_o_nu9e/` 下的 `render-visible-subtitles/output.mp4`。用户复听后确认约 17 秒和 35 秒处的抽查字幕与原话一致。

### 干净环境与配乐转场（AT-04、AT-12）

从 `36282f4` 导出干净源码，在新建 Python 3.13 虚拟环境中按 README 安装 `requirements-dev.txt`。66 项测试和 9 个子测试通过，随后从 Streamlit 上传 S1，用真实模型评估和选段，经两次确认导出。调用 `scripts.check_workspace`，目标 38 秒，开启字幕、淡黑转场，上传带短淡入淡出的 2 秒 330 Hz 测试配乐。经探测，成片 38.033 秒，H.264 和 AAC 均能完整解码。节目从场馆全景开始，用机器人比赛过程衔接比分画面。字幕显示机制正常；语音服务对开场区间返回一次识别失败，应用提示该段字幕跳过，保留其余可用字幕和现场声。

用同一剪辑方案从固定方案页面重跑，开启配乐但不提供文件，禁用转场。页面提示配乐不可用并继续按原声导出，时长仍为 38.033 秒且完整解码。对照成片实测，5 秒和 27 秒附近，启用淡黑的视频出现黑帧，对照版保持原画面。在 1、12 和 33 秒起的三个一秒音频窗口，配乐版的 330 Hz 分量均高于对照版的 6 倍，印证了配乐实际混入并循环。原声保留由开场与赛事音轨和带原声的对照版核验。

- 新环境成片、`effects.json`、`comparison.json`、探测报告、计划及日志：`outputs/phase2-release-clean/`。
- 缺文件对照、被复用的剪辑方案、提示及探测报告：`outputs/phase2-release-fallback-1xn3l9u1/`。

### 对话改剪（AT-09）

在同一个真实 S1 任务中先导出初版，再通过对话要求开场最多 3 秒，且从 `video_01` 的 20 秒或更晚开始。页面要求重新评估并确认，期间仍显示旧成片。新方案将开场改为 `[20.000, 23.000)`，成片从第 2 版更新到第 4 版。预览、下载指向新版本，旧文件仍可访问，两版均通过音视频解码。

- 两版成片、校验结果和 `chat_check.json`：`outputs/phase2-release-chat-bqbid11d/20261207-205556-2afb9c/`。

### 场景复用与扩展（AT-05、AT-10）

检查 S1 对话任务和 S2 同任务补拍的 `skill.json`，均来自 `campus` 1.0。S1 使用 38 秒且关闭字幕，S2 使用 30 秒且开启字幕，两任务和各自后续版本的快照保持独立。自动化测试验证结构节点不能被覆盖。

口播用 Maxwell 真实采访的 0–36 秒复跑，目标 24 秒。模型先保留赛事主题，再保留参与学校与活动目的，最后选取主办方谈 STEM 的段落。输出 21 秒并完整解码。第一次字幕有一条被跳过，按同一方案重试语音识别得到段落文本，最后仍出现被切断的后续话头。产物与字幕见 `outputs/phase2-workspace-kvy4timh/20261207-210044-228a82/edit-2-8chzimob/render-subtitle-review/`。篮球已有[独立实跑证据](Workspace.md#扩展场景)，其动作边界未由看片人核对。两个扩展可作为演示案例；本发布候选将口播句尾完整性与篮球动作边界的正式验收标为降级。校园活动核心验收不依赖此降级。
