# 需求关联矩阵

功能细节见 [PRD](PRD.md)，用例步骤见 [ACCEPTANCE](ACCEPTANCE.md)，交付顺序见 [ROADMAP](ROADMAP.md)。在这里维护关联和验收证据。

S1 和 S2 使用公开学生赛事素材完成了页面导出及同任务补拍复验，覆盖 AT-01、AT-02、AT-03 和 AT-08 的实跑路径。剩余核对与产物见[公开素材复验](evidence/PublicFootage.md#发布前复验)。

开工基线和现有样例盘点见 [V0.0 验证记录](evidence/V0.0.md)。P0 的正式验收样例与该基线分别登记。

合并后实跑、演示版本和已知限制见[第二阶段交付记录](evidence/Phase2Handoff.md)。2026-12-11 的软件运行修复与待验证边界见[工程收尾记录](evidence/Phase2EngineeringClose.md)。

| 需求 | 优先级 | 目标版本 | 验收用例 | 状态 | 证据 |
| --- | --- | --- | --- | --- | --- |
| P2-R01 多素材与任务上下文 | P0 | V0.1 | AT-01、AT-11 | 通过 | [S1、S2 任务与追加素材](evidence/PublicFootage.md#发布前复验)，[错误回归](evidence/Workspace.md#路线图检查) |
| P2-R02 自动剪辑与导出 | P0 | V0.1 | AT-02、AT-11、AT-12 | 通过 | [原片剪辑及干净环境导出](evidence/PublicFootage.md#发布前复验)，[错误回归](evidence/Workspace.md#路线图检查) |
| P2-R03 字幕与原声 | P0 | V0.1 | AT-03 | 通过 | [S1 字幕人工抽查](evidence/PublicFootage.md#发布前复验)，[无可用对白正常导出](evidence/V0.1.md#回归与验收状态) |
| P2-R04 配乐与转场 | P0 | V0.1 | AT-04 | 通过 | [S1 实际混音、淡黑和配乐不可用回退](evidence/PublicFootage.md#干净环境与配乐转场at-04at-12) |
| P2-R05 Scene Skill 与定制 | P0 | V0.2 | AT-05、AT-10 | 降级 | [校园配置复用已通过，扩展场景按演示交付](evidence/PublicFootage.md#场景复用与扩展at-05at-10) |
| P2-R06 Validator 与修复 | P0 | V0.2 | AT-06、AT-11 | 通过 | [有界修复、非法方案拦截和错误回归](evidence/Workspace.md#路线图检查) |
| P2-R07 工具调用和授权 | P0 | V0.3 | AT-07、AT-11 | 通过 | [三种确认模式、越权阻止和错误回归](evidence/Workspace.md#路线图检查) |
| P2-R08 评估、创作计划和补拍 | P0 | V0.4 | AT-08、AT-12 | 通过 | [S2 缺口与人工看片、S1 干净环境导出](evidence/PublicFootage.md#发布前复验) |
| P2-R09 对话和可视化工作区 | P0 | V0.4 | AT-09、AT-11、AT-12 | 通过 | [S1 对话改剪与干净环境导出](evidence/PublicFootage.md#发布前复验)，[错误回归](evidence/Workspace.md#路线图检查) |
| P2-R10 场景扩展验证 | P0 | V0.4 | AT-10 | 降级 | [口播和篮球均可导出；句尾及动作边界未通过正式核对](evidence/PublicFootage.md#场景复用与扩展at-05at-10) |

状态取值为「待验证」「通过」「失败」「降级」。开发负责人在版本检查点记录已完成的用例。需求的全部关联用例通过后，将状态改为「通过」。后续版本的回归用例按路线图执行。证据至少写提交或版本、样例和用例编号、实际结果，以及日志、截图或产物位置。多个用例共用同一次记录时，引用同一个证据位置。降级写清受影响的场景与发布日期，并按[发布条件](ACCEPTANCE.md#发布条件)判断。
