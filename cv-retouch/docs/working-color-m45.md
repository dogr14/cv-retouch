# M4.5 广色域精修与高精度调色

> 后续版本支持在导出前对比母版与实际编码成片，参见 [M4.6 导出前打样](delivery-proof-m46.md)。

## 工作台使用

重启工作台，打开照片，选择「导出成片」。选择支持高位深的预设，成片位深设为 16 位或 AVIF 10 位，再指定「工作色域」。输出 ICC 默认跟随工作色域，也可以独立选择。两个配置不同时可设置转换意图和黑点补偿，默认采用相对色度并开启黑点补偿。

| 目的 | 工作色域 | 输出 ICC | 建议格式 |
|---|---|---|---|
| 延续旧配方的色彩表现 | sRGB | sRGB | 16 位 TIFF 或 PNG |
| 保留 Display P3 原片的颜色 | Display P3 | Display P3 | 16 位 TIFF 或 PNG |
| 同时保存 P3 母版并交付 sRGB | Display P3 | sRGB | 16 位 TIFF 或 PNG |
| 交接给使用 Adobe RGB 的修图师 | Adobe RGB (1998) | Adobe RGB (1998) | 16 位 TIFF、PSD 或 PSB |
| 使用更宽的 SDR 工作色域 | Rec. 2020 | Rec. 2020 | 16 位 TIFF 或 10 位 AVIF |

8 位导出继续使用旧流程。10 位 AVIF 使用 16 位工作帧，编码前量化到 10 位。所有工作色域均为 SDR。需要隐藏未精修原图层时请阅读 [M4.4 的分层和隐私说明](precision-m44.md)。该图层中的原片可被接收方查看。

工作台和模型仍使用 sRGB 预览。选择广色域后，肤色、局部调整和显影结果可能与交互预览有差异。应在支持 ICC 的软件中复核母版和成片。选择更宽的工作色域无法补回原片已经丢失的颜色或色阶。

## 交付与检查

- `retouched16.png` 是全尺寸 16 位母版，内嵌工作色域 ICC。
- `retouched.png` 是母版经 ICC 转换得到的 8 位 sRGB 兼容图。对比图、面部细节和审片图也使用 sRGB。
- 指定成片从母版按输出 ICC 转换、缩放和编码。同一 ICC 下保留原生采样。选择分层时，隐藏 Original 和可见 Retouched 采用相同的工作色域、输出 ICC 和尺寸。
- `recipe.json` 记录 16 位工作位深，广色域配方还会记录 `working_profile`。重放读取原片和原有显影边车。指定新的工作色域可从原片重算。旧配方缺省为 sRGB，旧版本软件不适合重放新广色域配方。
- `export.json` 包含工作色域、工作与输出 ICC 的 SHA-256、导出规格、成片摘要和 `gamut` 抽样统计。导出前会检查母版实际 ICC，配置不符时会停止发布。

### 如何看懂抽样统计

系统在母版上按规则网格取样，最多 512 × 512 点，排除完全透明的点。分别执行「工作色域 → sRGB → 工作色域」和「工作色域 → 输出 ICC → 工作色域」。若任一通道往返偏差超过 257 个 16 位码值，即大于一个 8 位色阶，就计为变化点。

| 字段 | 说明 |
|---|---|
| `samples` | 参与比较的可见样本数 |
| `srgb_changed` | sRGB 往返后超过阈值的样本数 |
| `output_changed` | 按所选意图和黑点补偿进行输出 ICC 往返后超过阈值的样本数。无法执行反向转换时为 null |
| `threshold` | 16 位通道阈值，当前固定为 257 |

这项检查帮助判断色域转换的影响。它不计缩放、编码和显示器造成的偏差，不能代替 ΔE 色差测量、显示器校准和印刷打样。零变化仅表示所取样本在此阈值内。

## 调色与兼容性

- 支持 sRGB、Display P3、Adobe RGB (1998) 兼容配置和 Rec. 2020。自定义 RGB ICC 和 `original` 只用于输出。相机 RAW 通过 LibRaw 直接解码到所选线性 RGB 空间，再按工作空间的传递函数编码。广色域显影按需执行，保留已有 sRGB 显影缓存和版本标识。
- 带 ICC 的输入从原始采样直接转换到工作色域。没有 ICC 的彩色输入按 sRGB 解释，灰度输入按 Gamma 2.2 解释。透明度不参与 ICC 转换。
- 全局和部位调色、广色域局部曝光与饱和度使用对应的线性 RGB 和亮度系数。曲线、HSL 和颜色图层以工作色域的编码 RGB 为基准，沿用 0–255 参数范围。预览与工作色域不同会影响颜色选区和亮度蒙版的结果。
- 既有 M1.4 人像配方在 sRGB 中校准。广色域重放将 16 位 sRGB 调整前后的颜色分别投影回工作色域，只把两者之差叠加到原生工作帧。受保护区域保留原值。肤色检查继续使用 sRGB 转 Lab 的采样结果，剪切检查使用原生工作帧。
- 16 位工作帧与肤色校准中间图会占用额外内存。建议逐张导出，RAW 分层成片还需要单独读取未精修图层。

## CLI 和 Agent

从 `cv-retouch` 目录使用 [Display P3 的 16 位 TIFF 规格](../config/export_p3_tiff.json)。示例中的输入和配方需指向同一张照片，输出目录使用新名称。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -B src/scripts/retouch.py export --input sample.tif --recipe recipe.json --out delivery-p3 --export-spec config/export_p3_tiff.json
& $py -B src/scripts/studio.py --input sample.tif --recipe studio-recipe.json --stage full --out studio-p3 --export-spec config/export_p3_tiff.json
& $py -B src/scripts/local_agent.py pipeline --id $id --revision $revision --export-spec config/export_p3_tiff.json
```

`GET /api/registry` 中的 `io.working_profiles`、`io.profiles` 和 `io.intents` 分别给出工作色域、输出 ICC 和转换意图。通过 `/api/pipeline` 或 `/api/export` 的 `spec` 传入规格。只在 10 位或 16 位成片上指定 `color.working_profile`。省略时沿用配方的工作色域。输出 `color.profile` 省略时为 sRGB。

```json
{
  "version": 1,
  "format": "png",
  "bit_depth": 16,
  "color": {
    "working_profile": "Display P3",
    "profile": "sRGB",
    "intent": "relative",
    "bpc": true
  }
}
```

## 验证记录

[广色域测试](../tests/test_working_color.py) 使用原生 16 位 Display P3 红色梯度。红通道从 61440 到 65535 的 4096 个相邻值转到 sRGB 后都变成了 65535。P3 母版、P3 TIFF 和重放结果逐样本保留全部 4096 个值。测试还覆盖透明度、跨色域、局部调色、错误 ICC、RAW 缓存隔离、10 位 AVIF 和 Studio 重放。

```powershell
& $py -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
& $py -B -X utf8 tests/check_develop.py
& $py -B -X utf8 tests/check_media_io.py
& $py -B -X utf8 tests/check_layered.py
```

集成检查在临时工程中进行，使用本机只读人像、已冻结配方和合成 Bayer DNG。Edge 检查覆盖工作色域与输出 ICC 的联动、转换意图、黑点补偿、窄屏和下载。独立图层回读使用可选的 psd-tools，覆盖 12 组 PSD/PSB、RGB/RGBA、8 位 sRGB、16 位 sRGB 和 16 位 Display P3。尚未完成多机型真实 RAW 的色准、校色显示器或 Photoshop 实机验收。
