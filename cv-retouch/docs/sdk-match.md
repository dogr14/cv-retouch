# 用参考图生成可重放的调色配方

[英文开发提示词](../prompts/reference_match.md) · [示例](../examples/agent_match.py) · [匹配实现](../src/changzhao/matching.py) · [测试](../tests/test_sdk_match.py) · [调色与蒙版](sdk-grade.md)

`cz.match()` 用一张原图和一张指定参考图估计颜色分布，返回可直接传给 `cz.grade()` 的普通字典。在本机离线运行，无需训练或下载模型。单独使用这个函数不会写文件、偏好或工作台记录。多图共识、绑定分割区域的旧预设及指定搜索半径见 [M1.2](style-m12.md)。

## 两张图，三步试调

```python
import json
import changzhao as cz

photo = cz.load("photo.jpg")
reference = cz.load("reference.jpg")
recipe, fit = cz.match(photo, reference, report=True)
print(fit["warnings"], fit["distance_before"], fit["distance_after"])
candidate = cz.grade(photo, **recipe, strength=.8)
cz.save(cz.compare(photo, candidate), "compare.png")

with open("recipe.json", "x", encoding="utf8") as f:
    json.dump(dict(recipe, strength=.8), f, indent=2)
```

在同一环境下，读取保存的配方即可复用。滤镜项包含 SHA-256，文件改变会触发校验。原图与参考图可以尺寸不同，可混用 sRGB 的 uint8 和 uint16 RGB(A)。高位深输入要用 `cz.load(path, high_precision=True)`。透明、半透明像素不参与匹配或渲染。

```python
with open("recipe.json", encoding="utf8") as f:
    saved = json.load(f)
again = cz.grade(photo, **saved)
```

## 局部匹配与保护

分析用的选区决定从哪里估计颜色，渲染用的选区决定改哪些像素。两种用途由调用者分别指定。蒙版是一张与对应图像同尺寸的 H×W 数组，支持布尔、0–255 的 uint8 或 0–1 的浮点权重。参考图的选区应独立建立。不要把原图的皮肤坐标带到另一张照片。

```python
# selection、skin 对应原图，reference_region 对应参考图
recipe, info = cz.match(photo, reference, weights=selection,
                        protect=skin, reference_weights=reference_region,
                        use_filters=False, report=True)
candidate = cz.grade(photo, weights=selection, protect=skin, **recipe)
```

- `weights × (1 − protect)` 决定原图采样权重。参考图默认使用全部不透明像素。没有可用像素时会报错。
- `use_filters=False` 将搜索限制在曲线、色彩平衡和饱和度。默认也会尝试[内置滤镜](open-filters.md)。如不需要进一步调整，返回空配方 `{}`。
- 保存选区和保护图时另存为无损文件，在同一张原片上渲染时重新传入。配方中不包含蒙版或参考图。新照片需要重新评估肤色保护。

## 受限运行示例

在 cv-retouch 下指定已有工程、原片和参考文件。下面的参考图路径需替换为选定文件的实际位置。

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$job = 'local/projects/20261224-场照43-测试'
$source = "$job/work/grade-input-43.jpg"
$ref = (Resolve-Path -LiteralPath 'E:\Photos\reference.jpg').Path
$pin = (Get-FileHash -LiteralPath $ref -Algorithm SHA256).Hash.ToLowerInvariant()
& $py -I -B -X utf8 -m changzhao.run $job '参考调色' --input $source --script examples/agent_match.py --args --reference $ref --reference-sha256 $pin --rotate 90 --gpu 'RTX 2060'
```

每轮在 result 下保存 `match.jpg`、`recipe.json` 和 `match.json`。示例会重读配方并验证全尺寸输出逐像素一致。`--gpu` 使用指定 GPU 分割原片的脸部和身体皮肤，保存 `protect.png`。高置信区域完全锁定，边缘渐变。分割有误选和漏选的可能，省略该参数即可不用模型。

`--rotate 90` 只对原图的分割和审阅方向生效，外部参考图按加载方向显示。`--no-filters` 只拟合基础配方。`--high-precision` 以 16 位加载两张图。需要全尺寸结果时追加 `--export` 生成 match.png。正式保留另走[工程流程](agent-runtime-m60.md)。

`--replay` 会重新拟合，建议给外部参考图提供摘要。要复用已选结果，直接读取 recipe.json 和对应的保护图。后者可用 `np.array(Image.open("protect.png"))` 作为 `cz.grade` 的 protect 参数。更换原图后重新生成保护图。

## 匹配依据与限制

1. 每图最多抽样 8192 次。按累计权重分层，使用固定的随机种子。报告的 samples 为抽中的不同像素数。复用 M1.2 对低色度阴影和高光偏色的判断，另比较 Lab 明度、色度分位数和整体颜色中位数。
2. 原图是默认候选。曲线端点固定，中间三点最多偏移 18 级，饱和度最多调整 24，色彩平衡每个红蓝偏移最多 8。根据参考图色度筛选近黑白银盐。对最接近的两款滤镜各尝试最多两个起始强度，分别微调滤镜和曲线。接近时倾向较小调整。
3. `distance_before` 和 `distance_after` 是相对同一参考的分项绝对误差按尺度归一后的均值，越低越接近参考分布。比较时使用全配方强度，未做最后的局部混合。不同照片、选区和特征组合间不能直接横比。分数衡量颜色分布，审美取舍仍须看图。
4. 当服装、背景面积、人物位置和光源差异很大时，算法可能把内容差异当成风格。优先选择相近的参考，或分别指定可比较区域。全局统计不能唯一反推原有滤镜、空间光照和局部修饰。

| warnings 中的标志 | 建议 |
|---|---|
| few_samples | 少于 32 个不同样本，自动跳过滤镜与色彩平衡。建议扩大取样范围 |
| narrow_tonal_range | 明暗跨度小，检查曲线在未取样区域的影响 |
| limited_neutral_evidence | 缺乏可比较的低色度样本，相应明暗区的偏色不参与判断 |
| large_lightness_difference | 明度中位数相差超过 20 L*，先检查曝光或换更接近的参考 |
| partial_monochrome | 银盐搭配局部混合可能留下彩色区域，检查肤色和边缘 |

## 已知参考的实测

```powershell
& $py -I -B -X utf8 -m changzhao.run $job '参考调色验证' --input $source --script examples/agent_match.py --args --demo --gpu 'RTX 2060' --rotate 90
```

用 2160 × 3840 的场照 43 生成测试参考图，应用 85% 夜灯和一条提亮曲线。匹配器只读取两张图及对应的采样蒙版，选出 75% 夜灯、曲线、饱和度和色彩平衡。两图对齐，因此可以额外计算全图 RGB 通道平均绝对误差。8 位下由 6.22 降至 1.10，205,796 个完全锁定像素全部保持原值，新增黑白端点像素数为 0。两轮独立执行的预览、配方、保护图和报告分别逐字节相同。

该实测验证同图调色恢复。不同尺寸和构图的流程使用合成测试图验证，独立实拍作品之间的迁移效果还需要结合具体原片和参考图复核。
