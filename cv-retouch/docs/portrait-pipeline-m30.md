# M3.0　Agent 混合人像精修

[M3.4 自然瘦脸与液化](natural-face-m34.md) 使用同一套 portrait/1 和工作本。face_slim/1 单独运行，支持冻结选区、保护笔、处理记录与离线重放。

## 试跑

启动[工作台](../start-review.cmd)并打开照片。在左侧「配方与记录」打开「人像精修.ipynb」，点「全部运行」。[示例计划](../config/agent_portrait_m30.json)需要面部皮肤和头发分区。任一区域为空时，请让 Agent 根据照片准备合适的计划。当前工程的保护层生效，尚未保存的笔画不会参与计算。

默认工作本先检查底图、分析人像，再运行分频磨皮、面部明暗塑形、头发曲线和锐化。中间每格展示这一步相对上一步的变化，最后一格展示完整结果相对已确认底图的变化。可点图片看局部，展开参数看检查值，或在同一照片、同一配方的两次运行间比较。页面只读，代码和参数由外部 Agent 准备。

工作台默认审阅，下载的 ipynb 包含命令、指标和预览。自 M3.2 起 Agent 可[显式导出全尺寸 PNG](beauty-contour-m32.md)。不会自动改变处理版本、创建选区或占用草稿。原来的调色工作本和候选搜索继续可用。

## Agent 命令

在 cv-retouch 目录用 PowerShell 执行。替换照片编号、工程编号和服务端口。--describe 不需要启动服务，其余命令由运行中的本地服务执行。

```powershell
$python = "local/env/.venv/Scripts/python.exe"
& $python src/scripts/agent_notebook.py --describe
$photo = @("--project", "default", "--port", "8765", "--id", "<24位照片编号>")
$view = & $python src/scripts/local_agent.py color open @photo | ConvertFrom-Json
$version = $photo + @("--revision", $view.revision)
$plan = "config/agent_portrait_m30.json"
& $python src/scripts/agent_notebook.py @version --plan $plan
```

--detach 可提交后退出。--cell step-2 强制单跑第 2 个编辑步骤，--from-cell step-2 强制从这里重算至末尾，--through step-2 运行到这一步，--cell review 独立生成全流程对比。--book 可重跑同工程、照片、配方及处理版本的已下载工作本。详见[后台任务队列](agent-timeline-m29.md)。

## 计划格式

顶层必须指定 pipeline 为 portrait/1、scope 和 1 至 12 个 steps。顶层和每步都可指定 protect 与 limits。每步的 scope 只会缩小顶层范围，protect 叠加于顶层保护区和工程保护层。单步的额外保护仅对该步生效。默认只写入完全不透明的像素，显式开启 silhouette 的最后一步允许移动透明边缘。保护区仍可能参与邻域取样。选区使用原片坐标，变形后不会重新定位五官。

- scope 单选 {"whole":true}、{"region":"face_skin"} 或 {"selection":"已保存的64位选区编号"}。region 可用 background、hair、face_skin、body_skin、clothes、accessories。protect 是分区名或已保存选区编号的数组。
- 每步还可选 {"smart":{"part":"eyes"}} 等现有[智能选区](segmentation-m172.md)。需要模型时沿用 GPU 推理。推理失败不会扩大到全图。智能选区和后续步骤会重算，要求严格复现时请先保存选区并引用编号。
- limits 支持 max_new_clipped 和 max_skin_changed 两个非负整数像素上限。顶层限制既检查单步，也检查最终累计结果，步骤可收紧上限。检查未通过会停止后续执行。prevent_clipping 是可选的单步布尔值，开启后将新触及 0 或 255 的通道退至 1 或 254，指标中记录干预的通道数。它不能恢复原片已有的过曝或死黑细节。
- 一条 color 步骤可包含多种有顺序的颜色运算，在该步骤结尾统一量化。不同步骤之间传递原尺寸 8 位 RGB 或 RGBA 像素。程序不使用预览 JPEG 作为后续步骤的输入。

| op | 使用方式 |
| --- | --- |
| frequency | 分频磨皮，low、high 分别为低频均匀化和高频衰减，范围 0 至 1，默认 0.4、0.12。沿用肤质权重和已有五官关键点保护 |
| smooth | 双边滤波磨皮，strength、texture、radius、feather 默认 0.35、0.8、0.001、0.002，半径和羽化相对照片短边 |
| local | 局部 exposure、warmth、saturation、smooth、sculpt。省略的参数为 0，sculpt 是明暗塑形 |
| liquify | moves 是 1 至 32 条推移记录，start、end 是归一化坐标，radius 相对短边。位移不能超过半径的 15%，采样越界或发生折叠时拒绝。最后一步可显式开启 [silhouette](beauty-contour-m32.md) 推移透明边缘 |
| reshape | 选区沿自身轴向缩放，width、length 为 -12 至 12 的百分数，angle 为角度。变形限制在选区内，不能用来扩展透明轮廓 |
| beauty | 按关键点调整[五官和身体比例](beauty-templates-m31.md)。默认锁定透明度。仅最后一步可显式开启 [silhouette](beauty-contour-m32.md) 让指定身体部位的颜色和透明度一起移动 |
| heal、clone | 修补或仿制需要已保存的小选区或明确的 spots。clone 的整数 dx、dy 为取样位置减目标位置的像素偏移。正方向为向右、向下。heal 的 radius 是补洞半径，默认 3 像素 |
| levels、curves、dodge、burn、blur、high_pass、unsharp、grayscale、invert | 沿用 [M2.1 参数](portrait-tools-m21.md)。这些滤镜及修补支持 opacity 0 至 1、blend 和 0 至 64 的 1024 网格内羽化 feather。使用工程选区替代磁盘蒙版路径 |
| tool | 兼容 [M2.2](layers-m22.md) 的 tool、strength、opacity、blend、feather，按原有整数百分比输入 |
| grade、tone | 前者可指定 ev、warmth、tint、contrast、highlights、shadows、saturation。后者指定 preset 为 clear、warm 或 neutral，strength 为 0 至 1 |
| color | steps 传入 [M2.6](agent-color-m26.md) 的调色操作数组，支持亮度蒙版 |

### 显式局部修补

以下只说明坐标格式。实际运行前先在照片上核对坐标，避免处理妆容或痣。spots 的 x、y 从左上角起归一化，第三项为原尺寸半径像素。每步最多 64 个点，每个半径 1 至 128 像素。总修补面积不超过 50 万像素及画面四分之一。相距很远的点可能需要分步。

```json
{
  "pipeline": "portrait/1",
  "scope": {"region": "face_skin"},
  "steps": [
    {"op": "heal", "spots": [[0.5, 0.3, 5]], "radius": 3, "opacity": 0.7},
    {"op": "clone", "spots": [[0.51, 0.31, 4]], "dx": -8, "dy": 3}
  ]
}
```

## 缓存和验证

计划依赖包含底图身份、已确认版本、范围、保护和按顺序排列的前序操作。运行中直接传递全尺寸帧，后台为每个工程额外保留最多 64 MiB 的压缩像素差值。只改后续步骤时可恢复匹配的前序帧，恢复后校验像素摘要。缓存被淘汰或服务重启后，缺少的原尺寸输入会从底图重建。历史预览和指标仍由原有队列保存。

在临时工程使用 DSC_2692.png 验证了示例的逐步像素衔接、单跑最终检查与整本运行的一致性。另用明确坐标验证了修补、仿制、局部推移和磨皮。保护区、作用域外及透明度改动均为 0。示例启用端点保护，实测新增截断像素为 0。上述指标检查写入范围与数值，实际视觉效果需看图判断。

[引擎实现](../src/scripts/portrait_pipeline.py) · [自动化测试](../tests/test_portrait_pipeline.py) · [英文任务书](../prompts/portrait_pipeline_m30.md)
