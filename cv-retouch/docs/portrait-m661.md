# M6.6.1 小脸阴影自适应提亮（试验）

[英文开发提示词](../prompts/portrait_m661.md) · [算法](../examples/recovery_m661.py) · [试修](../examples/batch_m661.py) · [独立对照检查](../examples/compare_m661.py) · [测试](../tests/test_recovery_m661.py)

## 看图

从左到右为原片、M6.6 均衡档、M6.6.1 均衡档、两版差值放大 64 倍。前三格为原尺寸裁片，第四格只用于定位差异。变化集中在脸颊、鼻侧和明暗过渡处，正常观看时差别很轻。

- [photo10 的 2 号人物](../local/projects/20261227-M661-skin/work/crops/046-skin46.png) 有 424 个平坦区采样点。均衡档在这些点的绝对修正量之和从 311 升至 378，M6.5.1 同档为 427。保留率从 72.8% 升至 88.5%。该图没有满足下述高反差统计条件的点。
- [photo24 的右侧脸颊](../local/projects/20261227-M661-skin/work/crops/018-skin18.png) 有 564 个像素与 M6.6 均衡档不同，每个通道最多增加 2 级。
- [浅色头发旁的脸颊](../local/projects/20261227-M661-skin/work/crops/035-skin35.png) 的均衡档变化范围最大，共 593 个像素，每通道只增加 1 级。
- [全部均衡档裁片](../local/projects/20261227-M661-skin/work/crops/) 包含未修改的对照。完整候选仍放在各轮的 result/portrait_light.png、portrait_balanced.png 和 portrait_strong.png。

## 如何运行

在 cv-retouch 下执行。第一条试修命令复用已通过验收的 M6.6 工程。第二条从原片开始，经 DirectML 定位，逐版重建基线。示例中的人物编号只适用于该照片，其他照片可省略 --subject。每次新建工程，输出末行给出 comparison.json。

~~~powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -I -B -X utf8 examples/batch_m661.py --previous local/projects/20261227-M66-skin
& $py -I -B -X utf8 examples/batch_m661.py --input local/projects/20261226-M64-stability/inputs/photo10.jpg --subject 2
& $py -B -X utf8 -m unittest discover -s tests -v
~~~

沿用 [M6.6](portrait-m66.md) 的命令即可回到上一版。当前入口独立于工作台，未写入用户偏好、正式成片或人工标注。

## 调整依据

1. 从同一原片重算 M6.5.1 和 M6.6，取两者之间被边缘保护削弱的正向提亮量。最多补回 2.5 级连续值，禁止额外压暗或超过 M6.5.1。眼距 85 至 160 像素之间逐渐减小补偿，达到 160 像素时维持 M6.6。
2. 以原尺寸 3 × 3 邻域判断皮肤权重、亮度和色度变化。避开高光、疑点、发丝和妆面边界。只平滑新增提亮量，再按各点可补偿的上限裁切。算法依据像素反差判断，不能识别所有发丝和妆容。
3. 在三档取整后分别核对皮肤核心区的高频均方根幅度。上限取原片与 M6.6 同档的较大值。三档共同试用 100%、75%、50%、25% 增量，仍超限时整张保留 M6.6。此检查针对整片皮肤，无法排除每一处细微的局部纹理变化。
4. corrections.npz 中的 baseline_peak、protected_peak、recovery、peak 分别保存 M6.5.1、M6.6、实际补偿和最终计划。每轮 report.json 的 recovery 记录使用的系数、补偿像素数与最高提亮量。

## 2026-12-27 实测

[批量验收](../local/projects/20261227-M661-skin/work/evaluation.json) · [逐组对照](../local/projects/20261227-M661-skin/work/comparison.json) · [单图验证](../local/projects/20261227-M661-skin-02/work/comparison.json) · [回归日志](../local/projects/20261227-M661-skin/work/regression.log)

44 张原片自动选人，另有 4 次指定人物，合计 48 组。22 组生成 66 张候选，26 组继承原跳过原因。11 组有调整，8 组未通过额外提亮的纹理检查，另外 3 组眼距达到 160 像素。保护区无改动，方向、透明度、三档强度顺序、通道差和首组重放通过校验。photo10 指定人物的三档单图结果与批量输出逐像素相同。467 项单元测试通过。

眼距小于 100 像素的 14 组单独统计，其中 7 组有变化。平坦区沿用 M6.6 的测量口径，要求 3 × 3 邻域权重均大于 0.35、灰度极差不超过 5。分母为 M6.5.1 同档相对原片的绝对修正量之和。合并比例按像素累加，逐脸中位数让每张脸权重相同。

| 小脸档位 | 平坦区合并比例 M6.6 → M6.6.1 | 逐脸中位数 M6.6 → M6.6.1 | 单通道最多增加 |
|---|---:|---:|---:|
| 轻柔 | 91.4% → 94.0% | 91.3% → 95.8% | 1 级 |
| 均衡 | 92.2% → 94.6% | 91.8% → 96.3% | 2 级 |
| 加强 | 92.2% → 94.6% | 91.7% → 95.6% | 3 级 |

全批均衡档的平坦区合并比例从 94.0% 升至 94.3%。全批 3,343 个高反差采样点（邻域灰度极差至少 16）三档均与 M6.6 相同，其中小脸组只有 105 个。上述数据衡量修正量与范围，不能代表审美提升。样本沿用开发批次，仍缺独立新照片与人工评价。
