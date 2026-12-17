# DU05 与 main 本地整合：审核机实值

2026-12-16；独立克隆 `_scratch/hc05-integration`。父提交为PR #24 `4cde044194b9c0fa49b7f973c6111d8cd126f211`及main `2d9464107a7665b74891ed7f887747f521022a47`。此目录不是旧Developer证据，不继承旧通过。产品固定SHA由外部审核记录与后续独立复测注明，避免提交自引用。

## 整合范围

人工处理6文件冲突：cache保留Windows io_path与延迟jsonschema加载；E2E Provider保留DU05 Agent及DU09规划场景；OpenAPI/TS由实际合并app重新生成；DECISIONS/ROADMAP保留两线历史并更正HC04/09已通过事实。自动合并的app、workspace页面、API client、WorkflowPanel及样式由独立Reviewer另行审查。没有重写业务事务/渲染算法，没有合入DU06～08产品，没有修改历史原始证据。

## 实测结果

| 项目 | 本轮结果 | 原始产物 |
| --- | --- | --- |
| 后端完整默认集合 | 375 passed、3 skipped、9 subtests passed、1 warning，357.19秒 | `raw/backend.log`、`raw/backend.xml` |
| 前端 | 16文件103项通过，typecheck/build成功 | `raw/frontend.log` |
| Chromium完整集合 | 26项通过，约2分钟，无retry/skip | `raw/browser.log` |
| OpenAPI及TS | 28路径，33公开operations；实际app快照一致 | 生成文件与检查输出 |
| 历史/需求/链接 | 54历史blob、62映射、14 DU及活动链接通过 | 后续固定提交复查另存结果 |
| 独立静态Review | 未发现确认的新增合并阻断；未运行复测，不签全面通过 | 外部审核记录保留完整结论 |
| 固定提交独立复测 | 待执行 | 不计作已通过 |
| 正式模型/ASR/HC05 | 未执行、未通过 | 新Provider/费用授权待明确 |

三个skip：`test_symlink_container_boundary[True/False]`当前Windows返回WinError1314，不能创建目录符号链接；`test_posix_io_path_unchanged`要求POSIX。不修改断言或绕过权限，不把skip写成通过。唯一warning为既有Starlette TestClient/httpx弃用提示。

## 环境、命令及媒体

Python 3.13.9复用审核机既有venv，逐包核对锁文件无差异，pip check通过。Node24.16.0/npm11.13.0；当前目录重新npm ci，审计0漏洞；FFmpeg9.0.2。浏览器API/Worker/Provider使用独立临时数据根及15173/18002/19091端口，正常退出后不能作为人审入口。Provider显式loopback替身，没有读取旧.env或调用付费模型；媒体处理是真实FFmpeg。

从当前仓库根运行（日志路径指向外部 `_scratch/`）：

```powershell
$py = '../pr22-review-6560e43/.venv/Scripts/python.exe'
& $py -m pip check
npm.cmd ci --prefix web
& $py scripts/export_openapi.py
npm.cmd run generate:api --prefix web
npm.cmd run check --prefix web
& $py -m pytest -q --junitxml=../hc05-pytest.xml
& $py scripts/export_openapi.py --check
& $py scripts/check_phase3.py
$env:Path = (Resolve-Path '../pr22-review-6560e43/.venv/Scripts').Path + ';' + $env:Path
npm.cmd run test:e2e --prefix web
```

DU05浏览器用例实际验证手动音量保护、逐字段授权、一次撤销/重做、上下文移除、迟到Agent冲突及FFmpeg导出。r11产物1.5秒，H264/yuv420p/1280×720/45帧，AAC48kHz双声道；下载hash、全解码、红色像素和1000Hz音频断言通过。探针保存在`raw/media-probe.json`，SHA256 `d6844d0e8aa4a352fe5074683ec1c107823e5601d9288c9abb9c34e53d7794dc`。合成红色视频/正弦音只作工程验证，不冒充创作质量的人类看片听音。

浏览器日志中的PowerShell `NativeCommandError`为正常Uvicorn INFO被捕获到stderr，Playwright实际退出成功，26 passed。原始日志可能有控制台编码替换，不据此改写原始产物。

## 完成边界

未push、未远端合并、未发消息；原主工作区和既有人审数据保留。没有当前集成候选GitHub CI。HC04/HC09通过事实来自对应已发布回执，不代表本次变更自动获人审。技术复核完整收敛后才能启动同一HC05；正式AI步骤须先明确新Provider配置和费用边界，不在聊天中发送密钥。
