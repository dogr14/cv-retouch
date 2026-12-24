# M1 · 从参考图拟合可迁移的调色预设

[项目入口](../../README.md) · [开发路线](roadmap.md) · [省额度分工](../model-routing/README.md) · [CLI](../../src/scripts/style.py) · [拟合算法](../../src/scripts/style_core.py) · [测试](../../tests/test_style.py)

M1 只改变全局颜色和曲线。原片只读，人物几何和 Alpha 不变。分割可以限定**评价**哪些部分，调色仍作用于全图。没有磨皮、局部换色、生成式处理、偏好训练或 Web 服务。所有命令在 cv-retouch 目录执行，使用现有 local/env/.venv，不需要云端密钥。

## 最快试用

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$img = 'local/inputs/DSC_2709.png'
$job = 'local/processed/m1-' + [guid]::NewGuid().ToString('N')
$demo = 'docs/style-learning-v02'
& $py src/scripts/style.py apply --input $img --profile "$demo/style.profile.json" --trials "$demo/trials.json" --out "$job/demo"
if ($LASTEXITCODE) { throw 'preview failed' }
```

打开 `$job/demo/compare.jpg`，依次看原图、固定中心值、两个候选。示例是手设预设。默认不导出全尺寸 PNG，但为校验剪切，仍按原尺寸运算。只想应用中心值时省略 --trials。

## 用自己的参考图

将 $ref 改为本机有权使用的图片。单独查看参考特征时只需 analyze，fit 可直接读两张图。每个命令成功返回一行 JSON，已有目录不能复用。

```powershell
$ref = '00_original/reference.jpg'
& $py src/scripts/style.py registry
& $py src/scripts/style.py analyze --input $ref --semantic --out "$job/ref"
if ($LASTEXITCODE) { throw 'analysis failed' }
& $py src/scripts/style.py fit --input $img --reference $ref --name '柔光试调' --out "$job/fit"
if ($LASTEXITCODE) { throw 'fit failed' }
$profile = "$job/fit/style.profile.json"
& $py src/scripts/style.py apply --input $img --profile $profile --out "$job/preview"
if ($LASTEXITCODE) { throw 'preview failed' }
& $py src/scripts/style.py apply --input 'local/inputs/DSC_2718.png' --profile $profile --out "$job/other"
if ($LASTEXITCODE) { throw 'transfer failed' }
```

- 普通参考默认比较全图的分布。两图背景差异明显时，给 **fit** 加 `--semantic --regions hair clothes`。使用本机 DirectML 的 MediaPipe 六类标签，可选 background、hair、body_skin、face_skin、clothes、accessories。皮肤区域只比较明度。默认 GPU 名为 RTX 2060，可传 --gpu。缺失区域或 GPU 不可用会报错。只加 --semantic 会生成分区统计，默认评分仍是 global。
- 只有同一底片且已对齐才能给 fit 加 --paired。检查方向校正后的尺寸、采样覆盖、灰度变化与相关性，仅作防误用检查，不负责配准。多人物和不同取景不应开启。--controlled 仅标明测试目标，不提供答案。
- 输入要求沿用 Studio 的 8 位 RGB JPEG、RGB/RGBA PNG。按 EXIF 与 ICC 标准化，无 ICC 则假设 sRGB。固定网格抽取约 3.2 万个位置，排除非完全不透明像素。每个评价区至少需要 32 个有效采样点。
- 同底片比较采样点的 RGB 平均绝对误差。跨图比较 Lab 明度、色度和暗亮部颜色统计，差异按亮度 4、其余 3 归一化后分区等权平均。两种分值不能互比。坐标试探在曝光、冷暖、色调、饱和度、对比度、阴影、高光和曲线强度上运行，保留原图基线。单次拟合只接受一张参考。尚不支持反推任意 LUT 或独立局部参数。

## 保存、候选与重放

保留拟合目录里的 style.profile.json 与 direct.settings.json 两个文件，移动时放在同一目录，后者也可作为新任务直接交给 Studio --settings。固定值有摘要校验。profile 中 search.axes 给出每个参数的绝对上下界与步长，来源为工程试探范围，尚未学到用户偏好。拟合阶段的诊断记录在 fit-trials.json，导出的候选预算仅限制后续 apply 阶段，默认包含中心值最多 12 版。

给 Agent 看 search.axes 和固定值，按 [trials.json](trials.json) 的格式生成新候选文件。每组从中心值独立赋值。越界、重复、非步长网格和未授权参数整批拒绝。示例文件只保证适用于配套示例预设。

```powershell
# 将下面路径改为依据本图 profile 写出的候选文件
& $py src/scripts/style.py apply --input $img --profile $profile --trials "$job/my-trials.json" --out "$job/options"
if ($LASTEXITCODE) { throw 'trials failed' }
# 人工选中 trial-01 后，沿用 Studio 重放，输出 PNG 和 JPG
& $py src/scripts/studio.py --input $img --recipe "$job/options/trial-01/recipe.json" --out "$job/selected"
```

每个候选都有独立 preview.jpg 和 recipe.json。apply 加 --full 会保存全部候选 PNG，包括待复核或剪切超限的诊断版本。report.json 中任一通道黑或白剪切占比相对原图增加超过 1 个百分点记 rejected_clipping，不建议选用。没有自动审片。精确重放用本图 recipe，换图用风格档。fit 与 apply 各生成七步 retouch.ipynb 与 events.jsonl，引用试验和证据。当前是每次命令的快照，未实现跨命令自动追加、恢复或长期偏好写回。

## 本机验证记录

测试目录 `local/processed/m1-check-1797770999396/` 位于本机忽略目录。使用既有 Studio 配合 direct.settings.json 为 DSC_2709 生成受控参考，拟合时只传图像。两张输入都是 5504×8256 RGBA。以下为一次执行结果，不作为速度承诺。

| 检查 | 结果 |
|---|---|
| 已知目标同底片拟合 | 184 个采样候选，6.857 秒。全尺寸 Alpha > 0 的 RGB 通道平均绝对误差从 4.8991 降至 0.3665，最大通道差从 19 降至 3 |
| 换图套用 | DSC_2718 配方绑定新输入哈希，无旧选区与形变。两张图 Alpha 均逐像素不变 |
| 重放 | 用 Studio 重放 DSC_2718 本图配方，解码后全部 RGBA 值一致 |
| 跨图试验 | RTX 2060 DirectML，DSC_2718 匹配受控参考的 hair、clothes，采样统计距离从 2.2729 降至 1.6476，待人工审片 |
| 显式候选 | DSC_2718 中心值和两次赋值共 65.572 秒，均待审。不能视作实时预览 |
| 回归 | 运行 `& $py -m unittest discover -s tests -v`，21 项通过 |

检查文件为 checks.json，受控目标在 known，拟合记录在 fitted、unpaired，换图及重放在 second、replayed，候选预览在 candidates。测试没有使用外部摄影师作品，不能据此判断实际风格还原程度。
