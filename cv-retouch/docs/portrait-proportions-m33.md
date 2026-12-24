# M3.3　人像比例分析与试调

重启[本地工作台](../start-review.cmd)，打开照片，在「配方与记录」中打开「人像比例分析.ipynb」。点「全部运行」，第二格显示测量、缺测原因及试调依据。若有候选，后面的格子会展示调整前后的整图和局部。照片透视明显、定位不足或没有触发试调条件时，工作本只保留底图和分析两格。

打开动态工作本时，后台按当前照片、配方、已确认版本和保护层生成步骤。重跑既有工作本会保留当时的步骤，分析格按当前可用点位重新测量。需要重新选方案时，关闭该模板标签再打开，或从 CLI 重新提交 --proportions。原片、图层、已保存选区及历史版本保持原样。

## Agent 调用

在 cv-retouch 中运行。替换工程、端口及照片编号。仅测量时加 --cell analysis。--proportions 可与 --hairline X Y 配合使用，坐标在方向校正后的原片上，以左上角为原点，横纵值分别按图宽和图高归一化到 0 至 1。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$photo = @('--project','default','--port','8765','--id','<24位照片编号>')
$v = & $py src/scripts/local_agent.py color open @photo | ConvertFrom-Json
$version = $photo + @('--revision',$v.revision)
$result = & $py src/scripts/agent_notebook.py @version --proportions | ConvertFrom-Json
$result.trials
$result.notes
Get-Content -Raw -Encoding utf8 $result.report | ConvertFrom-Json
```

默认会在 local/processed/agent-notebook 下创建新目录。work.ipynb 包含执行过的格子及预览，proportions.json 保存分析结果，有候选时另存标准的 [portrait/1](portrait-pipeline-m30.md) 计划 plan.json。单跑其他格子时不会另存未执行的分析。--detach 仅返回队列任务，可用 --download 取回工作本。需要复查时可用 --book 传入之前的工作本。核对后显式加 --export-png 可[另存成片](beauty-contour-m32.md)，仅分析的工作本没有可导出的变形结果。

## 如何读数

所有数值描述该照片的二维投影。计算前按原始宽高还原坐标，再分别以脸侧连线和肩线作为局部横轴。透视、表情、妆发、遮挡和姿态都会影响读数。

| 字段 | 计算方法与缺测条件 |
| --- | --- |
| eyes.segments_in_eye_widths | 68 点索引从 0 开始。依次将 0、36、39、42、45、16 投影到脸部横轴，得到两侧留白、两个眼宽和内眼角间距。以双眼平均宽度为 1，第三段是 gap_to_eye |
| thirds | 眉线取 19、20、23、24 点的均值。眉线至鼻底 33 为中庭，鼻底至下巴 8 为下庭。模型没有发际线点，只有显式传入额头中央发际线坐标才计算上庭。刘海或头饰遮挡时请保留缺测 |
| jaw.width_to_face | 下颌 5 至 11 点的横向投影除以脸侧 0 至 16 点间距 |
| shoulders.face_to_shoulders | 脸宽除以肩点间距，作为头肩关系的近似参考。实际头宽未知，头饰、发型不计入 |
| shoulders.chin_gap_to_shoulders | 下巴到肩线的垂直投影距离除以肩宽。肩点置信度不足、画面裁切或头部偏离肩线中心过远时留空 |

## 试调规则

以下数值是本项目选择轻微对比方案的经验参数，没有对人像进行美观评分。模型标记为侧脸、脸宽低于 120 像素或两眼投影差异过大时停止自动建议。姿态检测沿用 GPU 模型，肩点缺测时仍可出面部报告。

最多选择两项，按以下顺序考虑。受保护的关键位置不参与对应调整。自动方案锁定透明通道，保留头发、配饰、背景及工程保护层。

1. 内眼角间距与平均眼宽之比落在 0.65 至 1.45，且与 1 相差超过 0.12 时，试调眼距，最大幅度 1.5%。间距接近一个眼宽而脸宽在 5.35 至 6 个眼宽之间时，试放大双眼，最大 2%。
2. 下庭与中庭之比在 1.12 至 1.45 之间，且唇下间距可用时，试缩短下巴，最大 1.5%。
3. 下颌与脸宽之比在 0.70 至 0.84 之间时，试收下颌，最大 2%。
4. 颈肩投影比在 0.11 至 0.20 之间、两肩置信度均至少 0.45 且头肩方向接近时，试增加视觉颈长，最大 2%。需复核领口、手指和项链。

### 实测

独立临时工程中，DSC_2692 和 DSC_2718 的内眼角间距约为平均眼宽的 1.19 倍，两个工作本均生成眼距 −1.3% 的对比。整本执行与单独重跑最终对比的指标和像素摘要相同，保护区、范围外及透明度改动均为 0。DSC_2709 的侧脸透视较大，工作本仅生成两格。单张照片是否需要保留某项调整由审片者决定。

[分析脚本](../src/scripts/portrait_proportions.py) · [后台入口](../src/scripts/agent_notebook.py) · [回归测试](../tests/test_portrait_proportions.py) · [英文任务书](../prompts/portrait_proportions_m33.md)
