# DU-04 恢复开发与验收证据

状态：固定候选ad24d2f独立R2技术通过，待唯一HC-04；人类UI/听音/创作质量未评价，DU-04未完成。

## 代码与范围

- 产品原始基线：`269241e45f9a72c0ae2b0efde15709988bc158b8`（HC-03已通过）。
- 文档同步：`main@1e1d601d34239d46c474841e0ca5d256bbdfec10`，不包含DU-09产品代码。
- 暂停现场WIP：`a5a110bb0de04c07b18f2d3fdd38448668eaa5b0`。
- 后端修复：`b7be9bd571f236d37f4913fbeda707fba42c5570`。
- R1目标：`4f767a3de8f16b2f1aa1a0495c24e94dfa1980ea`；导航初始化竞态修复为`5fd7fa664e3395e6b20f4957d8a1774cb9e6e818`。
- R2产品候选：`ad24d2f6a7229a8e7b8a13cf393015c8c3c65fa7`；包含R1六项修复与显式字幕恢复入口，交同一独立Reviewer复审。
- 当前仅本地`feat/phase3-du04`；没有push、产品PR、合并或公网部署。

实际范围：统一整数微秒/半开区间IR与源hash，视频/原声/音乐/字幕四轨，Clip添加/裁切/移动/排序/替换/删除，字幕文字和时间、原声音量与音乐位置/长度，CAS/批次原子写/幂等/用户隔离，原片或受控代理即时预览，从冻结IR经真实FFmpeg导出。旧EditPlan只作一次迁移输入；重试和新失败保留原片/上次成功成片。

## 需求到实际检查

| 需求/验收 | 代码与检查入口 | 已有实际结果及当前限制 |
| --- | --- | --- |
| R016/AT016 统一IR | `server/timeline_models.py`、`timeline.py`；`test_du04.py`、`test_du04_boundaries.py`、`test_du04_contract_fixes.py` | 往返等价、同Asset多实例隔离、严格时间/源hash、旧计划迁移、帧边界/15帧短段/30×1.01s无累计漂移、锁与CAS/幂等实际通过；[Schema样例结果](contract-schema-validation.json)。 |
| R017/AT017 基础多轨编辑 | `TimelineEditor.tsx`、`server/timeline.py`；上述后端文件及`web/e2e/du04.spec.ts` | GUI逐项编辑实际导出10次；每次完整解码、像素/黑场/时长检查，越界/重叠/批失败回滚、原片与历史保护、两用户拒绝均有回归。 |
| R018/AT018 字幕音频 | `timeline_subtitles.py`、`timeline_render.py`；`test_du04_selection.py`、`test_du04_legacy_subtitles.py`、`du04.spec.ts` | 纯改字联动/手改时解除、字幕源映射、无效ASR丢弃、旧字幕异步恢复及中断续作、重开、真实音乐时间/音量频谱通过。付费ASR未新调用，本地loopback计数只作工程边界证据。 |
| R019/AT019 基础即时预览 | `TimelinePreview.tsx`、`WorkspacePage.tsx`；组件/页面测试、`du04-playback.spec.ts` | 真实播放穿过裁切/下一段/空隙/循环尾部，WebAudio实际PCM增益、释放、无WebAudio明确近似、代理回退、409草稿与迟到响应已验证；导航初始化竞态另修中。 |

## 已执行累计结果

R1修复后固定候选`ad24d2f6a7229a8e7b8a13cf393015c8c3c65fa7`的最新Developer结果：

- [后端214 passed、9 subtests passed](review-fixes-full-backend.txt)，452.70秒，无skip；只有既有Starlette/httpx依赖弃用警告。
- [前端65项、typecheck/build通过](review-fixes-web-check.txt)。
- [官方完整E2E 18 passed](review-fixes-e2e.txt)，2.6分钟；包含原失败的导航切换及全部DU-01～04累计交互。
- 上述是Developer运行；独立R2仍在进行，HC-04尚未执行。下列旧运行保留失败/修复链含义，不是当前最终结果。

- [后端199 passed、9 subtests passed](integrated-full-backend-1.txt)，409.33秒；只有既有依赖弃用警告。
- [前端53项、typecheck/build通过](integrated-web-check-final.txt)。
- [官方E2E第一次](integrated-e2e-1.txt)：15通过/3旧版本断言失败，断言已同步为完整DU-04版本。
- [官方E2E第二次](integrated-e2e-final.txt)：17通过/1导航初始化CAS竞态失败，原始错误与截图在`regression-failures/`；尚不能进入HC。
- [OpenAPI](integrated-openapi-check.txt)与[文档/历史保护](integrated-document-check.txt)通过。
- [浏览器/媒体清单](browser.md)、[Flash分工与耗时](experiment.md)。

## 失败与修复索引

- 限额前第一次失败链仍保留在`../269241e/raw/`与[暂停入口](../269241e/resume.md)。
- [契约原始审计9项](contract-audit.md)：[F01～03修复/计数/旧Job恢复](selection-fixes.md)、[F05～09修复与真实帧/源检查](contract-fixes.md)。
- F04旧字幕恢复：[首次失败](legacy-subtitles-before.txt)、[接线后4项通过](legacy-subtitles-after-wiring.log)；正式状态先提交字幕IR，再渲染，不在渲染期间偷偷改字。
- 循环配乐源范围泄漏：[首次失败](selected-loop-before.txt)、[修复后真实频谱与累计回归](selected-loop-after.txt)。
- [前端第一轮](frontend.md)、[真实播放/资源释放](frontend-playback.md)、[迟到工作区响应](frontend-stale-response.md)；测试自身/脚手架错误与产品缺陷分别记录。

## 独立结论与未完成边界

[独立R2](review-r2.md)在2026-12-15 22:44 +08:00明确技术通过，R1 F01～F06全部关闭。Reviewer亲自运行214项+9子测试（431.07秒）、前端65/typecheck/build、官方E2E18（2.4分钟）、导航repeat5和真实字幕恢复Chromium探针，并检查真实媒体抽帧/PCM/完整解码。准确产品SHA为ad24d2f，之后仅文档/证据收口。

保留R04-R2-F01 Low：项目删除恰逢代理发布的窄窗口中派生缓存/空目录可能延迟回收，当前API仍被项目删除标记隔离，下一次recover清理；没有跨用户暴露或破坏原片/成片的复现。此项登记但不冒称已修复。Agent直接编辑/undo属于DU-05，AT016涉及Agent同revision的实际调用仍需在那里累计验证，本DU仅确认统一命令/预览/渲染IR。

独立R1[后端/媒体报告](review-r1-backend.md)明确不通过，不能用其199项pytest/真实媒体通过掩盖发现：F01旧字幕冲突或取消后恢复被锁死（High）、F02旧raw字幕校验/开关（Medium）、F03循环音乐裁源丢输出长（Medium），以及代理缓存损坏/残留回收/错误契约三项Low。Developer分别记录[恢复入口/错误契约修复](review-fix-recovery.md)、[字幕与循环修复](review-fix-timeline.md)、[代理修复](review-fix-proxy.md)，首轮失败均保留。前端新增[显式字幕恢复](frontend-subtitle-recovery.md)；[导航初始化修复](frontend-navigation-race.md)保留原E2E失败与连续复测。是否关闭由R2决定。

人类没有评价本轮UI、真实听音或创作质量。Firefox/WebKit、正式服务器部署、真实付费Provider/ASR、真实旧生产SQLite备份升级未在本轮验证。DU-03历史真实模型与人类结果仍属于原提交来源，不能把它们改写为本轮调用；当前loopback模型计数不是付费模型验收。

完成Developer与独立Review后，使用[唯一HC-04体验记录](human.md)；人类结论未填写前保持“待Human”，不宣布DU-04或第三阶段完成。
