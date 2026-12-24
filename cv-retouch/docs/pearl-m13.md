# M1.3 · 自动珠光厚涂

[英文开发提示词](../prompts/pearl_m13.md) · [命令行](../src/scripts/style_m13.py) · [算法](../src/scripts/pearl_core.py) · [测试](../tests/test_pearl_m13.py)

适用于单人 RGB 或 RGBA 照片。给每张照片重新做 DirectML 人像分割和 68 点脸部定位，CPU 在原生分辨率分块调色。不变形、不重绘五官、不生成背景。处理的是一张原片，独立于 M1.2 参考风格拟合。M1.2 的参数文件和本版不通用。

## 使用

在 cv-retouch 下运行，每次指定新目录。默认仅保存预览、蒙版、差异图及记录。加 --full 且质量检查通过才导出透明度与原图一致的 retouched.png。

~~~powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$cli = 'src/scripts/style_m13.py'
$src = 'local/inputs/DSC_2692.png'
$job = 'local/processed/pearl-' + (Get-Date -Format yyyyMMdd-HHmmss)
& $py -B $cli registry
& $py -B $cli apply --input $src --out "$job/base" --full
# 换姿势，复用强度，在新图上重新定位
& $py -B $cli apply --input 'local/inputs/DSC_2718.png' --profile "$job/base/profile.json" --out "$job/another" --full
# 同一张图沿用冻结蒙版，补丁为绝对值，省略的参数保留
'{"rose":20,"body":60}' | Set-Content "$job/patch.json" -Encoding ascii
& $py -B $cli retune --input $src --recipe "$job/base/recipe.json" --edits "$job/patch.json" --out "$job/variant" --full
& $py -B $cli replay --input $src --recipe "$job/base/recipe.json" --out "$job/replay" --full
~~~

每项均为 0 到 100 的整数，步长 1。registry 供 Agent 获取边界。原片、同目录的 labels.png、weight.png 和 recipe.json 需一起保留。重放校验源图、配方及蒙版，不调用 GPU。每次新建会话的 retouch.ipynb 和 events.jsonl 保留七步证据。

| 参数 | 默认 | 作用 |
|---|---:|---|
| smooth | 68 | 减少肤质不均，遇到强边缘降低力度 |
| rose | 25 | 冷粉色调，保留原图的亮暗变化 |
| sculpt | 65 | 调整已有局部明暗，正脸增加鼻梁和颊部层次 |
| pearl | 82 | 提升已有高光和局部反射，鼻尖、眼下按姿态控制 |
| body | 72 | 身体区域总强度，设为 0 只处理脸部 |

## 审片和失败处理

- detail 表示允许局部点光。broad 表示脸部偏转或眼部比例不可靠，取消定位点光。locked 表示未通过置信度、位置或语义检查，停用脸部类别的调节。身体仍可处理。遮挡、多人物、彩绘和相近肤色的衣物可能导致误选。
- 先看 compare.jpg 和 face.png，再检查 report.json 中的 mode、warnings、guards_failed。delta.png 是每个像素三个通道的最大绝对变化，未拉伸，通常较暗。weight.png 为语义羽化权重，后续还有颜色和 Alpha 限制。
- 逐像素检查透明度、半透明区、非皮肤标签与零权重区。皮肤区域沿用明度中位数偏移 3.5、色度中位数向量位移 3 和剪切增量 1 个百分点的阈值。变化区域缺少有效采样时拒绝导出。rejected 时保留诊断结果，优先降低 rose 再 retune。pending_review 仍需审片，未写入个人偏好。
- 眼睛、眉毛、鼻孔和嘴唇周围使用保护区。自动版不会复刻手工版唇峰涂光，也没有添加随机闪粉。参考样片的冷粉强度明显高于现有保护阈值。脸部与身体的色彩筛选仍为启发式规则。

## 本地回归

[手工与自动对照](../local/processed/m13-study-02/review/baseline.png) · [三图脸部](../local/processed/m13-study-02/review/faces.png) · [全身](../local/processed/m13-study-02/review/portraits.png) · [数值记录](../local/processed/m13-study-02/review/summary.json)

三张 5504 × 8256 同一造型的照片测试了不同姿态和照明。首轮 rose=76、pearl=70 均因色度偏移被拒绝。第二轮采用上表默认参数，沿用保护阈值。下表为相对原片的采样偏移，色度按 a* 和 b* 中位数的向量距离计算。

| 原片 | 模式 | 脸部 ΔL* | 脸部色度位移 | 身体色度位移 |
|---|---|---:|---:|---:|
| DSC_2692 | detail | +0.28 | 2.27 | 1.75 |
| DSC_2709 | broad | −0.22 | 2.41 | 1.88 |
| DSC_2718 | detail | +0.25 | 2.34 | 1.46 |

DSC_2692 在同一组面部样本上的 L* 中位数为原图 79.75、手工 74.87、自动 80.04。自动版保留了更多原始亮度，颊部粉色和唇部光泽更弱。整图离线重放的解码 RGBA 与首次渲染一致。三组结果不足以验证不同肤色、不同人物及复杂背景的泛化能力。

~~~powershell
& $py -B -m unittest discover -s tests
# 新实验目录下需先有 2692、2709、2718 三个完整输出子目录。已有 review 时不会覆盖
& $py -B src/scripts/review_m13.py --study $job
~~~
