# DU07 HC07修复：AAC末包与窄窗口授权

状态：恢复提交`3aec742`与固定产品修复`8fa14533a84b219955e177c0389a3825df870d4b`已完成Developer本地验证；[独立Reviewer](review.md) `78d0454`已PASS且无阻断，新PR远端CI另行登记。**HC07首次人工验收不通过，复验尚未通过；不得合并。**

## 恢复链与范围

- PR26被误合并为`2494445d7cd4ea7ec72a9b74aa3b1c805a9b5b0e`，组员已从main以`ecdddc86408fbdbdbff81e2fa3ce07ce601b63be`回退，原分支`586cb04`保留。
- 按[组员恢复要求](https://github.com/Lihaoyang-Young/AIclip/pull/26#issuecomment-7793123418)，从该main新建`fix/phase3-du07-hc07-aac-consent-20261217`，执行`git revert ecdddc8`得到`3aec742`。`git diff --exit-code 586cb04 3aec742`为空，证明是完整DU07恢复而非仅增量补丁。
- 产品修复仅8个预期文件：`server/timeline_render.py`、两个后端测试文件、三个浏览器spec、`NormalizationConsent.tsx`和`styles.css`。`audio_dsp.py`/`audio_dsp_mux.py`未改，OpenAPI/Schema未改，DU08/09/10未触碰。

## 人类原始反馈

[HC07首次反馈](https://github.com/Lihaoyang-Young/AIclip/pull/26#issuecomment-7793024895)：版本`586cb04`，Windows，FFmpeg/FFprobe9.0.2。交叉淡化与音乐自动避让听感正常；动态限幅后低清预览因AAC包时长校验失败，窄窗口授权文字/列表/按钮不可用。详见[human.md](human.md)。

## 修复前真实复现

Windows 11，Python3.13.14，GyanD FFmpeg9.0.2 full build。官方发布`GyanD/codexffmpeg` tag `9.0.2`，ZIP SHA256 `759d0a9831c436a0eb331ad36f236c06cb04aaa0005da46571f0e9d3d9206f6b`，下载后实际校验一致。第一次curl因本机schannel吊销检查失败，改用`--ssl-no-revoke`下载后以官方SHA校验，失败命令保留在commands.log。

- 真实动态导出旧测试：**1 failed / 17.66s**，Job `error_code=invalid_artifact`，对应“AAC包时长/起始pts不符合要求”。旧成功Artifact未被替换由该测试继续断言。原始日志[dynamic-902-before.log](raw/dynamic-902-before.log)。
- 2秒真实探针：custom/native M4A均为首PTS -1024、skip1024、末PTS95232、末duration768、discard256、精确96000解码样本；当前另一Windows构建的native末包则为1024+discard256。原始包数据[aac-902-before-result.json](raw/aac-902-before-result.json)。

## 修复契约

没有删除精确校验或接受任意短包。非末包仍须1024，包数、PTS连续、首PTS/skip、末discard、中间裁剪、48k stereo、initial_padding、默认完整解码样本数以及最终MP4与DSP AAC的PCM SHA全部保留。

末包只允许两种精确表示：

1. `duration=1024`，呈现终点=`last_pts + 1024 - expected_discard`；
2. `duration=1024-expected_discard`，呈现终点=`last_pts + duration`。

两者都必须使`presented_end_samples == expected_samples`。结果新增`last_packet_duration`、`last_packet_duration_mode`、`presented_end_samples`；原`all_packets_duration_1024`改为真实计算而非硬编码。6个非法末包值和两种合法形式均有独立测试。

UI把许可正文与操作区分离：正文可纵向滚动且子项不压缩，长ID/摘要换行，操作区不随正文滚出；640px以下预览状态/按钮单列，避免狭窄竖排。无授权语义、purpose或单次token逻辑变化。

## Developer实测

| 检查 | 实际结果 | 原始证据 |
| --- | --- | --- |
| 9.0.2定向：合法/非法末包、原动态授权、新12秒preview/export | **10 passed / 52.53s** | [日志](raw/backend-902-fix-01.log) |
| 9.0.2受影响DU07后端三文件 | **42 passed / 313.71s / 0 skip**；1个既有Starlette弃用警告 | [日志](raw/affected-backend-902-01.log) |
| Web typecheck、21文件124单测、生产build | 全部通过 | [日志](raw/web-check-01.log) |
| 既有DU07＋R031官方E2E，9.0.2 | **2 passed / 47.1s** | [日志](raw/existing-du07-e2e-902-01.log) |
| 新HC07窄窗口＋12秒动态preview/export E2E，9.0.2 | **1 passed / 52.4s**（含启动1.3m） | [日志](raw/hc07-e2e-902-fix-05.log) |
| OpenAPI与文档/历史/链接检查 | 33 paths一致；62需求、14DU及链接检查通过 | [OpenAPI](raw/openapi-check-01.log) / [文档](raw/docs-check-01.log) |

最终浏览器样例：12秒、48k stereo，音乐音量2、默认ducking、开启动态归一化；先验证线性处理明确拒绝，再分别授权preview/export。两者均564包、首PTS-1024、末PTS575488、末duration512、discard512、decoded/presented576000，预览/导出PCM SHA相同且最大逐样本差0。详见[metrics](media/du07-hc07-metrics.json)。

## 保留的失败与排障

- `hc07-e2e-902-fix-02-ui-overflow-red.log`：加入真实保护列表后，首版CSS面板底950.97px>641px，按钮出视口；随后改为明确dvh上限。该轮自动截图被后续本地Playwright清理覆盖，数值失败日志保留，不伪称截图归档。
- `hc07-e2e-902-fix-03-dynamic-target-red.log`：音量2叠加原测试振幅触发真实`limiter_ceiling_floor_reached`，未放宽响度目标。最终把源振幅减半，使“源×音量2”与既有已审动态矢量等效。
- `hc07-e2e-902-fix-04-test-selector-red.log`：测试误选第一份线性拒绝Job；按 denied Job ID 排除后复跑。这是测试选择器错误，未记作产品结果。
- 新树首次typecheck因未安装node_modules失败；按锁`npm ci`后重跑，日志均保留。

## 环境与限制

真实Windows/FFmpeg9.0.2、本地SQLite、真实Worker/Chromium/FFmpeg；Provider仅为离线loopback，无付费Qwen/ASR、旧Key、`.env`或私有媒体。合成素材用于可重复技术回归，不代替真实对白听感。真实服务器、完整POSIX/UNC/跨账号、2小时/盘满、全播放器及人耳创作质量仍未验。独立Review、新PR完整CI和HC07复验不得由以上本地结果代签。
