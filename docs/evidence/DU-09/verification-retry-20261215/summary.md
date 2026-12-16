# DU09 正式验证重试

日期：2026-12-15（Asia/Shanghai）。被验证提交：`33c191f71e8630c5f35c1ee119a4dc7e4426d441`；产品实现提交：`3913fd1b52dc918fde618128ea0f9b8eb7bdde4d`。开始与结束时产品工作区无改动。

结论：**三项均已实际重试，仍未通过。阻塞需要执行环境提供正常的本机回环及外网访问；不能用离线兼容测试替代正式验证。**

| 验证项 | 本轮执行与结果 | 状态 |
| --- | --- | --- |
| 正式前端构建 | Node v24.21.0 / npm 11.19.0。`npm ci --ignore-scripts --cache D:\AIclip\.wp02-tools\du09-validation-npm-cache --fetch-retries=0 --fetch-timeout=10000 --no-audit --no-fund` 退出1：下载锁定的 yargs-parser-21.1.1.tgz 时连接系统代理被操作系统拒绝，`connect EACCES 127.0.0.1:15732`。随后标准 `npm --prefix web run check` 退出1，tsc不可用，未到达构建。 | 阻塞，未完成 |
| 浏览器 E2E | `npm --prefix web run test:e2e -- du09.spec.ts` 退出1，playwright不可用。没有浏览器测试实际启动，没有截图或浏览器通过证据。 | 阻塞，未执行用例 |
| 真实模型闭环 | 使用已提供的私有 `.env` 与既定 qwen3.8-omni-flash；真实脚本再次尝试一次模型调用，返回HTTP 502 / planning_provider_failed，进程退出2。没有取得可验收的生成结果，没有改用其他模型或固定响应。 | 失败/阻塞，未成功 |

系统代理连接另经Node标准http请求独立检查，立即返回 `EACCES`。此为操作系统拒绝当前执行环境的连接；不是已证明的密钥失效、额度不足或模型不支持。真实脚本本轮只记录异常类型RuntimeError，因此不将代理拒绝臆断为该模型请求的唯一上游原因。

真实脚本的HTTP层使用此前的内存ASGI测试运行工具，避开不可用的事件循环唤醒socket；实际Provider调用仍使用真实HTTP。该工具没有赋予网络权限，也不算真实浏览器或已启动服务器证据。

原始记录：raw/npm-install.log、raw/frontend-check.log、raw/e2e.log、raw/real-run.log，以及 raw/real 下的请求、失败响应与状态。没有复制私有配置或Authorization。

## 可联网环境中的复跑方式

需要Python3.13、Node24、FFmpeg/FFprobe可用。以下命令在仓库根目录执行；任何命令失败应先处理该失败，不能继续宣称整组通过：

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
$env:PATH = (Resolve-Path .venv\Scripts).Path + ';' + $env:PATH
$env:TEMP = Join-Path (Get-Location) 'outputs\validation-temp'
New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
$env:TMP = $env:TEMP
npm ci --prefix web
npm --prefix web run check
npm --prefix web exec -- playwright install chromium
npm --prefix web run test:e2e -- du09.spec.ts
.\.venv\Scripts\python.exe scripts\du09_real_acceptance.py --env-file .env --output outputs\du09-real-verified
```

E2E会启动专用本地端口15173/18002/19091及真实Worker，Provider在这组用例中是明确的本地fixture；最后一个命令才使用真实模型，可能产生API费用。`.env`只用于真实验证，不写进报告或提交。上述命令是接管步骤，本轮未在另一台机器执行，不是通过记录。

后续完成这三项后仍须独立Reviewer复核，再进入HC-09。此次不改变ROADMAP/RTM的受阻状态，不启动DU10，不推送远端。

## 后续关闭记录

上述为当时受限工具环境重试的历史结果。后续用户普通PowerShell验证及Developer/Reviewer正式复核已完成，三项均通过；当前等待HC-09。见[正式补验](../formal-verified-20261215/summary.md)，本次不改写原始失败数据。
