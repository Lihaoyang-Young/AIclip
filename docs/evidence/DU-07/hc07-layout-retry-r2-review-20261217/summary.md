# DU07 / HC07 第二轮退修：独立 Review R2 摘要

状态：**固定退修工程范围 PASS，无阻断；1 项 Low 留存。** 不签 HC07、Edge 人工、人耳创作质量、真实服务器或远端 CI，不进入 DU08。

## 固定对象

- 基线：`0d6dfab4969c780134db35ac4fe61c71678f2261`
- 产品/正式测试：`0bb829965762f821917a2e696f8d33636e708191`
- 审查目标：`1fdbbf6a3a267cef54908054541db6da80b0fa04`
- 独立工作树：`AIclip-du07-hc07-r2review-20261217`
- 完整报告：[report.md](report.md)
- 实际命令/退出状态：[commands.log](commands.log)

## 独立实测

| 项目 | 结果 |
| --- | --- |
| 相关组件 | 2 files / 7 tests passed，exit 0 |
| 完整 Web check | typecheck/build 通过；21 files / 125 tests passed，exit 0 |
| 正式 HC07 综合 E2E | 1 passed / 50.1s，exit 0 |
| 正式 DU07 + R031 E2E | 2 passed / 32.0s，exit 0 |
| 后端授权/旧成片定向 | 2 passed / 54.57s，0 skip，1 个既有弃用警告，exit 0 |
| Reviewer 自动 reveal 包装探针 | 正式场景 1 passed；4 组挂载、8 条 StrictMode 记录均满足矩形断言，exit 0 |

组件 7 测试是 Web 125 的子集；包装探针复用 HC07 场景，不虚增正式覆盖。两次审查工具自身失败和一次严格负向探针失败均原样保留，详见命令日志。

## 三项退修与旧成片

1. **失败布局：通过。** 实际打开首红和独立最终截图；1440×700、1100×700、360×640 的状态、详情和配置按钮均可见，无二维重叠、竖排或 108px 高按钮。
2. **无需刷新直接重试：通过。** 从主按钮重开 preview 许可、重新读取 scope、单次动态授权并成功创建新 Job；额外屏蔽测试辅助滚动后仍能走到后续导出步骤。
3. **宽屏导出正文 0：通过，保留 Low。** 正式路径中 1440/1100 正文均 240px、操作区 41px，勾选和按钮可滚动到达并操作，动态正式导出成功。严格探针显示 1440 首次打开且 scope 展开后底边 759px，需手动向下滚约 59px；原 24px/正文 0 未复发。
4. **旧成片：通过。** 成功导出后再次真实线性失败，`last_success_artifact_id` 不变；API 和交付页均 HTTP 200，315439 字节逐字节一致。

## 权限与媒体

- `0bb8299..1fdbbf6` 产品/测试 diff 为空；全范围未改 `server/`、`tests/`、`contracts/`。
- 未改 purpose、单次 token、revision/CAS、DSP/AAC 或响度目标；后端实测错误 purpose、token 重放及通用 retry 均被拒。
- Windows FFmpeg 9.0.2：HC07 preview/final 均 564 AAC packet、576000 decoded/presented samples、末包/discard 512、PCM 最大差 0；final 为 12 秒 720p30/H.264/yuv420p/AAC48k 双声道。
- 独立 loudnorm 复测 final：`-16.03 LUFS`、`-1.12 dBTP`；相关 MP4 完整解码无错误。

## Low 发现

`DU07-HC07-R2-F01`：`NormalizationConsent` 只在挂载时 reveal，异步 scope 展开后 1440×700 导出操作区初始仍需手动页面滚动；正式 E2E helper 的 `scrollIntoView({block:"start"})` 会代为滚动，未证明“展开后打开即完整在视口”。按原始“正文可读、勾选和按钮可滚动到达并操作”的要求不阻断本固定工程范围；建议后续在 scope 更新后 reveal，并增加辅助滚动前断言。原始复现见 `raw/no-helper-scroll.json`、`raw/no-helper-scroll-probe-01.log` 和 `probe/test-results/` 对应截图。

## 边界

未运行全量 Python、全量 Playwright 或修复后远端 CI；未做 Edge、人耳、真实服务器、公网部署或付费 Provider 验收。当前只能请求后续 CI 和同一 HC07 人类复验，不能合并或宣布 DU07/第三阶段完成。
