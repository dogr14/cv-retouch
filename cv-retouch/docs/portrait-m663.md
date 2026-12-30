# M6.6.3 眼下与法令纹阴影淡化（试验）

[英文开发提示词](../prompts/portrait_m663.md) · [局部光照算法](../src/changzhao/portrait/relief_m663.py) · [试修入口](../examples/batch_m663.py) · [受限脚本](../examples/worker_m663.py) · [验收脚本](../examples/audit_m663.py) · [专项测试](../tests/test_relief_m663.py)

本版轻抬下眼睑下方、泪沟附近以及鼻翼至嘴角外侧的柔和阴影。使用 [M6.6.1](portrait-m661.md) 均衡档作为固定基准，三档只改变新增提亮量。保持原始几何和 RGB 通道间差值。无法改变眼袋形状或消除色素性暗沉。没有复用 M6.6.2 的选点，工作台、偏好与正式成片保持原样。

## 查看结果

每张对照从左到右为 M6.6.1 均衡档、轻柔、均衡、加强、加强档新增提亮量放大 36 倍。前四格采用原尺寸像素，最后一格用于定位。没有变化的档位展示基准。窗口对准加强档累计提亮量最高的局部。

- [photo90 只开眼下](../local/projects/20261227-M663-relief-04/work/crops/001-skin1.png) 的均衡档提亮 219 个像素，最多 3 级。眼妆下方和腮红邻近处值得查看。[均衡档全图](../local/projects/20261227-M663-relief-04/work/001-relief1/result/portrait_balanced.png)
- [photo43 只开法令纹](../local/projects/20261227-M663-relief-05/work/crops/001-skin1.png) 的轻柔档没有变化，均衡档仅提亮 22 个像素，各 1 级。正常尺寸下很难分辨。[均衡档全图](../local/projects/20261227-M663-relief-05/work/001-relief1/result/portrait_balanced.png)
- [DSC_2718 局部](../local/projects/20261227-M663-relief-03/work/crops/029-skin29.png) 的变化面积最大，均衡档中眼下与法令纹区域分别提亮 10,665 和 4,243 个像素。该局部窗口无法展示完整面部。
- [本批 16 组对照](../local/projects/20261227-M663-relief-03/work/crops/) · [逐张验收记录](../local/projects/20261227-M663-relief-03/work/evaluation.json) · [回归日志](../local/projects/20261227-M663-relief-03/work/regression.log)

## 使用与回退

在 cv-retouch 下执行。首条试修命令读取已有 M6.6.1 工程。单图命令从原片重建保护和处理记录，模型推理走 DirectML。多人照遇到主体不确定时，先看编号图，再按本次定位结果加 --subject 和编号。--region 支持 eyes、folds、both，默认 both。

~~~powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -I -B -X utf8 examples/batch_m663.py --previous local/projects/20261227-M661-skin
& $py -I -B -X utf8 examples/batch_m663.py --input local/projects/20261226-M64-stability/inputs/photo90.jpg --region eyes
& $py -I -B -X utf8 examples/batch_m663.py --input local/projects/20261226-M64-stability/inputs/photo43.jpg --region folds
& $py -B -X utf8 -m unittest discover -s tests -v
~~~

每次运行创建新工程。末行给出 work/evaluation.json，按 rows 中的 folder 找对应轮次。result 下的 portrait_light.png、portrait_balanced.png、portrait_strong.png 是原方向全尺寸候选。没有新增像素的档位省略文件，继续使用上游均衡档即可。各轮 relief.npz 保存实际连续提亮量和两个区域的引导图。重放需要保留原片、上游工程与本轮记录。

## 如何确定可调整区域

1. 从原片和上游记录的连续修正量重建均衡档，核对完整像素摘要。沿眼轴和下眼睑定位，在下眼睑下方留出约 0.105 倍眼距。法令纹区沿鼻翼至嘴角的连线向脸颊偏移，在折痕中心留出约 0.035 倍眼距。两个区域分开计算，重叠处归给较强的一侧。
2. 在有效皮肤上分别拟合小范围和大范围亮度平面，估算扣除方向光后的局部阴影。局部证据不足时减弱响应。保护原有硬锁、透明像素、疑点、强边缘和高光。按同一人物的核心皮肤色度中位数，对偏色明显的眼妆和腮红区域减弱或关闭提亮。
3. 只平滑新增量。轻柔、均衡、加强分别按 0.42、0.73、1.0 取整。每通道新增量最多 7 级，相对原片累计不超过 14 级。不提升高光至 255，不改变透明度与其他人物。
4. 验收程序从原方向 PNG 重新解码，核对区域外像素、保护区、疑点、颜色通道、强度顺序、旋转、基准及输出摘要。几何区域复用同一定位函数，真实解剖位置仍依赖关键点和人工审片。

## 2026-12-27 实测

44 张原片自动选择，另有 4 次指定人物，共 48 组。上游跳过 26 组，22 组可试修，其中 6 组三档均没有新增像素。共保存 38 张不同于基准的全尺寸候选。保护区和允许范围外新增修改为零。首个均衡档有变化的样本重放一致。

| 强度 | 输出张数 | 眼下有变化 | 法令纹有变化 | 额外最高提亮 | 相对原片最大通道差 |
|---|---:|---:|---:|---:|---:|
| 轻柔 | 8 | 8 组 | 1 组 | 2 级 | 8 级 |
| 均衡 | 14 | 14 组 | 3 组 | 3 级 | 9 级 |
| 加强 | 16 | 16 组 | 3 组 | 4 级 | 10 级 |

均衡档眼下合计改变 11,613 个像素，法令纹合计改变 4,281 个像素。其中 99.1% 的法令纹变化像素来自 DSC_2718。多数照片效果轻微，样本不支持推断对各种眼袋、黑眼圈或法令纹都有效。均衡档允许区域内高频幅度相对于基准的逐组中位数约为 100.02%，包含无变化样本。高频幅度不能用作自然度评分。

[只开眼下的单图验收](../local/projects/20261227-M663-relief-04/work/evaluation.json) 与 [只开法令纹的单图验收](../local/projects/20261227-M663-relief-05/work/evaluation.json) 均通过。两张单图的三个档位分别和批量结果仅保留对应区域后的像素完全一致。482 项单元测试通过。
