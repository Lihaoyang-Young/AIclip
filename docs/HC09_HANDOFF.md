# HC-09 异机验收交接

当前结论（2026-12-16）：用户明确确认HC-09通过，已接续DU10；下文首次不通过/修复等待描述保留为历史交接，不代表当前状态。见[当前路线图](ROADMAP.md)。

状态：**HC-09首次暂不通过，修复后同关复验**。旧版本技术成功保留；当前本地补修已通过195项后端、47项前端、18项浏览器回归及工作区独立复核，远端完整CI与最新评论尚待核验。详见[续修记录](evidence/DU-09/hc09-progress-fix/continuation.txt)。本分支不代表HC通过，不应提前合并main或进入DU10。

## 获取代码

需有此私有GitHub仓库的读取权限。新建独立目录，避免覆盖正在开发的DU04或其他分支：

```powershell
git clone --branch feat/phase3-du09 --single-branch https://github.com/Lihaoyang-Young/AIclip.git AIclip-du09
cd AIclip-du09
```

已有克隆也可以先确认工作区干净，再 `git fetch origin`、`git switch --track origin/feat/phase3-du09`；本地已有同名分支时切换后使用 `git pull --ff-only`。不要把未提交修改直接覆盖掉。

## Windows首次安装与配置

本地已验证Python3.12.14与Node24；CI配置为Python3.13/Node24。需要已安装Python3.12或3.13、Node24和Git。若使用3.13，将下面的 `py -3.12` 改为 `py -3.13`。任一步失败先停下并记录报错。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
npm ci --prefix web
npm --prefix web run check
```

在项目根目录**新建私有.env**，按.env.example填写 `DASHSCOPE_API_KEY`。仅在文件尚不存在时复制模板：

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

密钥由验收者自行配置，或通过团队已授权的私密渠道取得。不要发到PR、截图、日志或提交；提交不包含.env、账户/会话数据库、node_modules或构建缓存。拍摄规划的真实生成会调用千问API，按实际账户计费；无需另配素材生成Provider。

## 启动并体验

```powershell
$env:AICLIP_SECURE_COOKIES = '0'
$env:AICLIP_DATA_DIR = "$PWD\data"
.\.venv\Scripts\python.exe -m uvicorn server.app:app --env-file .env --host 127.0.0.1 --port 8000
```

打开 http://127.0.0.1:8000 ，注册新账户或登录自己已有的账户，从创意新建项目。这是自己的体验数据，不使用开发者随机测试账户。只监听本机回环，不是公网部署。仅规划HC不需要先准备视频或启动Worker；素材分析/成片的既有流程另需FFmpeg、FFprobe和Worker。

请完成这5项体验：

1. 用自己的创意生成计划：阅读可选澄清问题，补充回答或跳过，查看叙事、脚本、分镜及必拍清单。
2. 手改一段脚本、一个分镜并保存：确认修改准确、手改保护提示清楚。
3. 只选择镜头2用自然语言修改：其他镜头和受保护属性应保持；需要重写保护属性时明确解除对应保护。
4. 标记拍摄完成：分镜与清单应同步；刷新页面后内容、状态与进度保留。
5. 切到素材准备再返回：规划不丢失。重点判断指导能否照着拍、界面是否好用、是否有阻塞或让人困惑的操作。

## 可选自动复测

在同一个PowerShell中让E2E的子进程使用本项目Python，再安装Chromium并执行DU09两个用例：

```powershell
$env:PATH = (Resolve-Path .venv\Scripts).Path + ';' + $env:PATH
npm --prefix web exec -- playwright install chromium
npm --prefix web run test:e2e -- du09.spec.ts
```

这组浏览器用例使用明确的本地模型fixture。真实模型复测使用下方独立脚本，默认读取私有.env，不改用fixture：

```powershell
.\.venv\Scripts\python.exe scripts\du09_real_acceptance.py --env-file .env --output outputs\hc09-real
```

完整媒体回归需要FFmpeg/FFprobe在PATH。Windows环境若临时目录含特殊字符，可将TEMP/TMP指向项目outputs内新建的干净目录；不要更改测试断言。自动测试结果不代替人类体验结论。

## 在Draft PR中反馈

请由实际体验的那位人类在PR评论填写：

```text
HC-09：通过 / 不通过
验收者：GitHub用户名或姓名
时间与环境：系统、Python/Node版本
测试的分支提交：git rev-parse HEAD 的结果
体验结果：上述5项的结论
问题：复现步骤、预期与实际结果；必要时附不含密钥的截图
```

出现技术故障时记录完整错误和操作步骤，不需要验收者修改业务代码；回到同一DU修复后重验。只有明确的人类“HC-09通过”才可登记通过，再转正式PR走合并流程。

正式技术证据：[summary.md](evidence/DU-09/formal-verified-20261215/summary.md)、[独立复核](evidence/DU-09/formal-verified-20261215/review.md)、[HC记录](evidence/DU-09/formal-verified-20261215/human.md)。首次失败/修复历史保留在同目录其他证据包中，不代表当前仍受阻。

## HC-09首次不通过后的复验

首次反馈见[HC记录](evidence/DU-09/formal-verified-20261215/human.md)，问题为HC09-PROGRESS-01。当前补修尚未提交发布；固定修复提交交付后，重新运行 `npm.cmd --prefix web run build`，重启服务，使用原浏览器/原项目继续同一HC；保留sessionStorage及数据库。若提示旧草稿缺版本或基准版本已变化，先对照最新计划与草稿，再点击“已核对最新计划，保留草稿继续编辑”。若另有旧进度冲突，再选择“按分镜状态恢复进度”或“按清单勾选恢复进度”；脚本/分镜文字/备注保留，最后主动点击保存。无需两侧重复勾选。

重点复验：只改分镜即同步全部关联清单；只改清单即联动分镜，多个清单部分完成仍待拍；跨标签取消完成、保存并刷新后两端一致；跳过清空关联勾选，再编辑清单按全部勾选情况恢复待拍或完成。继续完成原5项体验，记录修复SHA及同一HC-09结论。
