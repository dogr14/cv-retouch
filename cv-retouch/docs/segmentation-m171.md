# M1.7.1 单图人像精细分割

## 在工作台中使用

1. 停止旧服务，双击 [start-review.cmd](../start-review.cmd)，让它打开当前服务地址。
2. 首次导入的照片默认使用精细分割。已有照片进入「蒙版 → 精细重分割」。同一原片再次导入会命中旧记录，请用按钮升级。
3. 工作台在胶片栏增加一个「-精细」版本，继续单图操作。它从原片和默认导入配置重新计算，旧参数、保护层、局部选区、历史记录均留在旧版。可在旧版点击「打开精细版」返回。新版本会额外保存全尺寸基础图，请预留磁盘空间。
4. 先看「面部皮肤」「身体皮肤」的区域，再看「肤质权重」的实际作用范围。用保护笔排除误选的发饰、发丝和鞋面。漏选位置可用「局部选区」画笔补选后做局部调整。

## 选型与取舍

| 上游 | 解决的问题 | 本次取舍 |
| --- | --- | --- |
| [MediaPipe Image Segmenter](https://ai.google.dev/edge/mediapipe/solutions/vision/image_segmenter) · [GitHub](https://github.com/google-ai-edge/mediapipe) | 现有 256 × 256 六类模型 | 复用本地 ONNX，读取完整类别分数，兼容旧蒙版格式 |
| [Guided Image Filtering](https://people.csail.mit.edu/kaiming/eccv10/index.html) · [Deep Guided Filter](https://github.com/wuhuikai/DeepGuidedFilter) | 用彩色图像引导边缘细化 | 根据经典论文实现局部线性滤波，不引入额外训练或依赖 |
| [yakhyo/face-parsing](https://github.com/yakhyo/face-parsing) | BiSeNet、SegFormer，提供 ONNX 面部解析方案 | 适合测试刘海和五官，代码 MIT，但作者注明发布权重涉及非商业训练数据或基础权重限制，不作为默认分发模型 |
| [SCHP](https://github.com/GoGoDuck912/Self-Correction-Human-Parsing) | LIP 20 类能区分左右手臂、腿和服装 | 可评估肢体与服装混淆，仍需额外区分裸肤、布料和妆饰 |
| [MODNet](https://github.com/ZHKKKe/MODNet) · [ViTMatte](https://github.com/hustvl/ViTMatte) | 人物与背景的透明过渡，后者需要三分图 | 适合外轮廓抠图，测试原片已有 alpha，当前优先改善人物内部分类 |
| [SAM 2](https://github.com/facebookresearch/sam2) | 点选或框选局部物体 | 项目已有单独的 GPU 脚本，可后续评估交互补选 |

本次只在本机运行现有分割和关键点模型。其他仓库为代码与适用性调研，未做相同数据下的模型速度或精度排名。

## 实现与兼容性

- [分割核心](../src/scripts/portrait_masks.py) 以整图六通道 logits 做稳定 softmax，双线性插值到 1024 × 1024。原方案在 256 × 256 提前取最大类别，用最近邻放大，导致阶梯。
- 利用 RTMPose 的 68 点和置信度选择头部区域。脸宽合适且两次预测面部重合至少 96 格时，局部结果最多混入 68%，边缘渐退。定位不可靠或两次识别不一致时保留整图预测。网络推理继续使用 DirectML，Web 沿用原有 RTX 2060 配置。
- CPU 对每类做 RGB 引导滤波，窗口 11 × 11，正则项 144。混合 90% 引导结果与 10% 原始分数，再取最高类别。边界向内羽化 4 格，低置信区域降低作用强度，透明格设背景，非全不透明格的肤质权重清零。延用现有眼眉、口鼻和侧脸保护。
- M1.3 apply 与 M1.4 无基础配方的 apply / fit 默认使用新版，可加 `--legacy-masks` 回退。重放、重调以及指定已有 `--base` 时读取冻结蒙版。旧的独立选区工具、M1.1 分区调色流程保持原有行为。
- Agent 读取 `GET /api/registry` 中的 `segmentation`。向 `POST /api/refine` 发送 `{"id":"已有照片ID"}`，沿用本机请求校验和 `X-Desk: 1` 请求头。返回 `id` 和 `item`。后续预览、参数搜索和选区保存均使用返回的 ID。重复请求复用同一版本。
- 旧照片精细版保存在 `local/processed/review-local/refined/m1.7.1/<旧ID>/`。查看 `base/report.json` 的 `inference` 可核对模型哈希、显卡、头部融合和类别计数。基础和细节目录继续保存配方、蒙版与 `retouch.ipynb`。

## 三张实测

使用同一组 5504 × 8256 RGBA 原片和已冻结的关键点，旧标签来自 M1.4。对 1024 网格的不透明水平和垂直相邻像素，统计皮肤与非皮肤交界中 RGB 任一通道差值至少 15 的比例。忽略面部与身体皮肤的内部分界，忽略透明外轮廓。

| 照片 | 旧版 | 精细版 | 面部保护模式 |
| --- | ---: | ---: | --- |
| DSC_2692 | 33.21% | 52.26% | detail |
| DSC_2709 | 30.97% | 49.90% | broad |
| DSC_2718 | 29.62% | 50.36% | detail |
| 三图等权平均 | 31.27% | 50.84% | 模式均未改变 |

[边界图](../local/processed/m171-study-02/boundaries.jpg) 左旧右新，绿色为面部，橙色为身体。[全身权重图](../local/processed/m171-study-02/skin.jpg) 以青绿色标出新版权重。[原始数据](../local/processed/m171-study-02/metrics.json) 包含分母与命中数。

三张的下颌和侧脸轮廓更贴近可见边缘。额饰、薄刘海、浅色鞋面仍可能混入，第二张胸前和手指也有漏选。此指标只反映边缘对齐，强纹理可能产生假命中。三张同造型样片无逐像素真值，无法据此推断 IoU、真实分类准确率或其他造型的效果。下一轮优先为白发、手指、饰品和服装边界制作人工标注。

在项目子目录运行下列命令复测，输出目录需为新目录。

```powershell
.\local\env\.venv\Scripts\python.exe -B src\scripts\review_segmentation.py --out local/processed\m171-recheck
.\local\env\.venv\Scripts\python.exe -B -m unittest discover -s tests
```
