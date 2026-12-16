# 独立复核

Reviewer：独立子会话 `/root/du09_review`，2026-12-15。基线6560e435，目标为本目录随附源文件差异，固定提交确认及远端CI复核待补。

已自行读取AGENTS、DU09任务、R036/R037、AT036/037、PR最新评论7738210219、服务端_sync_progress、新helper/UI/回归与E2E，不只阅读Developer总结。

实际运行标准npm run check：43项、TypeScript、Vite8.4.2生产构建全通过；后端进度/原子回滚相关4项通过。独立穷举1029组（3种初态×7动作³），每步核对草稿两端、多清单部分完成、来源唯一、对象不变与镜头隔离；将最终patch送真实ShootingService._apply及ShootingPlan校验，1029组全接受且与预期一致。日志与样本见本目录。

目前未发现阻断。尚未实际完成本轮新浏览器运行，待固定SHA的完整CI结果再复核；不代签HC-09。

新增多清单后端用例首次独立运行1失败：测试误将PlanningResponse与含replayed元数据的PlanningCommandResponse直接比较。修复为比较排除仅replayed的完整model_dump后，独立重跑1通过（2.41s），保留重开数据库及失败原子回滚断言。首次失败与修复后日志/XML均随本目录保留。
