# DU10 独立 Review（2026-12-16，Asia/Shanghai）

审查者：独立 Reviewer 子会话 du10_review。基线 `750b491`；最终业务目标为 `c3551d6176f7ffb650727ac59db13c73c8974fdd`（`c3551d6`）。本报告不代表正式DU10验收通过。

已读取 AGENTS、tasks/DU-10、PRD/ACCEPTANCE 039–042、基线差异、新增matching契约/服务/UI、Skill加载器、发布与任务链、测试及原始日志。没有修改业务代码。

## 发现与复查

| ID | 严重度 | 位置与复现 | 影响 | 修复/验证 |
| --- | --- | --- | --- | --- |
| RV10-01 | P1 | MatchingService.execute：原版本只按单一幂等键占用；不同键同时提交同一revision | 同一素材重复付费分析后才CAS拒绝 | 已加入项目级持久running排他和claim token。独立并发复测：3个唯一shot恰好3次provider；另一请求matching_busy，见 reviewer-recheck.log |
| RV10-02 | P1 | render_matches二次get后、ArtifactService.publish前修改分镜 | 陈旧匹配成片可能成为当前成功输出 | 已在最终发布事务内复核匹配input_hash与version。独立在publish入口注入分镜修改：任务failed、无可下载Artifact、last_success为空，见 reviewer-recheck.log |
| RV10-03 | P1 | 人工匹配后改分镜语义/Skill再refresh | 老区间被默认为新语义已支持 | 已加入semantic_hash/needs_review，保留区间而阻止导出，已独立运行最终DU10语义变更回归通过 |
| RV10-04 | P1 | 原匹配快照只含Skill ID/version | 无法还原可变Markdown的实际历史内容 | 已加入skill_snapshot/model_snapshot；已独立复核持久化实际内容及重启；JSON形态已统一 |
| RV10-05 | P2 | 进程崩溃遗留running记录 | 整项目持续busy且无恢复方法 | 已新增du10_recover_matching.py：要求停止API并提供精确hash后标interrupted；不会发模型请求，独立验证缺少api-stopped被拒、精确hash确认后interrupted且新请求3项缓存命中/0次Provider |
| RV10-06 | P2 | MatchingPanel.isMatches原来只检查rows为数组；rows:[null]可通过 | 渲染时崩溃，未呈现可理解错误 | 已提取api/matching.ts严格guard，独立单测和前端check通过；轮询Skill及reload旧错误亦修复 |

## 独立执行结果

- `.venv/Scripts/python.exe -m pytest tests/p3/test_du10.py tests/p3/test_du09.py -q --tb=short`：41 passed，1条既有Starlette弃用警告。语义匹配使用明确fixture；其中真实FFmpeg上传、剪辑、下载路径通过。原始输出 `reviewer-tests.log`。
- Reviewer自建独立竞态复测（临时脚本位于outputs/du10-review-temp/test_review.py）：2 passed。原始输出 `reviewer-recheck.log`。首版脚本用“旧缺陷应存在”的断言运行时Developer已同步修复，因此2项断言失败；该原始记录保留 `reviewer-first-probe.log`，不能误读为最终产品回归失败。
- `npm --prefix web run check`：50 tests passed、类型检查、生产构建通过；原始输出 `reviewer-frontend.log`。

## 未执行与限制

未执行真实Provider匹配；未观看校园S1/S2、口播和篮球原片/成片，也没有独立人工语义/动作区间标注可对照。用户已确认正式素材尚未准备，因此P3-AT039/041及三场景内容质量不能签通过。未验证远端main变化或当前远端CI。新DU10浏览器E2E尚待独立执行。

R1已执行；R2待最终目标与剩余发现复查。不得进入HC-10或将DU10登记为通过。

## R2 补充（同一工作区修复后）

RV10-01～06已复查。新增快照JSON形态差异已修复，没有通过修改原测试断言规避；最终独立定向测试12 passed（7 DU10、2正式工具单测、3 Reviewer竞态/恢复测试），日志 `reviewer-final-tests.log`。真实验收脚本已限制正式HTTPS DashScope地址、禁用loopback；标注Manifest DFS拒绝循环依赖，依赖不得与当前单元处于相同播放位置。没有调用真实Provider。

独立执行 `npm --prefix web run test:e2e -- du10.spec.ts`：实际Chromium用例显示 `ok 1`（4.3秒），验证空缺口→上传真实MP4→模型fixture匹配→人工区间→刷新持久化→独立Worker真实导出。原始输出 `reviewer-e2e.log`。测试用例完成后命令停在Windows全局清理，未得到正常退出码；Reviewer通过自有工具session Ctrl+C停止，不能把这一命令登记为退出0的全套E2E成功。CIM进程检查在本环境被拒，没有以其他进程操作绕过。

新增 RV10-07（P2）：`web/e2e/global-setup.ts` Windows全局清理挂起，可按上述命令复现；可能和虚拟环境Python重定向进程及继承的管道有关。Developer已收到定位，当前自动化清理项待修。

当前结论：匹配、缓存、人工保护、CAS、权限和FFmpeg核心路径的可执行范围复核通过；R2完整结论仍受RV10-07及正式三场景实片/人工标注缺失限制。不签P3-AT041、不进入HC-10、不宣称DU10通过。已查看Developer累计原始报告，早期OpenAPI精确路径断言缺少新增3路由的失败保留，后续目标已补精确预期；Reviewer未独立重跑全库，因此不冒称独立全量回归。

## 最后增量复查

- 匹配快照新增 `analysis_traces`，真实分析保留工作目录名、analysis_meta.json和analysis_response.txt引用；已逐一核对core/analyzer.py的实际写入文件名。schema2缓存保留trace，人工修改沿用已有trace。注入列表fixture被标为injected-test；回环Provider被标loopback-fixture，不再冒充real。
- 最终再次独立运行DU10后端、真实验收工具单测和Reviewer定向复测：13 passed，见 `reviewer-final-trace-tests.log`。包含真实_analyze_pair入口的回环分类断言（分析函数明确替身，无真实Provider调用）、并发去重、发布竞态、快照/中断恢复。
- 最终独立 `npm --prefix web run check`：51 tests passed，类型检查及生产构建通过，见 `reviewer-final-trace-frontend.log`。这次检查包含严格matching成功响应guard。
- RV10-07修复尝试已复查：E2E专用worker_runner通过唯一临时目录中的停止文件调用真实Worker.stop，生产Worker不添加测试开关；global teardown等待退出并销毁管道。Developer累计报告 `e2e-cumulative-fixed.log` 中19个用例均ok，停止文件已写，3端口均无监听，但整体工具session依旧不退出。Reviewer没有声称独立重跑这一最终19项；此前已独立复现DU10单用例完成而命令清理挂起。当前将RV10-07保留为环境/自动化清理限制，不能登记该命令exit 0。

最终R2范围结论：已实现核心业务与上述局部回归未发现未修复阻断；RV10-01～06已关闭，RV10-07保留。三场景正式素材/人工标注、真实Provider匹配及原片对照仍未执行，因此完整DU10验收继续阻塞，不进入HC-10。未来提供正式素材后必须按本DU用例补跑并由Reviewer实际观看原片与成片，不能拿这些fixture与纯色FFmpeg产物替代。

## 固定提交确认

Developer固定业务提交后，Reviewer读取 `git rev-parse HEAD`、`git show --stat HEAD`、`git status --short`，并检查 `git diff --name-only HEAD -- server core web scripts tests workflows` 为空，确认当前业务代码即最终提交 `c3551d6176f7ffb650727ac59db13c73c8974fdd`，与上述最后复核范围一致。本次仅补记固定SHA，没有重跑相同测试。证据文件可在后续独立提交，不能把证据提交误作另一份未经复核的业务修改。

固定SHA不改变结论：RV10-07未关闭；真实素材/人工标注、真实Provider与三场景成片内容仍未正式验收，DU10不通过，不进入HC-10。


后续修复更新：2026-12-16用户素材轮次中，测试专用生命周期再次修复，Reviewer独立DU10 E2E自然exit0且3端口关闭，RV10-07已关闭。详见`../materials-20261216/review.md`。上文RV10-07保留描述是当时历史，不是当前仍有挂起。真实Provider/内容验收限制没有因此消失。
