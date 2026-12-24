# M2.1 人像精修脚本

[英文任务书](../prompts/portrait_tools_m21.md) · [源码](../src/scripts/portrait_tools.py) · [示例配方](../config/portrait_m21.json)

在 cv-retouch 目录运行，替换输入文件名。命令只创建新 PNG，目标已存在会报错。

```powershell
.\local\env\.venv\Scripts\python.exe src\scripts\portrait_tools.py --input "local/inputs\DSC_2692.png" --recipe config\portrait_m21.json --out "local/processed\m21\preview.png"
```

输入为 8 位 RGB/RGBA 照片，按 EXIF 方向和 ICC 转为 sRGB 后处理，保留 alpha。输出不保留原始 EXIF。使用全图浮点计算，大图需要较多内存。Python 接口为 portrait_tools.apply(pixels, steps, base)，返回新 uint8 数组，base 是蒙版所在目录。脚本独立于 M2.0，可对工作台导出的 PNG 继续处理，配方不写入其历史。

## 局部修图示例

将下列数组保存为 JSON。蒙版路径相对 JSON，使用与转正照片同尺寸的灰度图，白色选中，灰色部分生效。protect 白色禁止写入，仍可能参与邻域采样。请保留配方与关联蒙版以便重放。

```json
[
  {"op":"heal","mask":"spots.png","protect":"eyes.png","radius":3},
  {"op":"clone","mask":"strand.png","dx":-12,"dy":2,"opacity":0.8},
  {"op":"dodge","mask":"shadows.png","ev":0.2},
  {"op":"burn","mask":"highlights.png","ev":0.15},
  {"op":"unsharp","mask":"lashes.png","radius":1,"amount":0.6,"threshold":3}
]
```

步骤按顺序作用于前一步结果。每步支持 mask、protect、opacity（0 到 1）和 blend。混合模式为 normal、multiply、screen、overlay、soft_light、lighten、darken、difference，底图是当前结果，上层是本次操作结果。

| op | 参数与适用范围 |
|---|---|
| levels | black、white 为 0 到 255 输入端点，间隔至少 1，gamma 为 0.1 到 10 |
| curves | points 为递增输入的控制点对，范围 0 到 255，线性插值，端点外取常值。与 levels 均支持 channel 取 rgb、r、g、b |
| heal | 必须提供局部 mask，Telea 补洞半径 1 到 30 像素，适合孤立小瑕疵。非零选区决定补洞范围，灰度决定混合权重 |
| clone | 必须提供 mask，从目标位置加整数偏移 dx、dy 取样，右下为正，不允许越界 |
| dodge、burn | ev 为 0 到 4，按编码后 RGB 倍乘近似加减光 |
| blur、high_pass、unsharp | 高斯标准差 radius 为 0.1 到 100 像素。USM 的 amount 为 0 到 5，threshold 为 0 到 255 |
| grayscale、invert | 灰度、反相，无额外参数 |

## PS 功能覆盖与开发顺序

以[工具概览](https://helpx.adobe.com/photoshop/using/tools.html)为分类参考。这里按用途近似实现，未做 Adobe 像素一致性验证。

1. 已有 M2.0 能力包括自动分区、画笔选区、保护层、分频磨皮、局部推移、全局调色、历史快照。此批脚本补充上表操作。
2. 优先接入工作台预览、历史与全尺寸导出。实现可编辑图层、剪贴蒙版、组、羽化、笔刷轨迹和仿制取样点。用真实人像验证发丝、睫毛和皮肤纹理。
3. 扩展 HSL、可选颜色、渐变映射、通道混合、阴影高光、降噪、透视变换、裁剪和内容识别修补。
4. 后续单列 RAW、16 位色彩管理、PSD 互通、文字、矢量路径、智能对象、动作、批处理及生成式功能。当前不支持完整 Photoshop 工程往返。

## GitHub 调研

| 项目 | 选择 |
|---|---|
| [OpenCV](https://github.com/opencv/opencv) | Apache-2.0，复用已安装的 Python headless 构建，负责补洞、高斯和灰度转换 |
| [scikit-image](https://github.com/scikit-image/scikit-image) | [主许可 BSD-3-Clause，部分文件另列](https://github.com/scikit-image/scikit-image/blob/main/LICENSE.txt)，后续评估去噪和修复，需要额外依赖 |
| [psd-tools](https://github.com/psd-tools/psd-tools) | MIT，后续评估 PSD 图层读取，先用样本核验合成效果 |
| [darktable](https://github.com/darktable-org/darktable) | GPL-3.0，作为 RAW 工作流参考，未移植代码 |

本轮只调用已有依赖。其余仓库仅查阅说明，未安装或验证兼容性。
