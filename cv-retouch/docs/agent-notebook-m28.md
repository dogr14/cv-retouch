# M2.8　照片、配方与可执行 Notebook

> 本页记录 M2.8 的实现。当前版本采用[后台队列与只读审阅](agent-timeline-m29.md)，已移除页面内的 JSON 和 Cell 编辑功能。

## 从这里开始

启动 [本地工作台](../start-review.cmd)。如果还在用旧服务，保存手上的工作后重启。选一张照片，在左侧「配方与记录」里打开「调色实验.ipynb」。中间可以切换照片、JSON 和 Notebook。点「分栏」保留照片，点「运行」在 Cell 下方看结果。左侧照片仍然显示原有工作台的画面，实验结果只出现在 Notebook 中。

- 单跑一个步骤会从当前已确认版本重算到这一步。按 Shift+Enter 运行并聚焦下一格。「运行至此」依次填充此前各格，「全部运行」按顺序运行全本。点图可放大，在弹窗中切换调整前后。
- 打开「调色方案.json」可以阅读[示例](../config/agent_review_m28.json)，点「编辑副本」修改，再点「生成 Notebook」。左侧的「当前配方.json」属于 M1.4 全局参数。只有包含 scope 和 steps 的 CV 调色方案能直接生成工作本。
- 「打开文件」可读取本地 JSON 或 ipynb，单文件上限 64 MiB。工作副本保存在页面内存中，点「下载」保留代码和当前输出。刷新后可在同一工程、照片和版本重开。单次运行请求只发送绑定信息和代码，最大 192 KiB。
- 原来的「基础处理.ipynb」包含 8 个 Markdown 记录格。历史文件按只读文本和已有 PNG、JPEG 输出展示。不会执行其中的 Python、HTML、脚本或外部链接，也不会把旧记录冒充可复现步骤。调色实验是附加在已确认底图上的新方案。
- 切换文档不会重置未保存的笔画。运行时使用已确认的图层和保护区。要让新蒙版参与计算，先保存并在方案中引用对应选区。出现新版本后先载入照片，重新打开工作本。旧标签不会自动指向新版本。

## 每格如何运行

默认工作本采用 nbformat 4.5，运行时为 changzhao.cv/1，代码是 JSON。每一格的 ID 决定允许的操作。工作本绑定工程、照片、配方摘要和处理版本。服务端从头解析依赖并检查版本、区域和参数。打开文件不会发起图像计算。

| Cell | 读取与输出 |
| --- | --- |
| baseline | 选择区域及保护区，返回已确认合成图、原尺寸裁剪和分布统计 |
| analysis | 将选定区域与原片对照，返回分析报告与参考裁剪 |
| step-1 | 从底图执行蓝通道曲线，返回前后全图、局部图和保护检查 |
| step-2 | 从同一底图顺序执行曲线和色彩平衡，保留全精度运算顺序 |
| review | 比较至多 4 种强度，展示目标、误差、候选图和推荐理由，可下载推荐方案 |

自定义方案允许 1 至 12 步。每个步骤使用同一份 limits。若没有 target，工作本省略 review。某张照片没有头发区域时，示例会报选区为空，可以在 baseline 改用已有区域。修改代码会清除本格及后续输出。停止运行会丢弃正在执行的结果并取消排队步骤，已进入底层的计算会完成。服务串行处理同一工程的操作，长任务可能暂时阻塞其他请求。

## Agent 无浏览器调用

在 cv-retouch 目录运行下列 PowerShell 命令。需要本地服务已启动，替换端口、工程和照片编号。color open 可以为首次访问的照片初始化处理记录。

```powershell
$python = "local/env/.venv/Scripts/python.exe"
$photo = @("--project", "default", "--id", "<24位照片编号>", "--port", "8765")
$view = & $python src/scripts/local_agent.py color open @photo | ConvertFrom-Json
$version = $photo + @("--revision", $view.revision)
$plan = "config/agent_review_m28.json"
& $python src/scripts/local_agent.py color compare @version --plan $plan
& $python src/scripts/agent_notebook.py @version --plan $plan
& $python src/scripts/agent_notebook.py @version --plan $plan --cell step-2
```

也可以用 --book 指定同版本下载的工作本。命令每次在 local/processed/agent-notebook 下新建目录，单跑时只保存指定格的输出。color simulate 接收常规调色计划，返回像素指标和图片，不占用草稿。color compare 在 local/processed/agent-color 下写入新的证据目录，其中包含 decision.json，有改进时另存 winner.json。

外部 Agent 负责确定目标、保护范围和审美判断。比较器使用选区内的 mean_r、mean_g、mean_b 或亮度中位数 luma_p50。目标是底图测量值加 delta，误差是与目标的绝对差值，单位按 0 到 255 计。底图已在 tolerance 内就直接保留。否则从各步半强度开始，按实测结果缩小或扩大强度。每轮复用同一底图和蒙版。检查失败、像素未变、误差未改善都不能替代当前最佳结果。强度和效果未必单调，预算内的推荐可能仍未达标。

整本运行不会写入选区、建立草稿、提交版本或导出成片。需要采用推荐方案时，先核对作用域、版本、保护检查和原尺寸裁剪，再走 [M2.5 的 preview 与显式确认流程](agent-color-m25.md)。不要将 owner 令牌存入工作本。

## 方案取舍与验证

本版复用浏览器画布、文件树和本地 CV 引擎，代码格只调用允许的操作。另两种扩展路线是独立受信任的 Jupyter 内核和 VS Code 扩展。前者适合自由编写 Python，需要独立进程、信任提示、重启和中断管理。后者适合把文件编辑交给已有 IDE，需要额外维护照片预览、选区交接和扩展安装。当前工作台没有通用 Python 内核、跨会话自动保存、跨格渲染缓存或多张独立照片画布。

使用 DSC_2692.png 和已有冻结配方在临时工程中验证。浏览器运行全部 5 格的服务计算时间合计约 26.6 秒，预热后单跑第 4 格约 3 秒。分开重跑与顺序运行的指标和像素摘要一致。默认方案在测试图上的蓝通道均值从 185.892 到 186.435，目标 186.492，误差 0.057 超过容差 0.05，界面标为未达标。另行在临时工程中测试了取消、确认、撤销、重做、导出和重放，预览、导出、重放像素摘要一致，原尺寸局部图逐像素相同。耗时随照片和缓存状态变化。

[英文开发提示词](../prompts/agent_notebook_m28.md) 还列出了后续工作方向。已有实现范围与限制以上文为准。
