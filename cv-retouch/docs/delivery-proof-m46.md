# M4.6 导出前打样

> [M4.7 复用打样成片](proof-reuse-m47.md) 允许在有效期内切换显示色域和确认导出，省去第二次原尺寸渲染。

需要提前检查压缩、缩放、透明垫底或色域转换时，可在工作台中对比精修母版和实际编码的成片。常规编辑画布和模型输入继续使用 sRGB。打样窗口单独提供带 ICC 的 sRGB 和 Display P3 预览。

## 工作台

1. 重启工作台，打开照片，在「导出成片」中选择预设和位深。10 位或 16 位任务可分别选择[工作色域和输出 ICC](working-color-m45.md)。
2. 选择「打样显示色域」。浏览器报告支持 P3 时默认选择 Display P3，其他情况默认 sRGB。手动选 P3 时，请留意浏览器的显示能力提示。
3. 点「预览成片」。工作台按当前处理版本、启用的图层、保护区和导出规格重算原尺寸画面，临时编码并回读。过程会执行与导出相同的肤色、剪切和文件检查。
4. 拖动画面或下方滑杆，左边是精修母版，右边是编码后成片。滑杆获得焦点后也可使用方向键、Home 和 End。下方列出实际格式、位深、像素尺寸、临时文件大小及预览色域。
5. 点「输出偏差」或「显示偏差」查看粉色标记。点「不标记」还原对比。切换「打样显示色域」会自动更新预览。修改成片规格会清除旧预览，请重新打样。
6. 点「导出已打样成片」才会创建正式成片。也可跳过预览直接点「导出」。直接关闭窗口不会增加修图版本和工程导出记录。

打样使用完整导出流程，大图可能需要等待，磁盘需要容纳临时母版和临时成片。关闭窗口会请求释放暂存，进行中的计算可能仍需完成。确认导出时会校验当前版本并复用已编码的文件。普通导出会重新渲染。若版本已变化，请重新载入照片。

## 如何读偏差标记

| 标记 | 计算路径 | 适合检查 |
|---|---|---|
| 输出偏差 | 工作色域 → 输出 ICC → 工作色域 | 输出 ICC、转换意图和黑点补偿的影响 |
| 显示偏差 | 工作色域 → 打样显示色域 → 工作色域 | 预览空间可能无法保留的母版颜色 |

两个标记都基于母版的可见采样点。最多采样 512 × 512 点，跳过完全透明的点。任一通道往返误差超过 257 个 16 位码值，即超过一个 8 位色阶，就将该点标记为粉色。比例的分母为可见采样点数。没有超阈值样本时对应按钮不可用。图上位置是网格估计，精细边缘可能漏采。

例如，Display P3 母版和输出 ICC 都选 Display P3，打样显示色域选 sRGB。此时输出偏差为零，显示偏差可能大于零。改为输出 sRGB 后，请查看输出偏差，决定是否还需要保留 P3 成片。

**精度与适用范围**

- 两张预览都使用带显示色域 ICC 的 8 位 PNG，长边最多 1280 像素。右图来自实际成片回读，包含输出尺寸、编码和垫底效果。缩小显示可能掩盖细节差异。请在支持色彩管理的软件中检查最终文件。
- 偏差标记使用 16 位 ICC 往返采样，8 位母版先将样本扩展到 16 位。标记不计 JPEG 压缩、缩放、10 位量化、透明垫底和显示器偏差。这些比例不能用作 ΔE 数值、严格的色域边界判定或印刷验收依据。
- 这里支持 RGB 屏幕预览。显示器校准、系统 ICC 配置、CMYK 纸张与油墨模拟不在本阶段范围内。浏览器报告的 P3 能力无法证明屏幕实际色准。
- 分层 PSD 和 PSB 只展示合成图。若选择隐藏 Original 图层，正式文件仍然含可恢复的未精修原图层。打样返回的预览图不带原片 EXIF、XMP 或 IPTC。
- 自定义输出 ICC 需要支持反向转换才能正常显示成片。仅支持单向转换的配置可能无法生成预览，统计中的输出偏差可能为 null。

## ICC 精度与旧配方

新高位深任务使用 LittleCMS 的直接转换，减少插值带来的纯色误报。测试中，16 位 sRGB 纯红经 Display P3 往返，旧路径得到 `[65033,1601,1220]`，修正后得到 `[65535,0,0]`。具体码值受 ICC 和库版本影响。

新配方以 `icc_transform: "direct"` 记录转换方式。重放没有该字段的旧 16 位配方，且未在导出规格中指定工作色域时，母版和分层 Original 输入沿用旧转换。显式指定工作色域会触发新转换。新成片的高位深输出 ICC 转换和偏差统计使用直接转换。原片、历史配方和既有成片均不改写。

## Agent 与本地接口

工作台启动后，从项目根目录运行。将 `$id` 设为已打开照片的 ID，`$revision` 使用当前处理版本。非默认工程需加 `--project`。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -B src/scripts/local_agent.py pipeline --id $id --revision $revision --proof-spec config/export_p3_tiff.json --proof-display sRGB
```

命令只返回统计、临时成片字节数、规格和警告。不会输出图像字节或下载地址。默认打样显示色域为 sRGB。正式导出使用 `--export-spec`。如需保留文件供确认后导出，请使用 [M4.7 的暂存参数](proof-reuse-m47.md)。

工作台通过 `POST /api/pipeline` 请求打样。`GET /api/registry` 中的 `io.proof` 给出显示色域选项和预览长边上限。下例请求 P3 母版转 sRGB TIFF 的摘要，实际调用时替换照片 ID 与版本。

```json
{
  "action": "proof",
  "id": "aaaaaaaaaaaaaaaaaaaaaaaa",
  "revision": 0,
  "display_profile": "Display P3",
  "images": false,
  "spec": {
    "version": 1,
    "format": "tiff",
    "bit_depth": 16,
    "color": {"working_profile": "Display P3", "profile": "sRGB"}
  }
}
```

`gamut` 中的 `samples`、`threshold`、`output_changed` 和 `display_changed` 分别对应可见样本数、阈值和两种变化点数。传入 `images: true` 或省略时，返回的 `images` 含两张 Base64 PNG 预览 `master` 和 `output`，以及可选的 `output_mask` 和 `display_mask`。无标记时对应值为 null。

## 本地复验

```powershell
& $py -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
& $py -B -X utf8 tests/check_proof.py
& $py -B -X utf8 tests/check_media_io.py
& $py -B -X utf8 tests/check_develop.py
& $py -B -X utf8 tests/check_layered.py
```

[打样单元测试](../tests/test_delivery_proof.py)使用合成色块和冻结配方，覆盖 7 种格式、12 种格式与位深组合、ICC 精度、透明度、保护区、旧配方、过期版本和失败清理。[快速 Edge 检查](../tests/check_proof.py)使用合成 P3 色卡，验证两种偏差标记和 Agent 摘要。[完整 Edge 检查](../tests/check_media_io.py)使用只读样本人像、冻结配方和临时工程，验证滑杆、窄屏、设置失效、打样与正式成片统计一致性。相关环境依赖见 [M4.4 验证说明](precision-m44.md)。
