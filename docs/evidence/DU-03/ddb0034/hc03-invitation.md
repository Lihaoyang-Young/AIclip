# HC-03 邀请（已发布 PR #20，等待人审）

发布入口：[https://github.com/Lihaoyang-Young/AIclip/pull/20](https://github.com/Lihaoyang-Young/AIclip/pull/20)。当前仍是待 Human，不是通过记录。

## 待验收范围

- 产品代码：`651b6ba4f8a8f04924322c9beb72cf7f5806e66a`；最终PR HEAD以发布时记录为准。
- 正式入口：`http://127.0.0.1:5173`；API/Worker使用同一当前授权数据目录。
- 公开原片：`D:\dev\projects\AIclip\samples\public-acceptance\S1`，只读源，不修改。
- 技术证据：S1 `../5161caa/summary.md`；同计划对照 `../8eff7bc/summary.md`；注册变更 `../651b6ba/review.md`；S2 v6 `summary.md`/`review.md`。

## 5步体验

1. 打开5173，注册一个新的本机账号（现无固定人数上限），新建“素材项目”，按顺序上传S1/01-context、02-match、03-result。
2. 目标填：`制作38秒机器人比赛短片：先交代场地/现场，再展示机器人比赛过程，最后呈现可见最终比分或结果；保留原声并烧录真实识别字幕。` 自定义prompt填冻结英文文本（见 `../5161caa/raw/frozen-s1-request.json`）；38秒、collaborative、字幕/原声开、配乐/淡黑关。评估后核对计划并确认创作计划、确认开剪。
3. 在交付阶段实际看片/听音并下载MP4。核对场地→比赛→76:110/WINNER结果、烧录字幕、原声和故障warning；明确记录ASR文字/时间、音画及创作质量，不以能解码代替质量。
4. 刷新并复开项目，确认计划/Job/成片仍在；回到素材准备修改目标（例如36秒）并重新评估，再到交付确认上一成功成片仍可预览/下载，新失败/未批准内容不覆盖它。
5. 在PR的HC-03评论回复具体观察、问题和明确“通过/不通过”。通过才允许DU-04；不通过则回DU-03修复并复验同一HC。

## 已知限制（不是隐藏失败）

- S1真实ASR为2成功1失败，video_01警告并跳过；需人工听音确认其余5条字幕。配乐/淡黑对照是Core/FFmpeg诊断，不是页面重导。
- S2 v6有3项低严重度精度残留：机器人数量、小边界偏差、桌前双手描述；无阻断虚构，抓取和结果缺口仍诚实保留。S2未渲染。
- 实际模型费用/请求ID未知，不填0；Chromium为主，未验Firefox/WebKit；未做生产部署。
- 原HC-02只覆盖旧10人契约；取消上限已AI审查，仍需本次HC体验注册和项目隔离。

本文不包含账号密码、Key、Cookie或Base64。用户已明确授权push和新建PR；未授权合并。
