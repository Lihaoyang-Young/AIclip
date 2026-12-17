# DU-07 / HC-07 Low F01 修复后独立定点复查（R3）

状态：**固定增量 AI Review PASS；DU07-HC07-R2-F01 独立关闭；无新发现、无阻断。** 本结论不签 HC-07、Edge 人工、人耳创作质量、真实服务器、远端 CI、整个 DU-07 或第三阶段。

## 1. 固定对象与独立性

| 项目 | 固定值 |
| --- | --- |
| R2 原 Reviewer 提交 | `c2a931885302e35fd28aa725182a6ddf6b05502d` |
| R2 普通 cherry-pick 整合 | `e95776cf6b1c8b2bb4f7b636abfb193733f452d2` |
| Low 产品/正式测试修复 | `f288562b6a4cf47b75d168a8b193339cf5274a0b` |
| R3 审查目标 | `16e43ff5b176beac8d83290826d7e037d7ea3a03` |
| 新独立工作树 | `C:\Users\lpp\AppData\Local\Temp\opencode\AIclip-du07-hc07-r3review-20261217` |
| 新独立分支 | `review/phase3-du07-hc07-r3-20261217` |

R3 工作树从 `16e43ff` 新建。旧 R2 工作树和主工作树只读核对，未修改；R2 原提交未改写。未 push、merge、操作 main/PR27、部署、进入 DU08 或派生子智能体。

## 2. 实际阅读的原始材料

- R2 `report.md`、F01 原始 `no-helper-scroll.spec.ts`、`no-helper-scroll.json`、`no-helper-scroll-probe-01.log`：本人此前独立复现 1440×700 scope 展开后 `bottom=759 > 701`，正式 helper 代滚。
- `e95776c..f288562` 完整 diff：仅 2 个前端文件、7 additions / 4 deletions，保存在 `raw/f288562-full.diff`。
- Developer `raw/hc07-r3-no-helper-first-red-01.log`：在原产品上删除 helper 代滚后稳定复现 **Expected <=701 / Received 759**。
- Developer 修复日志 `hc07-r3-no-helper-fix-01.log`、完整 Web/组件/累计 E2E 日志、`r3-fix-media/` 三种视口尺寸 JSON、预览许可 JSON、媒体 metrics、旧成片 JSON。
- 当前 `NormalizationConsent.tsx` 与正式 `du07-hc07.spec.ts`，以及本 R3 独立生成的日志、尺寸 JSON、截图、MP4 与 ffprobe/loudnorm 输出。

Developer 首红作为原始证据读取；本轮没有为重复首红而回退产品。F01 的首红同时已有本人 R2 独立复现，修复后路径则由本人重新运行。

## 3. 增量与断言严格性

### 3.1 产品在异步 scope 后自行 reveal

`NormalizationConsent.tsx:25-30` 的 effect 保持同一个：

```ts
root.current?.scrollIntoView?.({ block: "nearest" });
```

依赖由 `[]` 改为 `[scope]`。因此初次挂载和异步 `previewNormalizationScope` 返回、scope 内容展开后都会执行产品自己的 reveal。没有修改 purpose、授权参数、scope digest、revision、allowDynamic 语义或确认逻辑。

### 3.2 正式测试不再代滚

正式 `expectConsentUsable` 删除了测量前：

```ts
dialog.scrollIntoView({ block: "start" })
```

替换为等待确认按钮 enabled，然后直接读取 dialog 矩形并执行原有边界断言。全文检索确认正式 HC07 spec 不存在 `{block:"start"}` 代滚。

原视口边界、正文最小高度、按钮最小宽度/最大高度、二维重叠、动态勾选、AAC packet、PCM、purpose 分离和旧 Artifact 断言均未删除或放宽。测试只新增等待 scope 可操作的同步条件；`dynamic.scrollIntoViewIfNeeded` 仍位于 dialog 外框测量之后，不是 F01 的预测量代滚。

### 3.3 固定范围

`e95776c..f288562` 仅：

- `web/src/components/NormalizationConsent.tsx`
- `web/e2e/du07-hc07.spec.ts`

`f288562..16e43ff` 对 `server/`、`tests/`、`contracts/`、`web/` 的 diff 为空；目标只是证据提交。全增量无后端、OpenAPI、DSP、AAC、响度或 CAS 变化。`git diff --check e95776c..16e43ff` 退出码 0。

## 4. 本人独立复测

环境：项目既有 Python venv / FastAPI 0.167.0、Windows FFmpeg/FFprobe 9.0.2、Chromium/Playwright、loopback Provider、合成媒体。端口 WEB=16220、API=18220、PROVIDER=19220。

| 检查 | 实际结果 | 退出状态 | 原始证据 |
| --- | --- | --- | --- |
| `npm ci` | added 134；audit 135；0 vulnerabilities | exit 0 | `raw/npm-ci-01.log` |
| `npm run check --prefix web` | typecheck 通过；**21 files / 125 tests passed**；production build 通过 | exit 0 | `raw/web-check-01.log` |
| 正式 `web/e2e/du07-hc07.spec.ts` | **1 passed / 47.3s**，场景 33.1s，0 skip；正式测试无辅助滚动 | exit 0 | `raw/du07-hc07-e2e-01.log` |
| 正式 `du07.spec.ts` + `du07-r031.spec.ts` | **2 passed / 33.9s**，0 skip | exit 0 | `raw/du07-cumulative-e2e-01.log` |
| HC07 动态 preview/final 完整解码 | 均无错误 | exit 0 | `commands.log` |
| ffprobe / loudnorm | 12 秒 720p30/H.264/yuv420p/AAC48k stereo；`-16.03 LUFS`、`-1.12 dBTP` | exit 0 | `raw/ffprobe-final.json`、`raw/loudnorm-final.log` |

完整 Web 已包含相关组件测试，未把同一批组件用例重复计数。

## 5. F01 三种视口与交互实测

这些数值来自本 R3 工作树、正式测试自身无辅助滚动的一次独立运行：

| 场景 / 视口 | dialog y / height / bottom | body height | actions height | 结果 |
| --- | --- | --- | --- | --- |
| export 1440×700 | 359 / 315 / **674px** | 240px | 41px | 全部在视口内 |
| export 1100×700 | 360 / 315 / **675px** | 240px | 41px | 全部在视口内 |
| export 360×640 | 151.28125 / 416 / **567.28125px** | 302px | 80px | 全部在视口内 |
| preview retry 360×640 | 256 / 384 / **640px** | 233px | 119px | 底边恰好到视口底，断言通过 |

实际打开对应 PNG：宽屏正文、动态勾选和底部操作区均可见；窄屏 export 与直接重试 preview 无首红时底部操作区被截到视口外的情况。失败区 1440/1100/360 截图也保持无竖排和重叠。

同一路径继续验证：

- 不刷新直接点击主 preview 按钮，重新读取 scope、动态单次授权并成功生成新 Job；
- 动态 preview/export 授权 ID 不同，各自成功；
- 两者均 564 AAC packet、576000 decoded/presented samples、末包/discard 512、PCM 最大差 0；
- 成功 export 后再次线性失败，`last_success_artifact_id` 不变；API/交付页下载均 HTTP 200，315439 字节逐字节一致。

原始数值与媒体：`media/du07-hc07-*.json`、`media/du07-hc07-*.png`、`media/du07-hc07-dynamic-*.mp4`。

## 6. 发现闭环

| 发现 ID | 原严重度 | R3 修复核对 | 独立结论 |
| --- | --- | --- | --- |
| DU07-HC07-R2-F01 | Low | 产品 reveal effect 增加 `scope` 依赖；正式 helper 删除预测量代滚；原 759>701 首红保留；本人 R3 在无代滚正式路径测得 1440/1100/360 底边 674/675/567.28125，直接重试、动态媒体和旧成片全通过。 | **独立关闭** |

**新发现：无。**

## 7. 未覆盖边界与结论

- 未运行完整 Python 全量、完整全量 Playwright 或远端 CI；本轮独立执行为完整 Web、3 条正式 DU07 E2E 和媒体检查。
- 未做 Edge 人工、人耳听感、真实校园创作质量、真实服务器、公网部署或付费 Provider 验收；未读取旧 Key、`.env` 或私有媒体。
- 不签 HC07，不进入 DU08。

**最终结论：固定 Low 修复增量 PASS，F01 独立关闭，无阻断、无新发现。** 后续仍需修复后远端 CI 和同一 HC07 人类复验。
