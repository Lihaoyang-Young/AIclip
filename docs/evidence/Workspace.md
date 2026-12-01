# 创作工作区验证

## 校园 Vlog 冒烟

2026-12-01 使用 V0.1 的公开篮球画面和合成对白，走默认 Streamlit 工作区。先评估，再确认创作计划，最后确认开剪。两次千问调用分别用于评估与选段，字幕由语音识别生成。

```powershell
python -m scripts.check_workspace outputs/phase2-v01-live-14d570a7/sample/intro.mp4 outputs/phase2-v01-live-14d570a7/sample/action.mp4 --target 12 --subtitles --goal 'Use video_01 as the spoken introduction from 0 to 7s and video_02 as the practice scene for about 5s. Report missing event ending based on evidence.'
```

创作计划第 1 版指出可覆盖场地交代和练习经过，缺少可确认的活动收尾。建议拍摄入篮后的反应、集合或队员离场，说明了各自如何收束故事。第 2 版剪辑按开场 `[0, 7)` 和练习 `[0, 5)` 输出 12.000 秒 MP4。页面出现预览和下载入口。FFprobe 检查到 H.264 视频、AAC 音轨和 `mov_text` 字幕轨，FFmpeg 完整解码音视频通过。

本地目录 `outputs/phase2-workspace-d_cqt2k2/20261201-205039-4a8aba/` 保存 `tool_events.jsonl`、场景快照、创作计划、校验结果和成片。公开视频和合成对白用于冒烟，正式校园样例仍待登记。

## 路线图检查

| 用例 | 已验证 | 正式验收缺项 |
| --- | --- | --- |
| AT-05 | 同版本的场景配置可覆盖允许偏好，硬规则不可覆盖，评估时写入任务快照 | S1、S2 正式素材 |
| AT-06 | 边界修复后复查，未知来源或显著越界失败，模型重提最多一次，非法方案无法进入渲染 | 已有程序证据，随正式成片再回归 |
| AT-07 | 三种模式的确认节点，精细模式偏好确认，过期批准和阶段外工具请求被拦截 | 随 AT-11 回归 |
| AT-08 | 真实模型识别收尾缺口并生成补拍建议。页面回归覆盖修改目标后重评估及缺口更新 | 用实际补拍片段复测 |
| AT-09 | 真实页面确认和导出。回归覆盖对话更新、版本更新及旧产物保留 | S1 正式素材 |
| AT-10 | 口播和篮球策略已接入同一管线 | 按样例核对段落和动作 |
| AT-11 | 坏输入、超时、渲染失败、非法模型提案、重复审批和上次成片保留回归 | 随正式 S1 成片回归 |
| AT-12 | 提供脚本从实际 Streamlit 入口复现并保存探测结果 | 真实 S1 干净环境复现 |
