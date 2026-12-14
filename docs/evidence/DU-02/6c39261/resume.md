# DU-02 中断恢复入口

保存时间：2026-12-14。用途：压缩上下文或额度恢复后，从真实 Git 状态继续，不依赖聊天记忆。

**恢复已完成。** 最终独立Review状态见 `review.md` 和 `review-max.md`；本文件其余内容保留为中断时快照，不再作为当前进度入口。

## 中断时快照（已恢复）

- 分支：`feat/phase3-du02`；修复目标提交：`17cc0efe704f92686ad5b60e2bcabeaeacf1cdce`。
- 功能提交：`6c39261`；初始证据提交：`7e41782`。
- 首次独立 Reviewer：退回修复，发现表和实测见 `review.md`。
- 修复实现与回归见 `review-fix-1.md`。修复后独立复查已启动，但因5小时额度中断，**没有通过结论**。
- HC-02未执行；DU-03未开始；DU-02分支尚未push。
- 没有新模型、真实Provider调用、生产部署或远端合并。

## 修复后的已执行结果

- 后端全量：98 passed、9 subtests、0 failed、0 skipped，56.12秒。
- 前端：22/22组件测试、TypeScript和生产构建通过。
- 真实E2E：8/8通过，真实FastAPI/SQLite/Chromium。
- 真实Uvicorn进程重启、10人竞争、两用户越权、迁移回滚和删除回滚均已覆盖。
- 目标范围 `git diff --check b0b8551..17cc0ef` 通过；raw日志保留原始字节。
- 原始日志与哈希见 `raw/`、`artifacts.json`。

## 恢复后必须做

1. 在 `feat/phase3-du02` 检查 `git status` 和 HEAD；若HEAD变化，先审查新增diff，不沿用旧结论。
2. 阅读 `tasks/DU-02.md`、正式验收、DU-03累计补验安排、`review.md`、`review-fix-1.md` 和本文件。
3. 使用独立Reviewer复查 `17cc0ef`。可优先恢复原Reviewer会话 `ses_d8daed4cfffeEnS1Epkn5kliPh`；若上下文不可用，使用新的独立会话，不得由Developer自审代替。
4. 逐项复测R02-01～06，并重跑全量pytest、前端check、真实E2E、OpenAPI/文档/依赖/格式检查。不能只读Developer总结。
5. 只有Reviewer明确“AI复核通过”后，才可把状态改为待Human，并发布同一个HC-02。HC-02未通过前不得开始DU-03。

## 后续成本与Provider约定

- 子代理默认优先选择可维护的 Flash 级、低成本模型；调用前用 models 工具核对当前可用provider/准确ID，不猜测。可评估用户提到的 DeepSeek V4.1 Flash，或其他当前可用Flash模型。
- 阿里平台Key曾被误删；DU-02准备时Alibaba/qwen3.8-flash子代理曾返回不可用，主会话回退默认代理却未主动通知，这是沟通遗漏。后续有Provider不可用时必须明确报告，不能静默回退。
- 不恢复、打印或记录旧Key。DU-03需要真实Qwen/ASR前，由授权人员提供新的有效配置；充值记录不能证明被删除Key仍可用。

## HC-02启动

根README的DU-02命令，数据目录 `runtime/du02`，本机HTTP需显式 `AICLIP_SECURE_COOKIES=0`。体验步骤见 `human.md`。任何当前运行服务只是便利，不是验收证据。
