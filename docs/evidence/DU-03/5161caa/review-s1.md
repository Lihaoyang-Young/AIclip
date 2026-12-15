# 真实 S1 与隔离 E2E 独立 Reviewer 结论

**S1技术/AI画面：通过。隔离E2E：通过（仅离线回归）。无高/中阻断；S1-F1低严重度。人工听音/创作质量和HC-03未签。**

Reviewer同一独立会话 `ses_d8aa6a497ffeFZPK39XnzctKXO`。目标 `5161caa27c7045a06bf149cef57aeaf4d08443bb`，读取冻结输入、页面轨迹、原始响应/meta、SQLite Provider事件、下载MP4与获准计划；独立将 `scripts/du03_verify_real_media.py` 重跑至 `runtime/du03-real-acceptance/reviewer-r4-s1-20261215-04`，并额外抽帧。未编辑/push、未读Key、未调用真实Provider。

## 已独立复核

- 冻结38秒、精确自定义prompt、campus/collaborative、字幕+原声、无配乐/淡黑及三输入hash一致；creation/edit plan与Asset绑定可追溯。
- 评估14114、选段12524 total tokens，各一次真实调用；微秒边界修复后计划5.024+21+12秒量化为1141帧/38.033333秒。
- 下载hash/大小、完整解码、帧数、H.264/yuv420p/720p30、AAC/48kHz/双声道全部通过。
- 现场/比赛/76:110+WINNER结果顺序正确，早期颁奖未作为开场；五条烧录字幕逐条可见并在正确片段区间。
- ASR确为2成功+1失败；失败段无虚构对白且有可见警告。未实际听音，不签精确对白/时间或音质。
- 活跃重放是Job去重；完成后缓存Job为0 Provider调用；上一成功Artifact hash/size/pointer不变。

## S1-F1 低：活跃重放重复对话并增加项目revision

`AnalysisService.create_assessment` 在新幂等键、相同活跃输入的场景先写conversation，再由JobStore去重。首次快照project_revision=7、一个用户goal；重放后revision=8、重复用户/系统对话，但仍只有一个 assessment Job和一次Provider调用。截图 `01-s1-creation-plan.png` 可见重复历史。

影响为UI噪声和额外revision，不新增Job/调用、不破坏Artifact，非S1技术阻断。后续应在写conversation前识别活跃同输入Job，并补回归；不得把它冒称为缓存。

## 隔离 E2E

`raw/e2e-isolated.txt`：在独立detached worktree `AIclip-du03-e2e-5161caa`、独立端口15173/18002/19091和临时数据目录运行，12/12通过，41.9秒。使用本地测试Provider和合成媒体，不是Qwen/ASR真实验收。Reviewer检查配置/提交/日志，未重复运行。

## HC前边界

仍需修正后的真实S2、人工听音/创作评价、HC要求的修改目标及失败保留演示。S1样例中的同计划配乐/淡黑/缺失回退若要求真实对照，仍须另行执行；离线覆盖不能冒称真实对照。本签署不代表DU/HC通过。
