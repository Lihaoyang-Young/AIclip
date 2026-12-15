# DU-03 当前恢复点（真实模型验收中）

## 当前状态

- 离线Developer/Reviewer R2已通过；产品prompt修复、验收工具R3-F1～F4、微秒渲染修复均经独立Reviewer签署。
- 全量后端最新 **157 passed +9 subtests，0 skipped**；前端类型检查、28/28及build通过。
- E2E本轮因真实Vite 5173仍在运行触发命令锁，**未启动/未通过**；没有停止用户页面或bypass。历史R2的12/12仍只属于旧目标。
- 真实S1第二次运行：评估和选段成功，首次渲染因微秒往返失败；d7755ff已修复，但当前真实Worker仍是12:38启动的旧进程，**未加载d7755ff**，无真实ASR/Artifact。
- 真实S2两轮评估已完成，结构断言通过；独立Reviewer确认“黄色环与锥体”虚构，**事实质量高严重度失败**，当前revision 2不得批准/渲染；术语及默认prompt_source标签另有低风险项。
- HC-03未进入，DU-03未完成，不启动DU-04；未push/合并PR #19。

## 环境与数据

真实API 8000、前端5173、Worker进程共享 `runtime/du03-real/aiclip.sqlite3`。当前执行shell没有Key；不得读取旧Key、.env或另起无授权Worker。原片只读源 `D:\dev\projects\AIclip\samples\public-acceptance`，hash见 `../dc2358d/samples.md`。

真实S1项目 `1c4ec640-52c9-4915-b938-77aaaf217229`，成功评估 `37a894ecd4c441269db52edfd241f771`、选段 `79722cfa4dcb4d26951614e6d4c6cc0a`，失败渲染 `30e5a5cf13b7456b92e8dd27d02d6c9a`。正式重试应重新走页面，不用诊断脚本代替。

真实S2项目 `78a3cf71-9e2b-46ed-9e86-66b48ff9f631`，Job `53210f068c2b4ce0be43bb735a84fd4e` / `8b5844a4e63d46d983c29cd43ae3eba6`。

## 恢复后的顺序

1. 读tasks/DU-03、ROADMAP、RTM、本文件及d7755ff/eed9a37证据；确认git status和最新SHA，不覆盖用户改动。
2. 用户在原授权Worker窗口Ctrl+C并运行 `.\.venv\Scripts\python.exe -m server.worker`，加载d7755ff或更新修复。若代码再变仍需重启。
3. 按 `review.md` 处理S2-F1：当前revision 2禁止批准/渲染。Worker可用后按相同冻结参数重跑两轮并重新核对事实；若修改prompt/Skill/参数，先登记新冻结版本和diff，再重跑两轮。其他低风险术语与prompt_source元数据分别修复，不能借标签修复冒称S2通过。
4. Worker加载正式修复后运行 `node scripts/du03_real_acceptance.mjs s1 runtime/du03-real-acceptance/s1-20261215-04`（若已有同名目录用新序号），完成真实ASR、MP4、完成后应用cache=0新增调用。
5. 用 `scripts/du03_verify_real_media.py` 对 `s1-rendered.json` 和下载MP4独立校验；检查ASR meta/字幕、完整解码、抽帧及人工音画。post-cache快照不能用于媒体工具。
6. S2若需重跑使用新运行目录，保持冻结goal/target/Skill/参数；实际事实质量须重新核对。
7. 在正式前端不占用测试锁或采用独立检出环境重跑E2E；随后累计Review，全部AI门槛通过才进入唯一HC-03并发布GitHub人审。

所有真实用量/费用如实记录，未知费用不填0。证据不包含Key、Cookie、本地账号密码、Base64或整段媒体。
