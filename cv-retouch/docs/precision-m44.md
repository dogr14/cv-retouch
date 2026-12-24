# M4.4 高精度精修与显影版本

> 本页记录 M4.4 的 sRGB 工作流程。当前版本可选择 Display P3、Adobe RGB (1998) 和 Rec. 2020 工作色域，详见 [M4.5 广色域精修](working-color-m45.md)。

## 使用方法

工作台重启后，在「导出成片」中先选格式，再选「成片位深」。建议保留一份全尺寸 16 位 TIFF 用于继续后期。JPEG 和 WebP 仍为 8 位。普通配方不指定成片位深时保持旧版输出。

| 格式 | 可选位深 | 说明 |
|---|---|---|
| PNG | 8、16 | RGB 或 RGBA，压缩级别 0–9 |
| TIFF | 8、16 | 无压缩、LZW、Deflate。保留直通 Alpha |
| PSD、PSB | 8、16 | 默认合成图，可选两个独立像素图层 |
| AVIF | 8、10 | 支持有损或无损。10 位为 SDR，不生成 HDR |
| JPEG、WebP | 8 | 沿用原有成片选项 |

**选择分层时请注意隐私。** 勾选「含未精修原图层」后，文件包含隐藏的 Original 和可见的 Retouched。Original 是经方向校正、显影、色彩转换和输出缩放的未精修画面。隐藏图层能被接收方打开。两层均为像素图层。工作台的单个调整步骤、蒙版和参数仍通过工程包保存，不会转为 Photoshop 调整图层。重新导入 PSD/PSB 仅使用合成图。

**10 位及无损 AVIF** 仅写 ICC，不写 EXIF、XMP 或 DPI。无损模式使用 4:4:4、质量 100 和恒等矩阵，逐样本验证所选位深的结果。从 16 位到 10 位会先量化到 0–1023。全不透明的 Alpha 可能由编码器省略。

## 精度边界

- 选择 16 位或 10 位触发全尺寸 16 位工作帧。工作台从原片或显影参考帧读取像素，使用冻结的定位和蒙版重算基础肤质、面部细节和局部图层。分频、调色、局部混合与液化在原生采样或浮点值上运算，写回 16 位。模型感知、交互预览、选区和保护权重仍沿用现有 8 位接口。
- 工作色彩空间是 sRGB。16 位 ICC 转换使用 LittleCMS 的原生采样接口。导出支持 sRGB、原片 RGB ICC、配置目录内的 ICC 及本机生成的 Display P3、Adobe RGB (1998) 兼容配置和 Rec. 2020。广色域配置用于输出转换，无法恢复在进入工作空间前已经丢失的颜色。8 位原片可以通过 16 位处理减少中间量化损失，不能还原此前丢失的原始色阶。
- 高位深任务同时产出 `retouched16.png` 全尺寸 sRGB 母版、`retouched.png` 8 位兼容图和指定成片。成片从 16 位母版进行 ICC 转换和缩放，透明缩放使用预乘 Alpha。禁止把现有 8 位成片直接升位交付。无损格式回读比较所有颜色样本及 Alpha。母版、成片、配方等摘要见 `export.json`。
- 高精度配方记录 `working_depth=16`，重放会重新生成母版。查看 16 位结果应使用支持高位深的读取工具，普通浏览器和 Pillow 默认打开 RGB16 PNG 时可能只展示 8 位。
- 单张导入限 256 MiB 和 6000 万像素。分层文件、无压缩 TIFF 和母版可能大于导入上限。PSD 最长边 30000，更长请选 PSB。高精度输出会增加内存和磁盘占用，建议逐张处理。

## RAW 重新显影

打开 RAW 后选择「重新显影」，从现有参数继续调整。新增黑色色阶、白色色阶和自然饱和度。确认「创建显影版本」后会保留当前照片，写入独立的原片副本和显影边车，重算基础层、细节和蒙版。原版本图层、记录和已导出成片保留在原版本内。取消或参数不变不会发布新版本。每个版本可独立导出工程包、移入回收站和恢复，便于分别审片。每个副本会消耗一份原片的磁盘空间。

原片身份仍按文件字节计算。首次导入沿用旧照片 ID，新显影版本使用原片摘要与显影摘要派生专属 ID。导出工程包时每包只包含选中的一个显影版本及其精细版。新参数使用 develop v2。v1 边车原样重放，不改写旧文件。RAW 支持取决于 LibRaw 和具体相机。旧版工作台无法识别 v2 边车和独立显影版本。

## CLI 和 Agent

项目根目录为 cv-retouch。虚拟环境中新增固定版本 imagecodecs 2026.11.11 和 tifffile 2026.12.12，均已核对 Windows Python 3.12 可用的 wheel 和 BSD-3-Clause 许可。以下示例中的输出目录需要使用新名称。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -m pip install -r requirements.txt
& $py -B src/scripts/retouch.py export --input sample.tif --recipe recipe.json --out delivery --export-spec config/export_16bit_tiff.json
& $py -B src/scripts/studio.py --input sample.tif --recipe studio-recipe.json --stage full --out studio-delivery --export-spec config/export_16bit_tiff.json
& $py -B src/scripts/local_agent.py pipeline --id $id --revision $revision --export-spec config/export_16bit_tiff.json
```

`GET /api/registry` 中的 `io.formats` 返回各格式可选 depths。沿用 `/api/pipeline` 和 `/api/export` 的 spec 字段。原片重新显影时向 `POST /api/develop/reopen` 发送当前照片的 id，再以返回的 draft 和 develop 调用现有预览、提交或取消接口。只接受已登记照片，不接受原片路径。

```json
{"version":1,"format":"avif","bit_depth":10,"options":{"quality":100,"subsampling":"4:4:4","lossless":true},"metadata":{"exif":"none"}}
```

## 验证

```powershell
& $py -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
& $py -B -X utf8 tests/check_develop.py
& $py -B -X utf8 tests/check_media_io.py
```

[精度单元测试](../tests/test_precision.py)包含 65536 级梯度、低位差异、局部操作、ICC、透明缩放、CLI 和工作帧重放。后两项集成检查依赖本机 DSC_2692、既有冻结配方、推理环境及 Edge / playwright-core，使用隔离的临时工程。可选的 [独立图层回读](../tests/check_layered.py) 需要 psd-tools 1.28.0 和 attrs 26.1.0，仅用于测试，不参与工作台加载。

本机一次长边 1800 的合成 Bayer DNG 测试中，16 位 TIFF 全尺寸重算和编码约 1.36 秒，重放约 0.95 秒，绿色通道有 43754 个不同采样值。母版、TIFF 及同配方重放结果逐样本一致。另用 psd-tools 验证 PSD 和 PSB 的 8/16 位 RGB、RGBA 共 8 种组合，检查两个图层的名称、可见性、颜色和透明度。尚未在 Photoshop 实机验证，也未做多机型真实 RAW 色准验收。
