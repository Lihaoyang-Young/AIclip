# 固定main源码、测试与文档审查

审查日：2026-12-11（Asia/Shanghai）。来源为已授权的私有GitHub连接器；本地旧检出不是本次代码依据。本次仅编制文档，未修改/提交/推送源仓库，未创建远端或本地基线Tag。快照目录history/phase2是下载时的字节级文本副本，不是新开发检出。

## 固定基线

| 项目 | 实际值 |
| --- | --- |
| 仓库 | Lihaoyang-Young/AIclip（私有） |
| 分支与固定SHA | main · 7bdbd350568eac7f90bbe74253e5bc8818bc9aea |
| 提交时间 | 2026-12-08 17:45:49 +08:00 |
| 提交 | Merge PR #13，第二阶段交付记录与合并后复验 |
| 根树SHA | 81e08e52cb700eec4460ee7f84d6d3108e71d0f0 |
| 代码交付历史基线 | 4fba41f377b48928738f826f1296a31e05ead352（PR #12），不是本次最新main的替代 |
| 本次merge变更 | docs/PROJECT_PLAN.md、docs/RTM.md、docs/evidence/Phase2Handoff.md；从提交diff核对 |
| 分支保护观察 | branch API返回protected=false；本次未修改保护规则，不将Git基线Tag称为远端保护已建立 |
| 获取范围 | recursive tree未截断，54个blob全部成功读取，均为UTF-8文本 |
| 完整性 | 全部54文件按Git blob SHA-1重算，与远端一致；清单见[SOURCE_MANIFEST](SOURCE_MANIFEST.md) |

旧本地D:/AIclip/repo HEAD为bc85863549e63c61ba9a139c3656dd91067989c8，git fetch因本地代理127.0.0.1连接失败未成功。本次使用GitHub连接器逐文件按固定SHA获取，不以fetch失败宣称远端不可访问，也未覆盖旧检出。

## 已读的真实调用链与复用决策

| 模块/源码定位 | 观察 | 第三阶段处理与DU |
| --- | --- | --- |
| [app.py:221/236](./../history/phase2/app.py)；[固定源码]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/app.py#L221 ) | workspace_uploads对file_id登记稳定video编号；workspace_page依赖st.session_state，非项目级持久恢复 | 复用编号与原文件保护行为；DU-02仓储、DU-03新API/页面 |
| [workspace.py:39]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/workspace.py#L39 ) | sources、creation、validation、last_success、messages是内存对象，RLock只保同进程线程 | 复用工作流语义与授权，不把线程锁当跨进程事务；DU-03/05 |
| [workspace.py:147/226/268]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/workspace.py#L147 ) | approve绑定revision/授权；prepare_edit最多两次提案，每提案最多一次inspect；render重新校验批准与素材 | 保留Must与有界重提，迁到服务端命令/Job；生成授权另建独立一次性机制 |
| [schemas.py:17]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/schemas.py#L17 ) | duration_s是可剪终点，video_duration_s才是终点减起点；Clip只有source_id/start/end/reason | 转换时不可混淆时长；DU-04新IR必须区分源与成片时间 |
| [schemas.py:124]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/schemas.py#L124 )与[validator.py:61]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/validator.py#L61 ) | 确定性范围/类型/来源检查；Validator一次代码块或≤0.05s边界修复，偏好另列 | 复用检查思想，增加多轨/效果/关键帧/归属校验；不把现有validate_plan直接视为Timeline可用 |
| [creation.py:37]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/creation.py#L37 ) | 每叙事节点恰好一次；素材证据或补拍动作/用途/fallback必填 | DU-09/10扩充Shot匹配、手改保护与局部更新，不重写全部规划逻辑 |
| [scene.py:12/39]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/scene.py#L12 )、scene_skills.json | 三场景1.0集中JSON，允许覆盖target_s/pace/subtitles | 增量附加Markdown拍摄和编辑知识，保持ID/硬约束；DU-10 |
| [analyzer.py:92/146/320]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/analyzer.py#L92 ) | 480盒/12fps/CRF30同起点代理、嵌入Base64、有大小限制、SSE解析和调用用量元信息；模型ID见源码 | 复用媒体理解；DU-02/03增加分析结果索引缓存；模型当前可用性本次未实调 |
| [analyzer.py:260]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/analyzer.py#L260 ) | 阻止重定向以防带密钥跳转；HTTP限制回环，HTTPS配置来自环境 | 保留保护；服务器外部下载/生成Provider另外做可信域名和资源限制，不把HTTPS视为完整SSRF策略 |
| [transcription.py:20/68]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/transcription.py#L20 ) | 合并入选区间，分块ASR，源时间换算，失败按素材提示继续 | 复用ASR适配与容错；DU-04/08处理Timeline裁切、重排、变速后的字幕映射 |
| [editor.py:60/115/134]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/editor.py#L60 ) | 逐片段原片裁切、720p30归一化、累计帧取整、PCM中间音频、字幕映射 | 这些媒体边界处理保留；顺序拼接不等于已支持多轨，DU-04/06/07/08分开升级 |
| [editor.py:204/221]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/editor.py#L204 ) | fade是bool，各相邻片内最多6帧淡出/入，短片回退，保持总时长；不是交叉溶解 | R1“最少渐暗渐明”建立在已有淡黑上增强；DU-06增加显式Transition及重叠语义 |
| [editor.py:171/275]( https://github.com/Lihaoyang-Young/AIclip/blob/7bdbd350568eac7f90bbe74253e5bc8818bc9aea/core/editor.py#L171 ) | 配乐固定0.2混入并限峰；临时文件探测后pending.replace发布 | 复用原片保护/发布方式；DU-07加入独立混音与关键帧，DU-03持久Artifact对账 |
| tree、requirements和CI | 当前无React/FastAPI/SQLite账号项目/生成Provider实现；requirements仅Streamlit，开发依赖pytest/新版Streamlit | 这是P3设计缺口，不是声称当前代码已具备这些能力；DU-01至03先建立基础 |

以上是规划层源码审查，不是独立安全渗透或完整生产认证。路径和能力已核对，未运行项见后文，不把潜在风险当成已经利用的漏洞。

## 测试阅读与执行分层

已读取8个test_*.py和2个JSON fixture，重点核对真实媒体测试与替身边界。test_contract测类型/边界，test_analyzer测代理/请求/配置/SSE/错误与重定向，test_pipeline测探测/非法方案不渲染，test_editor/test_e2e真实FFmpeg，test_transcription真实提音但ASR替身，test_workspace测三模式/查询/越权/修复/旧产物，test_app既有AppTest又有真FFmpeg。**仓库所谓Offline tests不等于完全不运行FFmpeg，也不代表调用了真实云模型。**

| 验证层 | 本次实际结果 | 能证明与不能证明 |
| --- | --- | --- |
| 固定SHA GitHub CI | [run 48032734327](https://github.com/Lihaoyang-Young/AIclip/actions/runs/48032734327)，job 147361621992；72 passed in 28.99s，日志无skip | Linux/Python3.13.18上的既有离线/真实FFmpeg回归；非真实模型与P3新功能验收 |
| 本地核心测试 | Python3.11.9、pytest9.2.0：46 passed、6 subtests；含两个真实代理测试，0.74s | 固定源码现有Core契约与部分真代理；非P3或完整页面验收 |
| 本地媒体默认临时路径 | 4 failed、2 passed；FFmpeg concat将带#!临时路径解析到错误片段位置 | 环境路径导致拼接失败，保留[原始XML](evidence/raw/media-tests.xml)，未据此修改业务源码 |
| 本地媒体普通临时路径复验 | TEMP/TMP指向工作区普通目录，FFmpeg8.1.2；6 passed、3 subtests，3.06s | 同一源码在清晰临时目录下媒体/提音链路通过，证据[XML](evidence/raw/media-tests-clean-temp.xml) |
| 本地全量AppTest尝试 | 多次运行停留28个进度点后长时间没有完成输出，主动中断；普通临时目录下全量也未完成 | 未定位AppTest等待根因；不能写本地72通过。以分组52项通过与独立CI72项通过分别登记 |
| 本次真实模型/ASR/视频生成/服务器/新手 | 未运行 | 不冒充第三阶段真实验收或历史视频复核 |

本地已完成的52项是46+6个互不重叠测试，不是把多次复跑累计。完整命令、环境与原始报告见[本地测试记录](evidence/LOCAL_TESTS.md)，CI日志见[evidence/raw/ci-tests.log](evidence/raw/ci-tests.log)。本地全量中断没有完整JUnit报告，不能伪造结果。

## 既有文档与历史限制

已读取根AGENTS/README/REPORT、7份docs主文档、5份evidence、4份tasks以及CI/依赖/配置/脚本。REPORT是2026-11-21中期报告，其57项等数字属于历史，不拿来代替最新72项。
P2 RTM的P2-R05、R10为降级；校园配置复用通过，口播句尾和篮球动作边界未正式核对。Phase2Handoff指出复跑ASR开场失败，尾句文本漂移；演示使用先前人工抽查成片。本次保留全部原文和私有证据固定链接，未逐一重新下载/观看证据分支视频。P3需要在DU-10/14用新记录解决，不改写P2结论。

## 规划影响

优先利用已验证Core，不从零重写；先建立账号/项目/持久Job，再分拆Timeline、编辑事务、画面预览与音频效果。P1/P2均有DU映射，外部生成能力和服务器条件未验证如实登记。最终14DU拆分依据见ROADMAP，62条需求都能在RTM找到任务与用例。所有P3状态仍是未实现/未执行。
