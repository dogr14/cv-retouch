# Python 局部调色

[调用示例](../examples/agent_grade.py) · [接口实现](../src/changzhao/grading.py) · [测试](../tests/test_sdk_grade.py) · [受限运行器](agent-runtime-m60.md)

使用项目虚拟环境。输入是 sRGB 的 RGB 或 RGBA 数组，支持 uint8、uint16。grade 返回独立数组，不修改输入、工作台图层或偏好。旧版 cz.apply 的参数和 1024 网格继续有效。

## 给一张照片打样

从 cv-retouch 目录运行以下 PowerShell 命令。示例沿用已有工程，其他照片请指定各自的工程和原片。

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$job = 'local/projects/20261224-DSC_2692-漫展'
& $py -I -B -X utf8 -m changzhao.run $job '调色对照' --input local/inputs/DSC_2692.png --script examples/agent_grade.py --args --gpu 'RTX 2060'
```

脚本在新一轮的 result 下输出 grades.jpg 和 grades.json。三种候选分别从原片计算。审片图是缩略图，报告来自全尺寸数组。原片方向不便审阅时，在 --args 后加 --rotate 90，分析和审片图将逆时针旋转 90 度，导出方向不变。

- 指定 --gpu 后，示例使用模型对脸和身体皮肤的概率降低调色强度，最多减弱 65%。这只是一种近似保护，可能漏选或误选。省略 --gpu 时不启用分割。
- 加 --strength 0.7 可减弱整组处理。加 --export celadon 才另存该方案的全尺寸 PNG。高位深输入加 --high-precision。
- 加 `--filters` 改为对照五款 [3D LUT 滤镜](open-filters.md)。在示例中银盐会跳过肤色保护，避免近黑白画面局部残留彩色。可用 `--filters --export almond` 单独导出杏色。
- --replay 会保留调用参数，预设来自当前版本 SDK。需要固定配方时保存 grades.json、脚本和蒙版，并保留相同引擎环境。

## 编写配方

有参考照片时可用 [cz.match](sdk-match.md) 估计曲线、色彩平衡、饱和度和滤镜，得到可直接传给 grade 的字典。

```python
import changzhao as cz

photo = cz.load("photo.jpg")
recipe = cz.looks()["celadon"]
recipe["warmth"] = -3
candidate, stats = cz.grade(photo, **recipe, strength=.75, report=True)
cz.save(cz.compare(photo, candidate), "compare.png")
print(stats)
```

cz.looks() 每次返回可编辑的新字典。natural 轻提中间调，celadon 加入冷青阴影，amber 让亮部偏暖。可直接将字典保存为 JSON。这些是试调起点，不会写入用户偏好。

| 参数 | 使用方法 |
|---|---|
| ev | −3 至 3 档，线性光下的曝光增益。与 cz.apply 中按步数输入的 exposure 单位不同 |
| warmth、tint | −100 至 100，正值分别偏暖、偏洋红 |
| contrast、shadows、highlights、saturation | −100 至 100，正值增加对比、提暗部、提亮部或提高饱和度 |
| lut | `cz.filters()` 中的名称或本地 sRGB 3D .cube 文件路径。基础调色和 steps 之后执行 |
| lut_strength、lut_sha256 | 前者只调滤镜，0–1，默认 1。后者可锁定滤镜内容。使用 `**cz.filters()[name]` 同时传入推荐起始强度与文件摘要 |
| weights、protect | 原尺寸 H×W 权重或保护图，允许布尔、0–255 的 uint8、0–1 的浮点数。其他尺寸先用 cz.mask(weights, like=photo) 显式转换 |
| strength | 0–1，最后按 strength × weights × (1 − protect) 混合一次。权重默认 1，保护默认 0。半透明和透明像素不参与 |
| headroom | 默认开启。基础调整超过通道剩余空间的一半后渐进减弱，最终为新增的纯黑或满值通道留一级余量。关闭后允许到达端点 |
| report | True 时附带选中像素数、实际变化数、新增黑白端点像素数、两者并集和最大通道变化。统计针对量化后的输出，无法判断中间步骤是否已损失细节 |

## 分区与颜色范围

```python
# 仅调整阴影与偏青色范围。skin 为调用方提供的原尺寸保护图。
graded = cz.grade(photo, protect=skin, steps=[
    {"op": "color_balance", "shadows": [-4, 1, 5],
     "luma": {"high": 100, "feather": 32}},
    {"op": "hsl", "center": 180, "width": 25, "falloff": 20,
     "saturation": 5, "opacity": .6},
])
```

基础调整在线性光下执行，再按顺序应用 1–12 个进阶步骤。省略 steps 可跳过进阶步骤。每步的亮度范围始终参考输入图。见 [color/2 参数](agent-color-m26.md) 或 cz.describe("grade")["steps"]。传入旧配方时只使用步骤列表，并显式重建选区和保护图。grade 不会自动解析工作台的选区 ID、scope 或 limits。

需要广色域、正式图层或导出打样时使用[工作台流程](working-color-m45.md)。
