# M1.2 · 参考风格提取与有界搜索

推荐先看[五组全身对照](../local/processed/m12-study-01/review/overview.png)、[面部裁片](../local/processed/m12-study-01/review/faces.png)和[五图合并效果](../local/processed/m12-study-01/pooled/compare.jpg)。对照图从左到右依次为参考、原图、M1.1、M1.2。结果只保存在本机，原片和历次实验保持只读。

## 如何选用

| 目的 | 入口 | 保存或读取的内容 |
|---|---|---|
| 换原片，沿用参考作品的共同风格 | extract 后使用 fit --style | style.json 保存逐图统计、支持张数、中位数和四分位距。后续无需再加载参考照片 |
| 直接套用 | apply --profile | profile.json 保存本次拟合的 RGB 曲线、分离色调、饱和度与皮肤参数 |
| 保持系列一致，允许小幅变化 | fit --style 加 --seed-profile 与 --radius | 在种子预设周围搜索非皮肤参数，皮肤按新原片独立拟合 |
| 原图离线复现 | replay --recipe | recipe.json 连同 labels.png 和 weight.png 一起保留。重放校验原图、参数和蒙版，不重新推理 |

[预设包](../local/processed/m12-study-01/review/presets.zip)中 ref-01 至 ref-05 为五个单图预设，pooled 为共同预设。每套都有 style.json 和 profile.json。只想直接使用时可从下方 apply 开始。

## PowerShell 实例

在 cv-retouch 目录执行。项目虚拟环境沿用 M1.1，默认 RTX 2060 运行 DirectML 分割和关键点，CPU 完成搜索和渲染。每条命令写入新目录。省略 --full 仍检查全尺寸像素，但不保存全尺寸 PNG。

~~~powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$cli = 'src/scripts/style_m12.py'
$base = 'local/processed/m12-study-01'
$job = 'local/processed/m12-' + (Get-Date -Format yyyyMMdd-HHmmss)
$img = 'local/inputs/DSC_2718.png'
$refs = 1..5 | ForEach-Object { "local/processed/ref5-1797771767901/subject$_.png" }

# 提取五图共同统计。只用一张时也可以直接 fit --reference 单张路径
& $py -B $cli extract --reference $refs --out "$job/common"
& $py -B $cli fit --input $img --style "$job/common/style.json" --out "$job/refit" --full

# 使用已有合并预设。--adapt 仅在皮肤检查失败时按步长回退，严格固定时省略
& $py -B $cli apply --input $img --profile "$base/pooled/profile.json" --adapt --out "$job/direct" --full

# 围绕已有预设搜索。随后在同一原片上离线重放
& $py -B $cli fit --input $img --style "$base/common/style.json" --seed-profile "$base/pooled/profile.json" --radius 4 --out "$job/local" --full
& $py -B $cli replay --input $img --recipe "$job/local/recipe.json" --out "$job/replay" --full
& $py -B $cli registry
~~~

## 参数与搜索

- 非皮肤区域共用 14 个整数参数。RGB 三通道各有 64、128、192 三个控制点，偏移范围 ±24，端点固定为 0 和 255。阴影和高光各有红、蓝两个偏移量，范围 ±14，绿色分量作亮度补偿。饱和度范围 ±24%。曲线控制点严格递增，分离色调在黑白端衰减。
- 搜索从零调整或种子值出发，先联合移动曲线，再细调各通道。损失包含亮度分位数、色度、明暗部色偏，另惩罚大幅调节和曲线斜率突变。局部搜索不能保证全局最优。半径为各参数原生单位，默认 4，取值 0 至 48，始终与全局边界取交集。半径 0 只锁定非皮肤部分。
- Agent 读 registry 的 ambient 三元组获取最小值、最大值、步长，skin 二元组为绝对上限和步长。apply --edits 接受绝对值 JSON，例如 {"shadow_blue":4,"saturation":-3}。fit 的报告记录种子、边界、初始和选中得分，完整候选见 fit-trials.json。早期未传种子的试跑使用完整注册范围。
- 每张参考图单独分割，重复文件按 SHA-256 拒绝。先排除皮肤和低权重边缘，再在最暗和最亮四分之一内找低色度像素估计偏色。样本不足时跳过对应色偏项。每张作品一票，仅保留超过半数作品支持的区域和特征。非皮肤目标按四分位距降低分歧大的特征权重。人物占比、服装颜色、环境光和相机处理仍会影响统计。
- 皮肤保留 M1.1 独立约束。五官定位不可靠时锁定脸部，皮肤 L* 中位数绝对变化上限 3.5，a*、b* 中位数组成的向量位移上限 3。区域采样或全图可见像素剪切增加超过 1 个百分点时拒绝。透明、半透明和零权重像素保持原值。详见[保护机制](region-grade-m11.md)。

## 低用量 Agent 提示词

> 只使用指定参考与原片。在本地执行 M1.2。有 style.json 时复用它，有种子时先在半径 4 内搜索。逐图保留 brief、masks、tone、skin、balance、review、finish 七步记录、retouch.ipynb 和 events.jsonl。先看命令摘要、报告 warnings、guards_failed、面部指标和 compare.jpg。异常时才读对应候选。拒绝的结果不得作为成片，待审结果不得写入长期偏好。汇报与上次的差异、可见缺陷和复用路径。

## 本地验证

复用前五张已校正方向的参考裁片和同一张 5504 × 8256 RGBA 原片 DSC_2709。下表沿用 M1 的全图与脸部统计距离，越小越接近参考分布。脸部只比较亮度。这个指标不衡量审美偏好。

| 参考 | M1 | M1.1 | M1.2 | M1.2 面部 L* 变化 |
|---|---:|---:|---:|---:|
| 01 | 0.59 | 1.29 | 1.37 | −0.72 |
| 02 | 2.37 | 5.13 | 4.55 | −2.05 |
| 03 | 2.32 | 3.03 | 2.37 | +1.24 |
| 04 | 3.94 | 4.52 | 4.21 | 0.00 |
| 05 | 2.52 | 4.95 | 4.48 | −2.75 |
| 均值 | 2.35 | 3.79 | 3.39 | |

四组较 M1.1 改善，均值降低 10.3%。01 组略退步，建议并看 M1.1，留意白发高光与红衣饱和度。M1 全局匹配距离更低，但面部平均色度漂移为 7.58，M1.1 与 M1.2 均为 1.13。第 04 组参考皮肤受复杂光影影响，保留原肤色。五张参考的非皮肤 L50、L90、L98 分歧较大，合并结果只能作起点。以上都未标记为用户认可。

[复核脚本](../src/scripts/review_m12.py)逐张检查原片、参考、蒙版、Alpha、保护像素及原生裁片重放。[统计结果](../local/processed/m12-study-01/review/summary.json)记录五组和合并组的数据。每次检查 26,385,195 个零权重或非全不透明像素，均未改变。合并组整图离线重放的解码 RGBA 完全一致。

跨图测试使用 DSC_2718。[直接套用加安全回退](../local/processed/m12-study-01/transfer/compare.jpg)将面部参数缩至 75% 并按步长取整，面部色度漂移 2.34。[半径 4 搜索](../local/processed/m12-study-01/transfer-search/compare.jpg)评估 75 个非皮肤候选，全部在指定范围内，非皮肤目标损失从 0.353 降至 0.205，独立重拟合后的面部色度漂移为 0.47。此损失与上表距离尺度不同。两者均通过数值检查，最终选择需看原图细节。

~~~powershell
& $py -B -m unittest discover -s tests
& $py -B src/scripts/review_m12.py --input 'local/inputs/DSC_2709.png' --m1 'local/processed/ref5-1797771767901' --m11 'local/processed/m11-study-01' --study $base --out "$job/review"
~~~

当前 34 项测试通过。M1.2 是本地命令行调色阶段，不会推断原摄影师真实滑杆、重建场景光源或自动训练个人偏好。
