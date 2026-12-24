# M1.1 · 分区调色与肤色保护

[入口](../README.md) · [命令](../src/scripts/style_m11.py) · [参数与拟合](../src/scripts/region_grade.py) · [测试](../tests/test_region_grade.py) · [M1 全局版](style-learning-v02/README.md)

M1.1 在 Windows 本地运行。MediaPipe 负责语义标签，RTMPose 提供目标人物面部关键点，两者使用 DirectML。CPU 执行分区 HSL、冷暖、暗部和亮部调整。没有引入生成式模型或新依赖。已有 M1 配方仍使用 style.py，M1.1 另存 profile.json，不能直接交给 Studio v0.3。

## 一次拟合

在 cv-retouch 下使用 PowerShell。示例取第一次五图实验已转正的第 2 张人物裁片。换成其它照片时可省略 --baseline。使用直立、目标人物清楚的参考图，姿态或布光越接近越适合比较。支持 8 位 RGB JPEG、RGB/RGBA PNG。

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$src = 'local/inputs/DSC_2709.png'
$old = 'local/processed/ref5-1797771767901'
$new = 'local/processed/region-' + [guid]::NewGuid().ToString('N')
& $py -B src/scripts/style_m11.py registry
& $py -B src/scripts/style_m11.py fit --input $src --reference "$old/subject2.png" --baseline "$old/fit2/direct.settings.json" --name '冷灰红衣' --out "$new/fit" --full
if ($LASTEXITCODE) { throw 'fit failed' }
```

默认启用 face_skin、body_skin、hair、clothes。使用 `--regions face_skin clothes` 只动指定区域。背景 background 和饰品 accessories 需要明确选择。未选择的类别保持原始像素，原图中被误分类的部分仍可能受到影响。基线只用于同样本评估和显示，不参与拟合。

看 compare.jpg 的原图、可选 M1 基线和 M1.1。查看 report.json 的 warnings、guards_failed、metrics 与 full_written。pending_review 表示通过数值门槛，尚无人确认。rejected 只保留诊断预览和配方，即使使用 --full 也不会输出 retouched.png。ok 表示命令成功，不代表通过审片。

## 换图、调参和本图重放

```powershell
# 重新分割另一张图，只迁移调色参数
& $py -B src/scripts/style_m11.py apply --input 'local/inputs/DSC_2718.png' --profile "$new/fit/profile.json" --out "$new/another"
# 原图复现，复用已冻结的权重和标签，无需模型推理
& $py -B src/scripts/style_m11.py replay --input $src --recipe "$new/fit/recipe.json" --out "$new/replay" --full
```

Agent 调参可在 apply 增加 `--edits patches.json`。提交的是绝对值，只允许覆盖已拟合区域内的字段。输出到新目录。示例：

```json
{
  "face_skin": {"lightness": 1, "saturation": -2},
  "clothes": {"hue": -3, "shadows": 4, "highlights": -2}
}
```

| 参数 | 非皮肤区范围 | 皮肤区范围 | 步长 |
|---|---:|---:|---:|
| hue 色相角度 | ±10 | 锁定为 0 | 1 |
| saturation 饱和度相对百分比 | ±24 | ±10 | 2 |
| lightness HSL 亮度百分点 | ±10 | ±4 | 1 |
| shadows、highlights 暗部与亮部权重 | ±12 | ±4 | 2 |
| warmth 红蓝反向偏移 | ±12 | ±4 | 1 |

三项明暗控制均在黑白端衰减，实际明度变化不等同于滑杆值。profile.json 为可迁移参数。原图重放需保留 recipe.json、labels.png、weight.png，依赖哈希或原片哈希不符会拒绝。fit-trials.json 记录优化候选，events.jsonl 和 retouch.ipynb 记录七步快照，尚不包含用户偏好投票。

默认 apply 严格按原值执行。加 --adapt 可对未通过抽样门槛的区域按 1/8 的比例递减参数，再按各自步长取整。选取第一组通过约束的结果，必要时退至零。通过的区域不动。调整记录保存在 report.json 的 adaptation 字段，仍须通过全图剪切检查。该模式可能削弱指定参数，包括 --edits 的赋值，不会修改原预设。

## 设计依据

- **先分区。** M1 即使将脸列入评分，全局曲线仍改变全图。M1.1 单独使用同类语义区的明度分位数与色度。对差异过大的布光减权，降低将黑发直接迁到银发的风险。色相匹配仅用于主色集中且相近的有色物体。未匹配时保留原色相角控制，冷暖仍可微调。
- **限制皮肤变化。** 不匹配另一人物的绝对色相。肤色只拟合部分明度、色度和黄蓝变化。饱和妆面降低混合量，关键点凸包避开眉、眼、鼻孔、唇部。目标关键点不可信时锁住 face_skin。参考皮肤 L50 低于 38 或 L90−L10 超过 60 时，该皮肤区目标退回原片并报警。只对该区域生效。
- **搜索边界。** M1 旧搜索中步长为 1 的维度单方向最多累计 2×(4+2+1+1)=16，而部分声明范围更大。M1.1 先试每个启用轴的边界、半程与零点，再围绕胜者细搜。每一区域以不改为起点，统计误差加上参数幅度惩罚。不能保证全局最优。
- **质量检查。** 比较同一冻结区域的 L* 中位数与 a*、b* 中位数组成的向量。皮肤明度绝对偏移超过 3.5 或色度向量位移超过 3 时拒绝。分区采样或全图可见像素黑白剪切增加超过 1 个百分点也拒绝。所有数字是工程阈值，未由个人偏好标定。
- **边界与精度。** 256² 语义标签扩展到 1024² 作为权重计算网格，按类别内侧距离做羽化。原生像素坐标取样，透明和半透明像素保持原样。每个区域至少要有 64 个有效样本。细发、遮挡、透明边缘和多人照仍要目视检查。缺失区域跳过，不以全图替代。该阶段不磨皮、不改变轮廓，也不进行局部光源重建。

## 回归检查

静态修图测试 27 项通过。第 02 组跨图套用到 DSC_2718 时，固定参数触发面部偏移和衣服剪切约束，未输出全尺寸成片。加 --adapt 后，面部按 75%、衣服按 87.5% 缩放并按步长取整，其他区域保持不变。面部中位明度变化从 −3.62 变为 −2.68，数值检查通过，人工审片待确认。

本地实验目录为 local/processed/m11-study-01，复用上次 ref5-1797771767901 的 subject1–5.png 及各自的 M1 基线，目标为 DSC_2709，5504 × 8256 RGBA。见 [全图对照](../local/processed/m11-study-01/review/overview.png)、[面部对照](../local/processed/m11-study-01/review/faces.png)、[测量结果](../local/processed/m11-study-01/review/summary.json)。这些本地结果不在 Git 中分发。

| 参考 | 面部 L* 中位数变化 M1 → M1.1 | 旧参考统计距离 M1 → M1.1 |
|---|---:|---:|
| 01 | −0.39 → −0.72 | 0.59 → 1.29 |
| 02 | −15.73 → −2.05 | 2.37 → 5.13 |
| 03 | +1.38 → +1.24 | 2.32 → 3.03 |
| 04 | −1.80 → 0.00 | 3.94 → 4.52 |
| 05 | −15.89 → −2.75 | 2.52 → 4.95 |

面部数值在同一组扣除保护区后的采样位置比较。五组的面部 a*、b* 中位数向量平均偏移为 7.58 → 1.13。旧参考距离在五组上都增大，当前风格迁移较保守。第 04 组因皮肤亮度不可靠，面部与身体均保留原色。五组均已核对 Alpha、保护像素及重放裁片，02 整图重放与首次结果的解码 RGBA 完全一致。该单人案例不足以证明普遍效果。

```powershell
& $py -B -m unittest discover -s tests -v
```

[五组复核脚本](../src/scripts/review_m11.py) 依赖原 M1 对应目录和按原顺序拟合的 M1.1 全尺寸结果，逐项核对来源、蒙版、保护像素、原生裁片和旧版统计距离。旧距离衡量对全局及面部参考分布的直接匹配程度，和新算法的保守目标并不相同。两者都不能替代人工审美判断。
