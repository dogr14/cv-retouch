# M6.6 自然磨皮与边缘保护（试验）

[英文开发提示词](../prompts/portrait_m66.md) · [边缘算法](../examples/structure_m66.py) · [试修脚本](../examples/batch_m66.py) · [同档复核](../examples/compare_m66.py) · [自动测试](../tests/test_structure_m66.py)

## 先看实际变化

每张对照从左到右依次为原片、M6.5.1 均衡档、M6.6 均衡档、新旧差值放大 32 倍。前三格按原像素裁剪。脚本用 49 × 49 窗口寻找版本差值总和最大的局部，裁片没有代表整张脸的平均变化。

- [photo43 下颌](../local/projects/20261227-M66-skin/work/crops/021-skin21.png) 的主要差异沿下颌阴影分布。
- [photo18 侧光](../local/projects/20261227-M66-skin/work/crops/011-skin11.png) 的差异集中在脸颊右侧的窄光带。
- [DSC_2692 唇下与下巴](../local/projects/20261227-M66-skin/work/crops/026-skin26.png) 可检查毛孔和唇下明暗过渡。
- [photo10 指定 2 号人物](../local/projects/20261227-M66-skin/work/crops/046-skin46.png) 的平坦区修正量只保留 72.8%，需要留意小脸上的处理是否过轻。

全批有 [22 张均衡档对照](../local/projects/20261227-M66-skin/work/crops/)。同轮 result 目录下的 portrait_light.png、portrait_balanced.png、portrait_strong.png 为原方向全尺寸候选。未将照片加入 final 或写入偏好。以上链接只在保留对应工程的本机可用。

## 算法范围

从原片重新计算 M6.5.1 的皮肤修正，沿用原人物、姿态、保护区、皮肤权重和疑点决定。以眼距控制细、粗两个尺度，分别统计明度和色度的梯度方向。连续的明暗边缘和窄发丝两侧常有共同方向，随机纹理的方向较分散。卷积按有效皮肤权重归一化，剔除支撑不足的梯度。

结构响应从 0 到 1 连续变化。最终修正量等于旧版修正量乘以 (1 − 0.8 × 结构响应)，再按轻柔、均衡、加强三档统一取整。它只能减弱原有修正，不能改变方向或增加修正。修正文件 corrections.npz 保留原计划 baseline_peak、结构响应 structure 和新计划 peak。结构响应不能识别发丝或妆面的语义。原版已有的跳过条件、几何和色彩处理维持原样。

## 运行与回退

在 cv-retouch 目录使用项目 Python。批量模式读取已验收的 M6.5.1 皮肤工程，保留该工程及其原片路径。单图模式重新运行保护定位和基线，模型推理使用 DirectML。每次试修使用独立工程，最后一行给出同档对照报告。

~~~powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -I -B -X utf8 examples/batch_m66.py --previous local/projects/20261226-M651-skin-04
& $py -I -B -X utf8 examples/batch_m66.py --input local/projects/20261226-M64-stability/inputs/photo10.jpg --subject 2
& $py -B -X utf8 -m unittest discover -s tests -v
~~~

示例的 2 号仅适用于这张图。其他照片可以省略 --subject，让保护流程先判断主体。继续用 [M6.5.1](skin-m651.md) 即可恢复原有处理。M6.5.2 的逐点试修单仍绑定原来的候选，不能用于这批新图。

## 2026-12-27 验证

[原图与保护区验收](../local/projects/20261227-M66-skin/work/evaluation.json) · [同档数据](../local/projects/20261227-M66-skin/work/comparison.json) · [单图验证](../local/projects/20261227-M66-skin-02/work/comparison.json) · [回归日志](../local/projects/20261227-M66-skin/work/regression.log)

44 张原片自动选择，另有 4 次指定人物，共 48 组记录。22 组生成候选，26 组沿用原跳过原因，其中人物选择 10 组，姿态 6 组，蒙版 6 组，检测和网格各 2 组。重算的 22 份原计划逐元素一致。66 张全尺寸 PNG 通过解码校验，保护区改动为 0，透明度、方向、三档顺序和通道差符合约束，无新增截断。首组重放一致。单图 photo10 的 2 号人物与批量结果三档全图像素一致。461 项单元测试通过。

| 档位 | 高反差区保留的修正量 | 平坦区保留的修正量 | 高频幅度比中位数（旧 → 新） | 新旧单通道最大差 |
|---|---:|---:|---:|---:|
| 轻柔 | 82.9% | 93.2% | 99.4% → 100.1% | 3 |
| 均衡 | 84.4% | 94.0% | 98.4% → 98.7% | 5 |
| 加强 | 84.2% | 94.2% | 96.8% → 98.0% | 7 |

独立测量仅统计原片 3 × 3 邻域皮肤权重均大于 0.35 的位置。邻域灰度极差至少 16 计为高反差区（3,343 像素），至多 5 计为平坦区（305,634 像素）。保留比例按全批同一区域相对原片的绝对修正量之和计算。高频幅度比衡量候选相对原片的高频能量平方根，按人脸取中位数。

两张大图 DSC_2692 和 DSC_2713 占高反差采样点的 93.2%。部分小脸在这一口径下没有可测边缘。平坦区也可能处在较宽的阴影内，两个尺度的保护可能使小脸提亮偏弱。整体差异较轻，统计结果不能代替人工审美评价。当前只提供独立试修入口，未修改工作台默认行为。
