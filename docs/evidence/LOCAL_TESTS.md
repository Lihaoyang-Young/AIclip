# 本次固定源码的本地测试记录

日期2026-12-11（Asia/Shanghai），源码来自GitHub连接器按7bdbd350568eac7f90bbe74253e5bc8818bc9aea下载，54份文件Git blob重算全部一致。未修改业务代码；旧repo检出保持原状。

环境：Windows、Python3.11.9、Streamlit1.67.0、pytest9.2.0、FFmpeg/FFprobe8.1.2（已有本地工具）。与CI Python3.13.18不同，不宣称本地是干净新安装环境。

## 核心分组

~~~powershell
$env:PATH = 'D:\AIclip\.wp02-tools\ffmpeg-8.1.2-essentials_build\bin;' + $env:PATH
$env:PYTHONUTF8 = '1'
& 'D:\AIclip\.wp02-tools\midterm-env\Scripts\python.exe' -u -m pytest -q tests/test_analyzer.py tests/test_contract.py tests/test_pipeline.py tests/test_workspace.py --junitxml=D:\AIclip\phase3-audit\core-tests.xml
~~~

实际：46 passed、6 subtests，0.74s。[原始XML](raw/core-tests.xml)。早先不含real_proxy的子集44 passed、2 deselected、6 subtests，不能与46累加计数。

## 媒体分组与路径失败

首次普通媒体测试使用宿主默认临时目录，其中含#!。实际4 failed、2 passed；错误为concat无法打开预期0001.mov，路径被解析到错误父目录。[失败原始XML](raw/media-tests.xml)。

不改源码，改TEMP/TMP为工作区普通路径后：

~~~powershell
$env:TEMP = 'D:\AIclip\phase3-audit\tmp'
$env:TMP = $env:TEMP
$env:PYTHONUTF8 = '1'
$env:PATH = 'D:\AIclip\.wp02-tools\ffmpeg-8.1.2-essentials_build\bin;' + $env:PATH
& 'D:\AIclip\.wp02-tools\midterm-env\Scripts\python.exe' -u -m pytest -q tests/test_editor.py tests/test_e2e.py tests/test_transcription.py --junitxml=D:\AIclip\phase3-audit\media-tests-clean-temp.xml
~~~

实际6 passed、3 subtests，3.06s。[复验XML](raw/media-tests-clean-temp.xml)。这些测试实际生成、裁切、拼接或提取媒体，ASR仍为测试替身。

## 全量页面测试

全量python -u -m pytest -q多次尝试均只输出28个进度点后长时间未完成，包含普通TEMP复验；主动中断，没有最终统计或完整JUnit。AppTest等待根因未定位，不能标本地全量成功，也不能简单断言页面业务失败。

## 已核实CI

固定SHA push事件的[CI](https://github.com/Lihaoyang-Young/AIclip/actions/runs/48032734327)在Linux/Python3.13.18完成：collected72、72 passed in28.99s，job147361621992。已读取原始job日志，存于[ci-tests.log](raw/ci-tests.log)。CI执行pytest，模型测试为离线替身，不是本次真实云模型调用。

本地52项分组通过、默认临时路径失败、全量中断和CI72项成功是四条不同证据，不互相覆盖。本次未运行真实云模型/生成API、未部署、未组织新手测试，全部P3新需求仍未验收。
