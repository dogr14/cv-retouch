# M1.4 · 由配对手工修图校准面部细节

[开发提示词](../prompts/pearl_m14.md) · [命令行](../src/scripts/style_m14.py) · [算法](../src/scripts/pearl_detail.py) · [复核脚本](../src/scripts/review_m14.py)

[四版面部对照](../local/processed/m14-study-02/2692/face.png)依次是原片、M1.3、M1.4 和手工版。[三图对照](../local/processed/m14-study-02/review/faces.png)只展示前三列。[预设](../local/processed/m14-study-02/2692/profile.json)可换图使用。原片、蒙版和实验结果只在本机保存。

## 适用场景

输入一对构图和像素位置一致的原片与手工修后图，fit 在本地搜索五个参数。换图用 apply，仅需原片和 profile.json。没有已有选区时，DirectML 在新原片上定位并分割。已有同一张原片的 M1.3 配方时可以用 --base 冻结选区。身体沿用 M1.3，局部调整只在面部标签内生效。

不同人物或不同构图的作品应先走 [M1.2](style-m12.md)。本阶段仅比较对应像素和局部反光分布，不接受换脸、液化、裁切或单独缩放一侧的训练对。校准不会把目标图像混入成片。输出保留待审标记，不自动更新长期偏好。

## 直接运行

在 cv-retouch 目录使用 PowerShell。输出目录必须是新路径。省略 --full 仍做原生像素处理和检查，只保存诊断、预览和配方。

~~~powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$cli = 'src/scripts/style_m14.py'
$job = 'local/processed/m14-' + (Get-Date -Format yyyyMMdd-HHmmss)
$preset = 'local/processed/m14-study-02/2692/profile.json'
$img = 'local/inputs/DSC_2718.png'
& $py -B $cli registry
& $py -B $cli apply --input $img --profile $preset --adapt --out "$job/new" --full

# 同图微调和原样重放，均复用冻结的局部蒙版
'{"shimmer":35,"lip_gloss":75}' | Set-Content "$job/patch.json" -Encoding ascii
& $py -B $cli retune --input $img --recipe "$job/new/recipe.json" --edits "$job/patch.json" --adapt --out "$job/soft" --full
& $py -B $cli replay --input $img --recipe "$job/new/recipe.json" --out "$job/replay" --full

# 从原片及手工修后图重新校准
& $py -B $cli fit --input 'local/inputs/DSC_2692.png' --base 'local/processed/m13-study-02/2692/recipe.json' --target 'local/processed/pearl2692-body-01/final/DSC_2692_pearl_body.png' --out "$job/fit" --full
~~~

## Agent 参数

每项为 0 到 100 的整数，步长 1。--edits 只传要替换的绝对值。五项全零得到原 M1.3 输出。profile.json 的 base 是 M1.3 基础强度，parameters 是下表中的五项。--base 使用同图的 M1.3 recipe.json，基础强度需与预设一致。

| 参数 | 默认 | DSC_2692 拟合 | 作用 |
|---|---:|---:|---|
| depth | 50 | 100 | 压暗中间调，突出鼻侧、唇下和面颊层次 |
| blush | 20 | 91 | 局部粉色腮红 |
| under_eye | 50 | 99 | 眼下窄带反光，避开眼球和眼线 |
| shimmer | 55 | 65 | 颊部微闪，按脸宽调节颗粒尺寸和密度 |
| lip_gloss | 50 | 97 | 唇红内的高光，保护口腔和唇缝 |

先看命令摘要的 detail_mode、detail_pixels、warnings 和 guards_failed。detail 模式启用原生细节。broad、locked 或 scale_skip 模式沿用基础处理，跳过额外面部细节。脸宽低于 95 像素或原生裁片超过 1100 万像素时跳过。唇色证据不足时只有唇光关闭。--adapt 在漂移越界时逐级降低 blush，仍无法满足约束时撤回新增细节。最终仍受 M1.3 肤色和剪切检查约束。rejected 不导出全尺寸结果。

每图保存七步 retouch.ipynb、events.jsonl、report.json、profile.json、recipe.json、语义与权重图。detail 模式额外保存五张原生面部裁片蒙版，位置见 recipe.json 的 crop。重放需保留这些文件及同一原片。fit 还保存 trials.json，记录每组参数、分区误差及拒绝原因。

## 实测和边界

本机实验目录为 local/processed/m14-study-02。使用同一组 M1.3 冻结选区，三张图均为 5504 × 8256 RGBA。只用 DSC_2692 拟合。其余两张用于检查迁移和保护策略。开发中根据 DSC_2718 预览调整过闪点密度公式，因此不能视为完全独立的盲测。

- 同帧校验要求尺寸、通道和 Alpha 一致，整图灰度相关系数大于 0.985。另对脸部要求相关系数大于 0.90、相位相关响应大于 0.25、估计平移小于 1 像素。该检查不能排除所有局部形变。
- 在 100 组候选中按 20、5、1 的步长逐轴搜索。depth 和 blush 比较 RGB 绝对误差，三类珠光比较局部亮度差的高分位数。综合分包含强度惩罚。它与独立复核的面部像素误差量纲不同，均不能替代人工审美选择。
- 在 DSC_2692 面部区域的 368,541 个不透明、权重至少 128 的像素上，M1.3 对手工版的 RGB 平均绝对误差为 11.17，M1.4 为 7.00，下降约 37.4%。此统计使用固定的基础面部权重，不含被基础蒙版排除的唇部。手工版的冷色阴影和鼻尖高光仍更强，自动版的微闪分布不同。
- DSC_2718 仅通过自身安全检查将 blush 从 91 降到 46。DSC_2709 侧脸关闭细节，逐像素等于 M1.3。三组相对原片面部色度位移依次为 2.79、2.80、2.41。相对 M1.3，检查了非面部区域、眼眉和内唇保护，以及 Alpha。DSC_2692 的离线重放与首次渲染解码 RGBA 一致。详见[复核记录](../local/processed/m14-study-02/review/summary.json)。

[测试用例](../tests/test_pearl_m14.py)可使用项目原命令运行。复核脚本要求新实验目录下存在 2692、2709、2718 及 replay 四个完整输出目录，已存在 review 时拒绝覆盖。

~~~powershell
& $py -B -m unittest discover -s tests
~~~
