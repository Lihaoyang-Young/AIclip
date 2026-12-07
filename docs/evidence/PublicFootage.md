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
