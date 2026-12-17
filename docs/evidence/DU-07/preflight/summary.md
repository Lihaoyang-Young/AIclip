# DU07 preflight交接

**只完成契约提案和本机真实FFmpeg/DSP实验；未实现DU07、未完成D1正式检查、无独立Reviewer签核、HC07延期/未通过。**

- 读取产品HEAD `9f4c1f95c8996d3285d3fb8b065046d1c3c476fd`；没有改产品/测试/共享文档，没有commit/push，没有进DU06/DU09目录，没有读旧.env/Key或调用Provider。
- [契约提案](contract-proposal.md)给出真实调用链、具体待适配IR/命令、split音画/字幕映射、增益顺序、间接音量保护、CAS/单次授权/undo、配额、测量后发布和DU06集成清单。全部新增接口均为**待实现**。
- [首轮预登记](measurement-plan.md)、[第二轮补充](measurement-plan-addendum-02.md)、[第三轮补充](measurement-plan-addendum-03.md)，[独立脚本](measure_dsp.py)仅Python标准库；媒体全是公式音调/零信号，留在runtime，不嵌证据。
- 收尾时观察到其他会话将HEAD推进至 `5b65ea48cf43a7b3a1fda51c501d0bdfff4a77ca`（中间`49fe71a`）；`git diff --name-only 9f4c1f9 HEAD`仅共享进度/DU05与DU08证据，没有产品代码变化。本工作没有执行这两次提交；native各轮保留自身开跑时HEAD，读取产品基线未静默替换。

## 实际运行

环境：Python3.13.14 / Windows11 / FFmpeg `2026-10-22-git-bf0e831606-full_build-www.gyan.dev`。每轮目录含原始argv JSONL、stdout/stderr、结果、媒体hash清单与脚本hash；02/03同时有计划与脚本快照，01另保留原脚本。

| 运行 | 结果 | 保留的首失败/修复 |
| --- | --- | --- |
| [native-01](native-01/results.json) | 10/11 native向量通过，exit1 | V06单声道对白自动转stereo导致-3.0103 dB，原对白保幅断言未放宽 |
| [native-02](native-02/results.json) | 10/13通过，exit1 | V06声道修复后暴露sidechain EOF少4864样本；V12压力归一化失败；V13有限窗调幅频谱投影被误判串音 |
| [native-03](native-03/results.json) | **12/13通过，仍exit1** | V06双方输入补1 s保护尾再trim恢复全长；V13恒增益窗保留1e-6门槛，另加全长逐样本1e-7参考；**V12仍真实失败，不弱化断言** |

具体实值：

- 0.5 s fade、linear/hold/smoothstep gain与解析RMS匹配；`aeval`立体声左右全长最大误差约1.46e-8/6.92e-9。`volume eval=frame`阶跃首高样本49162而理想48000，约24.21 ms偏移（含信号阈值定位）。
- 两段3 s重叠1 s输出240000样本=5 s；线性中点400/1000 Hz各约0.1，不相关等功率中点RMS0.141419；同相等功率约**+3.001 dB**，不是任意素材保证等响。
- J对白源[1,4)到Timeline[1,4)，相对指定画面切点2 s提前1 s；onset48001/末191999，L音轨到3 s；源区外频率无泄漏。**画面切点与字幕为算例锚，未验证产品视频/字幕执行**。
- [ducking测值](native-03/duck-windows.json)：对白期间音乐**-16.8129 dB**；对白约0.200000001（无-3 dB意外下降）；两段间隙恢复约0 dB。音乐和混合均480000样本，100 ms包络保存至尾部。
- 普通双音混音两遍R128：PCM/AAC均**-16.05 LUFS**，TP分别**-12.79/-12.69 dBTP**；独立复测，不拿目标当实值。实际normalization_type是dynamic，不能声称linear=true保证线性。
- 静音peak/RMS=0；-90 dBFS低gate输入I=-inf，显式旁路而非无穷增益。32/44.1/48/96 kHz到48k后每输出48000样本，有效区间[5926,29926)，400 Hz幅度约0.2。
- 三路同相幅度0.8的总线（原峰值2.4）sample limiter后峰值0.949999988，无10 ms意外静音；这**不是AAC true-peak保证**。无音轨合成视频补零/AAC后仍0 RMS/peak，1 s/48k stereo，完整解码。
- [高crest V12](native-03/high-crest-results.json)：TP=-1.5 preset最终PCM/AAC **-26.69/-26.70 LUFS**，TP **-1.63/-1.57 dBTP**；TP=-3 preset为**-27.61/-27.61 LUFS**，TP **-3.12/-3.08 dBTP**。真峰值合格但离-16目标很远，归一化压力向量失败。没有将更保守TP或已有普通向量成功冒充通用成功。

## 复现/下一步

从仓库根用新目录执行，避免覆盖已有失败：

```powershell
python docs/evidence/DU-07/preflight/measure_dsp.py --run-id native-04
```

当前脚本预计仍因V12退出1，这是保留失败，不是工具启动错误。`commands.jsonl`中的argv列表是跨平台准确重放源；人读`commands.log`使用shell quoting，**不是可直接粘贴到PowerShell的脚本**。历史脚本快照用于审计；要重放旧版应把快照放回本preflight标准脚本位置的独立副本，不从深层目录直接执行（ROOT按固定位置推导）。

主Developer应先等DU06固定产品，再确认Registry/关键帧和保护投影迁移；先打通真实split音频+字幕→gain/fade/crossfade→duck→导出，随后解决高crest有界归一化/后验发布失败策略，移植向量到真实API并补权限/CAS/发布保护、相关累计回归。不能只添加loudnorm滤镜就把R031/AT031记完成。真实语音/听感、浏览器、正式模型、服务器、独立复测及人类关卡均未由本工作执行。
