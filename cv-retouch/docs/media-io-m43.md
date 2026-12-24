# M4.3 本地显影与成片导出

> 本页记录 M4.3 当时的功能范围。当前高位深成片、无损 AVIF、分层 PSD/PSB 与同工程重新显影见 [M4.4](precision-m44.md)。广色域精修与输出检查见 [M4.5](working-color-m45.md)。

M4.3 已接入显影和导出。原始[设计与验收清单](raw-io-m43.md)记录的是目标范围。下文说明已验证的操作和限制。

## 使用工作台

在 cv-retouch 目录启动 `start-review.cmd`。如果之前已运行工作台，关闭旧服务并重新启动。依赖使用项目虚拟环境，新增 rawpy 0.28.0。已核对 Windows CPython 3.12 x64 wheel，rawpy 使用 MIT，随包 LibRaw 0.22.2 附 LGPL 2.1。PSD/PSB 通过本地合成图读写器处理，不加载插件，不执行嵌入内容。

1. 选择「导入照片」。单张限 256 MiB、6000 万像素。支持 JPEG、PNG、TIFF、PSD/PSB 合成图、静态 WebP、AVIF 和 LibRaw 能解码的相机 RAW。TIFF 多页、动画、损坏 ICC 和无配置的 CMYK 会被拒绝。照片名悬停可查看新导入的源信息。
2. 导入 RAW 时先在「RAW 显影」检查代理预览与高光剪切。可选拍摄白平衡、日光或自定义白平衡。色温、色调为相对增益。曝光单位为 EV。高光恢复按强度选择 LibRaw 模式。linear 跳过标准显示曲线，工作帧仍转为 sRGB。修改白平衡模式或高光会重新解码代理，其他滑块重用当前线性代理。
3. 选择「应用显影并导入」或使用默认值。此时才进行全尺寸显影、基础和细节检查。人像质量门限仍然生效。关闭显影窗口会取消草稿，每个工作区最多 4 个草稿，30 分钟后过期。请勿编辑导入副本或显影边车。同一原片在当前工程不会覆盖重导。需要重新显影时先新建独立工程再导入原片，重新生成基础层。原工程的历史和已发布成片保留。
4. 选择「导出成片」，使用高质量 JPEG、网络 JPEG、无损 PNG、归档 TIFF、PSD 合成图、WebP 或 AVIF 预设。可修改文件名、编码设置、ICC、缩放、元数据和支持格式的 DPI。文件名以中文、字母、数字、下划线或短横线开头，不能含路径。宽高范围按比例适配，默认不放大。JPEG 用垫底色处理透明区域。AVIF 有损编码可能改变透明度。
5. 完成后显示本机路径及下载链接，工程树可再次下载。选择的成片与规范 `retouched.png` 来自同一次精修。附带 `export.json` 记录规格、文件摘要、ICC、尺寸、警告等。省略 API 的 spec 继续按旧流程导出。预览图下载入口保持独立。

## 色彩、格式与隐私

- 16 位线性 RAW 经显影后产生 16 位显示参考帧。支持 16 位 PNG、TIFF 和 PSD/PSB 合成图解码。现有精修和全部成片仍为 8 位有效精度。嵌入 ICC 转换走 Pillow/LittleCMS 的 8 位路径。历史 8 位 RGB JPEG/PNG 沿用原有转换意图，其他带 ICC 的输入按相对比色与黑点补偿处理。
- 默认导出嵌入 sRGB。original 仅在原片有可用的 RGB ICC 时有效。自定义 RGB ICC 放入 `config/icc/*.icc`，最大 4 MiB。默认导出选取拍摄 EXIF，移除定位和序列号，按转正后的像素重建 EXIF，不带原片缩略图。「全部安全字段」仍排除原始指针和私有块。XMP/IPTC 为独立选项，原文可能包含敏感位置和身份，分享照片前请留意。部分 RAW 的 EXIF 无法从容器读取。
- PSD 仅输出 8 位合成图，PSD/PSB 输入只消费合成通道，不还原图层和蒙版。尚未验证 Photoshop 对所有透明合成图及复杂 PSB 的解释。AVIF 当前仅开放有损，Pillow 13.0.0 的质量 100、4:4:4 在随机 RGBA 测试中 RGB 最大误差为 2、1、2。该环境不能保证无损回读。
- `.cvproj` 新包使用 cvproj/2，保留原始字节、源信息和 RAW 显影配方。导入时重新显影、检查引擎版本与像素摘要，继续读取 cvproj/1。显影缓存位于 `local/cache/developed/<原片摘要>/<显影摘要>.tif`，不进包。已导入 RAW 的显影缓存计入预览缓存，清理前重新计算并比较摘要。未提交代理保存在内存，关闭、过期或完成后释放。

## 命令行与接口

从项目目录运行，输出文件和目录均使用新名称。探测结果中的 develop 对象可单独存为 JSON，修改 wb 和 tone 后以 `--develop` 传给 preview 或 render。不指定时读取同目录显影边车或默认参数。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -B src/scripts/develop.py probe --input sample.dng
& $py -B src/scripts/develop.py preview --input sample.dng --out proof.jpg
& $py -B src/scripts/develop.py render --input sample.dng --develop develop.json --out developed.tif
& $py -B src/scripts/retouch.py export --input developed.tif --recipe recipe.json --out result --export-spec spec.json
& $py -B src/scripts/studio.py --input developed.tif --recipe studio-recipe.json --stage full --out studio-result --export-spec spec.json
& $py -B src/scripts/local_agent.py pipeline --id $id --revision $revision --export-spec spec.json
```

配方须对应实际输入文件。spec.json 是[预设表](../config/export_presets.json)中单个预设的值，例如

```json
{"version":1,"format":"jpeg","filename":"精修成片.jpg","options":{"quality":92,"subsampling":"4:4:4"},"resize":{"mode":"long_edge","long_edge":2048},"metadata":{"exif":"camera","dpi":300}}
```

`GET /api/registry` 的 io 字段提供格式、参数和预设。RAW 上传返回 draft，预览及提交向 `/api/develop/preview` 或 `/api/develop/commit` 提交 draft、develop，取消只提交 draft。导出可向 `/api/pipeline` 提交 id、revision、action=export、spec。所有写请求沿用同源及 X-Desk 校验。

## 验证范围

```powershell
& $py -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
& $py -B -X utf8 tests/check_develop.py
& $py -B -X utf8 tests/check_media_io.py
```

后两项依赖本机 DSC_2692、已有模型和冻结配方，浏览器检查另需 Edge 与 playwright-core。所有操作使用临时工程。由本机人像构造的长边 1800 合成 Bayer DNG 在一次本机实测中，首屏代理约 0.29 秒，代理重渲染 0.13 秒，全尺寸显影 0.60 秒，含精修的提交 3.88 秒。七个预设的编码及回读约 0.07 至 0.39 秒，进程累计峰值约 666 MiB。上述数据仅代表该样本和测试环境。

合成 DNG 已覆盖转正、显影、提交、重启导出、工程包迁移、缓存重建和回收站恢复。仍需真实相机的 DNG 及至少三种其他 RAW 验证相机矩阵、方向、白平衡、特殊传感器、压缩变体与大图占用。LibRaw 支持因机型而异，无法保证与 Adobe Camera Raw 逐像素一致。
