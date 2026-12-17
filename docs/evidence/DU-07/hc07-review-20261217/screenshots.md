# 截图索引（Reviewer 自己本次 E2E 生成）

四张图均为 360×640；尺寸与 SHA256 见 `raw/media-audit.json`。以下视觉描述是 Reviewer 工程审查，不是 HC07 人类签字。

## 1. 线性-only 失败状态

![失败状态](raw/e2e-hc07-media/du07-hc07-failed-narrow.png)

- 文件：`du07-hc07-failed-narrow.png`
- SHA256：`7ec8dd0626adef152a17ff7115b6d43055ef6a50c8d7e176225aa58e3009db13`
- 观察：渲染按钮、失败状态说明和“配置本次归一化许可”均横向排布并完整落在视口内，没有逐字竖排；失败说明可读。

## 2. 低清预览动态授权（正文顶部）

![预览授权](raw/e2e-hc07-media/du07-hc07-preview-consent-narrow.png)

- 文件：`du07-hc07-preview-consent-narrow.png`
- SHA256：`464c281a890f68aa324982475aea9750fc8d3d8bc543765b9278628693a6acfa`
- 观察：白色授权面板与深色正文对比清晰；动态风险说明换行；底部“重新读取/确认/取消”操作区保持在视口内。

## 3. 低清预览受保护范围（滚动后）

![保护范围](raw/e2e-hc07-media/du07-hc07-preview-protected-scope-narrow.png)

- 文件：`du07-hc07-preview-protected-scope-narrow.png`
- SHA256：`3c86810386d484e19b7949713ca03afae096241fa5af2f97b1457a5703711f19`
- 观察：长 Clip ID 与 `effects.ducking.*` 属性逐行换行，没有水平溢出白底；正文已滚动到保护列表，固定底部操作区仍完整可见。

## 4. 正式导出动态授权

![导出授权](raw/e2e-hc07-media/du07-hc07-export-consent-narrow.png)

- 文件：`du07-hc07-export-consent-narrow.png`
- SHA256：`610383ae4051ec4647b4f20cb4b532f572abca062e730fab2afda3a2bfa008a2`
- 观察：导出用途、长 scope digest 与 revision 可读并换行；主要操作按钮和取消均在视口内，导出没有复用预览授权。
