# 给人像添加开源滤镜

[英文开发提示词](../prompts/open_filters.md) · [调色参数](sdk-grade.md) · [对照脚本](../examples/agent_grade.py) · [滤镜实现](../src/changzhao/_cube.py) · [测试](../tests/test_sdk_filters.py)

在独立 Python 工程里，Agent 可以直接使用滤镜名或数据文件。沿用原有的 `cz.grade()`、原尺寸蒙版和报告。工作台的调色面板、`cz.apply()` 和 `cz.looks()` 保持原样。

## 选一款试调

如果已有参考图，用 [cz.match](sdk-match.md) 比较无滤镜配方与内置滤镜，可以自动估计滤镜强度并配合曲线微调。

```python
import changzhao as cz

print(cz.describe("grade")["filters"])
photo = cz.load("portrait.jpg")
recipe = cz.filters()["almond"]
recipe["lut_strength"] = 0.75
candidate, stats = cz.grade(photo, **recipe, ev=0.1, report=True)
cz.save(cz.compare(photo, candidate), "compare.png")
```

| 配方名 | 中文 | 起始强度 | 适合先看什么 |
| --- | --- | ---: | --- |
| `almond` | 杏色 | 100% | 自然人像，观察面颊暖色和明暗过渡 |
| `voile` | 轻纱 | 90% | 浅色服装、柔光，检查白衣和高光层次 |
| `splice` | 放映 | 85% | 想加深反差时，检查黑发与暗背景是否连成一片 |
| `sodium` | 夜灯 | 95% | 夜景或冷暖混光，检查蓝发与肤色分离程度。日景可先降至 60% |
| `argent` | 银盐 | 100% | 近黑白人像。减弱强度或局部保护会保留原图颜色 |

这些强度是本项目的试调起点。`cz.filters()` 每次返回可编辑、可保存为 JSON 的新配方，包含文件摘要。直接传 `lut="splice"` 使用 100% 滤镜，传 `**cz.filters()["splice"]` 使用表中的 85%。调节局部颜色时仍可指定 `weights` 和 `protect`。SDK 始终尊重调用者的蒙版。

### 用受限运行器生成对照

在 cv-retouch 中使用已有工程。按照片调整输入路径与旋转角度。可省略 GPU 参数跳过皮肤分割。

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$job = 'local/projects/20261224-场照43-测试'
& $py -I -B -X utf8 -m changzhao.run $job '开源滤镜打样' --input "$job/work/grade-input-43.jpg" --script examples/agent_grade.py --args --filters --gpu 'RTX 2060' --rotate 90
```

每个候选都从同一张原图独立计算。默认仅写入本轮的 `result/grades.jpg` 与 `result/grades.json`。标题显示滤镜强度乘以全局强度，肤色保护区域的实际强度会更低。示例对四款彩色滤镜最多减弱 65% 的皮肤区域效果，银盐跳过这一步。可在末尾追加 `--export sodium` 另存所选滤镜的全尺寸 PNG。

## 添加自己的 .cube

将授权明确的 sRGB → sRGB 3D LUT 放在本地，直接传文件路径即可。受限运行器以本轮 result 为工作目录，建议使用绝对路径。无需在源码注册、安装插件或启动网络服务。

```python
from pathlib import Path
import json

lut = Path(r"E:\Photos\LUTs\portrait.cube")
out, stats = cz.grade(photo, lut=lut, lut_strength=.6, report=True)
with Path("filter.json").open("x", encoding="utf8") as f:
    json.dump(stats["filter"], f, indent=2, ensure_ascii=False)

saved = json.loads(Path("filter.json").read_text(encoding="utf8"))
again = cz.grade(photo, **saved)
```

`stats["filter"]` 只包含滤镜名称或绝对路径、强度和原始 .cube 字节的 SHA-256。重放配方会校验摘要，文件内容改变则报错。移动外部文件后可更新路径并保留摘要。请一并保留文件、原图、其他调色参数、选区、保护图和相同版本的环境。`--replay` 会重跑原任务脚本，动态查询的配方仍来自当前 SDK。要跨版本固定滤镜，请从已保存的 JSON 读取配方。

### 处理顺序与限制

1. sRGB 的 uint8 或 uint16 RGB(A) 输入先做线性光基础调色，再执行可选的 `steps`。
2. 在编码后的 sRGB 上按红通道变化最快的 .cube 顺序做四面体插值。输入限制在文件声明的取值域内，插值结果限制在 0–1。用 `lut_strength` 在此结果与滤镜前的颜色之间混合。0 会保留先前的调色，仍检查文件。
3. 整体结果与原图按 `strength × weights × (1 − protect)` 混合一次，最后才量化到原位深。透明和半透明像素不变。默认 `headroom` 避免新增纯黑或满值通道，无法恢复源图已丢失的层次。

接受 UTF-8 文本，最大 32 MiB，每边 2–65 点，必须恰有 N³ 行有效 RGB 数据。支持 TITLE、# 注释、DOMAIN_MIN 和 DOMAIN_MAX，或单独使用 LUT_3D_INPUT_RANGE。拒绝 1D、混合表、非有限数及未知指令。文件头无法可靠识别色彩空间，请根据作者说明选择。Log、HDR、Display P3 等输入需先用对应工作流处理。此处没有模拟相机成像、胶片颗粒或镜头效果。

## GitHub 选型记录

| 候选与授权 | 数据与依赖 | 判断 |
| --- | --- | --- |
| [t0saki / LUMIX Original Looks](https://github.com/t0saki/lumix-original-looks/tree/708f98d97a26b123128480050c2a1459c8a58cca) · [MIT](https://github.com/t0saki/lumix-original-looks/blob/708f98d97a26b123128480050c2a1459c8a58cca/LICENSE) | [Latent](https://github.com/t0saki/lumix-original-looks/tree/708f98d97a26b123128480050c2a1459c8a58cca/latent) 明确标注 sRGB 输入输出，33³ 网格。作者明确许可使用 .cube | 选取五款。只携带数据和授权，直接使用现有 NumPy。相机 Standard 风格与已处理的场照底色可能有差异 |
| [darkyboys / GTG Color Grading](https://github.com/darkyboys/gtg-color-grading/tree/62fe12d95099b6ce4b0e495e80a13b3f85e23017) · CC0 | 青橙、保暖色等 .cube，可直接读取数据。上游说明未明确 sRGB 输入条件 | 暂不内置，避免给已经调色的肖像套用未知变换 |
| [darkyboys / OpenLUTs](https://github.com/darkyboys/openluts/tree/b30533c4d292a66e0733b69981bde709cc3fda68) · CC0 | 包含创意 LUT 和多种 Log、线性光、Rec.709 等技术转换表 | 需要逐文件核对输入输出，不整包注册为摄影风格 |
| [homm / pillow-lut-tools](https://github.com/homm/pillow-lut-tools) · MIT | 通过 Pillow 读取及处理 LUT，也支持 Hald。算法库需要独立选择相应授权的滤镜素材 | 当前 NumPy 流程已经拥有原尺寸选区和 16 位 RGB，不增加转换路径和运行依赖 |

内置源文件来自 Zhengxiao Wu (t0saki) 的 [latent/luts](https://github.com/t0saki/lumix-original-looks/tree/708f98d97a26b123128480050c2a1459c8a58cca/latent/luts)。已按该提交的 Git 对象校验，使用无损 gzip 保存原始字节，五个文件和元数据合计约 2.8 MiB。版本、文件名和 SHA-256 见[本地清单](../config/luts/latent/manifest.json)。分发时保留[完整 MIT 许可](../config/luts/latent/LICENSE)。只在加载时于内存中解压。

## 验证记录

场照 43 以 2160 × 3840 全尺寸运行，预览逆时针旋转 90°。五款各处理 8,294,400 个像素，默认保护下均未新增黑白端点像素。在同一环境下重放，两轮 JPEG 与 JSON 分别逐字节一致。这些统计描述量化结果，不能代替对肤色、暗部和高光纹理的目视检查。

```powershell
& $py -I -B -X utf8 -m unittest discover -s tests -p 'test_sdk*.py'
```
