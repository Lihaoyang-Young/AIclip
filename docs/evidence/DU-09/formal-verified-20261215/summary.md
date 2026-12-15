# DU09 正式验证完成

日期：2026-12-15（Asia/Shanghai）。验证产品实现 `3913fd1b52dc918fde618128ea0f9b8eb7bdde4d`，用户运行时HEAD `3128be68fe55f5f52f2d3588465ffaf3f33acd7d`（后续提交仅文档证据，产品代码一致）。

**先前阻塞的三项验证均已通过。DU09范围技术复核通过，等待唯一人类验收HC-09；尚不标DU09通过，不启动DU10。**

| 验证项 | 原始来源与实测结果 |
| --- | --- |
| 正式前端检查/构建 | 用户在普通PowerShell安装锁依赖后，Developer和独立Reviewer分别实际重跑标准 `npm --prefix web run check`。TypeScript通过；5个文件、37项Vitest测试通过；Vite8.4.2生产构建成功。 |
| 浏览器E2E | 用户普通PowerShell生成原生Playwright1.66.0 HTML报告，21:12完成。Developer与Reviewer分别直接解包内嵌ZIP及详情，核对du09.spec.ts的2个实际用例均passed/expected，0失败、0跳过、0flaky、无全局错误。包含生成、手改、局部AI修改、清单/进度同步、刷新恢复、进入素材阶段，以及失败后的草稿恢复。 |
| 真实模型闭环 | 用户普通PowerShell执行未改动的真实脚本，21:15完成。2次qwen3.8-omni-flash调用成功，生成8分镜、4脚本、8清单；计划v1→手改v2→局部修改v3，已拍摄1/8。原始模型响应与最终状态相符；模型调用没有用本地fixture替代。 |

## 独立检查和环境

- 通过importlib.metadata逐项核对requirements-lock.txt的56个锁定Python包，0不匹配；pip check通过。实际解释器Python3.12.14，区别于原CI使用的3.13，未虚报解释器版本一致。
- Node v24.21.0、npm11.19.0。前端17个直接依赖版本逐项匹配package.json；TypeScript5.9.3、React19.3.1、Vitest5.1.2、Vite8.4.2、Playwright1.66.0，已不再仅依赖此前兼容环境。
- 实际app OpenAPI --check通过，21条路径。产品代码和依赖锁未改动。
- 真实模型两次耗时约123.562秒、8.203秒，按流式返回间隔计时的超时设置不等于总耗时上限；计费金额未核对，未再付费重跑。
- 独立Reviewer读取原始文件并重跑正式前端检查；未以Developer摘要替代验证。原始复核见[review.md](review.md)。

## 模型与局部编辑证据

真实生成包含可操作的手机拍摄动作、景别、机位、运镜、必拍/选拍、现场原声与备选指导。自动核对：

1. 手改开场脚本成功持久化；第二镜手改景别为近景，并标记filmed。
2. 第二次真实模型只返回目标镜头action修改，原始patch和最终action逐字一致。
3. 未选分镜、脚本、清单内容完全相同；所有ID及引用保持稳定。
4. 近景及filmed保护保留，最终进度1/8、计划version=3。

原始provider响应、三版计划及独立/Developer检查报告归档于raw/。不复制.env、会话凭据、测试数据库或Authorization。制品大小与SHA-256见artifacts.json。

## 范围和仍需人类判断的事项

- 原先沙箱EACCES失败证据保留为历史；用户在普通PowerShell完成联网安装、浏览器和模型调用，当前已安装锁版本允许前端构建在工具环境中复测通过。不能据此声称执行工具的全部网络限制被解除。
- 这次浏览器执行仅du09.spec.ts的两个用例，未声称重跑所有旧DU03浏览器E2E、远端CI或部署。之前累计后端/真实FFmpeg证据继续按其来源引用。
- 生成内容能否直接指导用户拍摄、界面是否好用，须由HC-09作最终判断。没有人类签署，不标DU09通过或第三阶段完成。
- 完整Tag/历史校验仍需完整Git检出；当前浅稀疏检出的历史限制不被这次前端/模型成功自动消除。

HC入口与体验步骤见[human.md](human.md)。未推送远端或创建PR。
