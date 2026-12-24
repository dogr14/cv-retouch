# M3.4 自然瘦脸实测与模型取舍

**状态为待确认。** [使用与回滚](natural-face-m34.md) · [英文开发任务书](../prompts/natural_face_m34.md) · [实测脚本](../src/scripts/benchmark_face.py) · [参数表](../config/face_slim_v1.json)

## 1　先测现有算法

三张本地原片均为 5504 × 8256 RGBA。先验证冻结配方与输入哈希，导出 68 点、六类标签、肤质权重、face_skin 作用域、五官测量区和实际参数。以第 0 到 16 点距离为脸宽，独立检查区使用眉眼、鼻唇凸包再外扩 4% 脸宽。下表灰度取未标注脸部裁切均值，0 至 255。样本来自同一组拍摄，不能代表跨人物和跨发型泛化。

| 原片与定位 | 主要差异 | 灰度 | 68 点分数中位数 | 定位结果 |
|---|---|---:|---:|---|
| [DSC_2692](../local/checks/m34-baseline-02/DSC_2692/landmarks.png) | 正面微倾，手指托下巴，白发、耳饰贴脸 | 179.76 | 0.9277 | detail |
| [DSC_2709](../local/checks/m34-baseline-02/DSC_2709/landmarks.png) | 明亮侧转，远侧五官和脸缘受遮挡 | 192.91 | 0.9383 | broad |
| [DSC_2718](../local/checks/m34-baseline-02/DSC_2718/landmarks.png) | 较暗近景，面颊阴影、横跨下颌的发丝 | 143.58 | 0.9182 | detail |

固定同一张原片和同一份面部皮肤选区。原 liquify 在第 5、11 点向内 7.5% 处各推脸宽 1%，半径为脸宽 18%。原 reshape 做宽度 −2%。两个操作分别从原片开始。以下是 [6 组基线](../local/checks/m34-baseline-02/summary.json)，均未修改 Alpha、非不透明像素或选区外像素。新增端点统计 RGB 任一通道改变后落到 0 或 255 的像素数。

| 样本 | 步骤 | 秒 | 改变像素 | 五官检查区改变 | 新增端点 |
|---|---|---:|---:|---:|---:|
| 2692 | liquify | 0.9062 | 48,601 | 9,172 | 0 |
| 2692 | reshape | 1.0348 | 479,744 | 193,827 | 5,759 |
| 2709 | liquify | 0.8611 | 112,598 | 31,390 | 1,164 |
| 2709 | reshape | 1.6274 | 951,277 | 240,126 | 60,981 |
| 2718 | liquify | 1.5792 | 210,626 | 44,900 | 0 |
| 2718 | reshape | 1.8524 | 1,725,683 | 625,523 | 119 |

[原 liquify 对比](../local/checks/m34-baseline-liquify.png) · [原 reshape 对比](../local/checks/m34-baseline-reshape.png)。每排按输入、输出、绝对差放大 5 倍排列。全选区缩放波及眼线、睫毛和嘴唇，局部推移也碰到嘴角附近和细发。六类标签统计全落在 face_skin，说明仅核对语义类别会漏掉错分的细线。侧脸分数最高也说明不能只用中位分数放行。

基于这些结果先收紧允许区域、分离定位和变形，沿用旧逆向局部位移场。没有修改默认模型、旧变形公式或界面。新增范围沿用旧推移的局部尺度约束，宽度上限 ±3% 按每侧一半计算，纵向上限 ±1.5%。步长用于可重复的小幅扫描，仍属实验取值。仅验证几何安全和重放性。

## 2　面部皮肤内的保守实验

[原图实测汇总](../local/checks/m34-guarded-03/summary.json) · [三张对比与失败样本](../local/checks/m34-guarded-03/face_slim-sheet.png) · [侧脸拒绝记录](../local/checks/m34-guarded-03/DSC_2709/face_slim-checks.json)

常规示例 jaw_width = −2。使用同一原片及测量区。额外锁住五官周围 5.5% 脸宽，排除原分辨率高光和连贯的细线。每张图的 allowed-box.json 给出 allowed-crop.png、fine-edges.png 的全图坐标。原图和工作台的合成底图输入不同，结果分开列出。

| 样本 | 变形秒 | 改变像素 | 最大反向位移 px | 行列式范围 | 最大剪切 | 重放校验秒 |
|---|---:|---:|---:|---|---:|---:|
| [2692](../local/checks/m34-guarded-03/DSC_2692/face_slim.png) | 0.3643 | 36,344 | 8.2016 | 0.59434 至 1.40568 | 0.41144 | 1.1550 |
| 2709 | 0.0001 | 拒绝 | — | — | — | — |
| [2718](../local/checks/m34-guarded-03/DSC_2718/face_slim.png) | 0.9766 | 158,232 | 15.4781 | 0.59365 至 1.40529 | 0.40994 | 1.8359 |

两张有效图的眉眼鼻唇检查区、细线保护区、头发、衣服、饰品、身体皮肤、背景、选区外、非不透明区域与 Alpha 改动均为 0，新增 RGB 端点为 0。按原尺寸逐像素对比，离线重放完全相同。侧脸停止，不写变形图。原片透明区域的统计无法替代面颊贴着半透明边缘的测试，另用合成样本测试局部 Alpha 0 和 125。

**常规示例没有移动 17 个原始外轮廓点。** 实际动的是内侧控制点，较基线影响范围更小，不能按等强度效果解释时间差或宣称肉眼瘦了 2%。在 DSC_2718 第一轮差异图发现靠近白发的细线，新增原尺寸亮度残差检测后，2692 改动从 40,739 减至 36,344，2718 从 164,418收窄至 158,232。明暗与皮肤纹理的视觉质量仍待确认。

[高层参数与笔迹实验](../local/checks/m34-probes-01/summary.json)覆盖两张有效图上的脸宽、下颌、颧区、下巴、左、右、推移笔、推移加保护笔。16 次有效变形逐像素比对默认 512 与 157 像素块，全部相同。两张的推移中心均改变，加保护笔后中心均保持原像素。另两次超程请求拒绝且输入未变化。2709 在定位检查退出。

## 3　单侧真实交界的小范围验证

面部皮肤内无法验证外轮廓收缩。因此仅给 DSC_2692 画面左侧一段清晰下颌指定[手工小选区](../local/checks/m34-contact-01/DSC_2692/selection.png)，选区固定绑定该原片 SHA-256，避开手指、头发、衣领和饰品。显式启用 selected_jaw、jaw_width = −2、left = 0。保留原分辨率细线保护。未授权的区域不能供插值取样。

[局部放大对比](../local/checks/m34-contact-01/DSC_2692/jaw-zoom.png) · [原图与差异](../local/checks/m34-contact-01/DSC_2692/face_slim.png) · [原始采样值、跳过与拒绝](../local/checks/m34-contact-01/summary.json)

- 第 6 点反向采样向量为 (−7.5432, −0.9422) px，其余 16 点不动。面积变化行列式 0.59891 至 1.40593，最大剪切 0.40685。9,126 个像素变化，其中 face_skin 1,950，明确允许的 body_skin 7,176。其余四类及五官、受保护细线、选区外、Alpha、非全不透明像素和新增端点均为 0。变形 0.2456 秒，重放 1.067 秒，逐像素一致。
- 独立测量可见下颌阴影。以该图裁切左上 (2971,1972) 为原点，在横坐标 278 至 347 每 3 px 取一条亮度剖面。沿近似法线搜索正负 28 px，间隔 0.25 px，用平滑后的最大亮度梯度定位。24 条中 13 条内移、9 条未变、2 条反向 0.25 px。中位内移 0.5 px，最大内移 5.75 px。阴影可能混入皮肤纹理、照明和其他边缘，此指标没有人工标注真值。
- 原第 6 点与这 24 个初始梯度峰最近距离约 51 px，说明控制点与可见线存在偏差。单点位移不能替代真实脸宽变化。2709 因侧脸拒绝，2718 未标注可靠交界而跳过。此阶段没有自动扩展至所有颈部皮肤。

## 4　感知、性能与候选方案

本机使用 NVIDIA RTX 2060 6 GB、ONNX Runtime DirectML 1.24.4、OpenCV 5.1.0、NumPy 2.5.5。几何测量为单次墙钟时间，包括参数检查、保护权重和原始输出计算，排除读图、加载模型、生成对比图和外部审计。nvidia-smi 对 0 号物理显卡每 100 ms 采样，报告整个显卡的已用 MiB，包含其他进程，可能错过短峰。DirectML 适配器编号为 1。基线、保守与交界的冻结几何试跑整卡采样峰值均为 86 MiB。几何在 CPU 运行。

[完整感知实测](../local/checks/m34-perception-01/summary.json)重新执行现有关键点、双尺度分割和蒙版处理，每图两次。2692 为 3.9273、2.4360 秒，2709 为 2.1864、2.1204 秒，2718 为 2.1244、2.6477 秒。仅第一次包括进程内首次模型会话创建。显存从 86 升至 326 MiB，后续峰值仍为 326 MiB。六次均与已有关键点精确相等、六类标签差异 0，复现一致性无法证明定位准确率。

| 方案 | 下颌、侧脸与遮挡 | 许可与部署 | 性能证据 |
|---|---|---|---|
| [RTMPose-s WholeBody ONNX](https://huggingface.co/RabbitDaisuke/RTMPose-Wholebody-onnx) 与 [Selfie 六类 ONNX](https://huggingface.co/senty-au/selfie_multiclass_256x256-ONNX) | 133 点取面部 68 点，下颌 17 点。人物全图缩至 192 × 256，轮廓粗，遮挡处可能错分 | 两个发行页标 Apache-2.0，沿用现有文件及校验。已通过 [DirectML EP](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html) 实测 | GPU 完整链路见上。本机没有执行 CPU 模型推理。Selfie 发行页的 CPU 数据只覆盖其模型 |
| [MediaPipe Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) | 478 个三维点，可以比较轮廓曲线与头部姿态。密点不提供发丝、遮挡或耳饰真值 | [源码](https://github.com/google-ai-edge/mediapipe) Apache-2.0。需另外核对具体 .task 权重许可。原生 Tasks 包不能当作现有 ONNX 直接使用 | 本机 CPU、GPU、显存均未测。应先验证 Windows 离线后端与目标设备支持 |
| [3DDFA_V2](https://github.com/cleardusk/3DDFA_V2) | 3D 形变模型支持大角度拟合，隐藏侧推断需配合可见性判定 | 源码 MIT，提供 ONNX 路径。涉及的 [BFM 数据及模型许可](https://faces.dmi.unibas.ch/bfm/main.php?nav=1-2&id=downloads) 需单独核对，存在非商业限制。未验证 DirectML 算子 | [论文](https://arxiv.org/abs/2009.09960)报告单 CPU 核超过 50 fps，场景与本机全流程差异大。GPU 和显存未测 |
| [FLAME](https://flame.is.tue.mpg.de/) | 参数化头模可描述头部姿态和下颌，需要另配图像定位和拟合，遮挡处需可见性权重 | FLAME 2023 Open Model 标 CC BY 4.0，旧版本、纹理、拟合器源码及权重需分别核对。没有直接接入当前 ONNX 的完整链路 | 未定义拟合器，无法给出同口径 CPU、GPU、显存结果 |

现阶段沿用现有 ONNX。未新增依赖、模型、CUDA 或前端开关。后续若要引入网格，优先考虑单独对照 Face Landmarker。应先标注更多身份及姿态的可见下颌线、遮挡与耳饰，再对照法线距离、误放行率、保护区差异、冷暖延时和显存。许可和推理后端都确认后才适合试装。眼下没有候选模型的同机 A/B 或人工轮廓误差排名。

- pose.onnx 为 RTMPose-s WholeBody 133、256 × 192、FP32，SHA-256 为 `0dd72a9932d5f6eb539d02b3f5825e2ac5c15aeada5c0ff2dd9d5b34ab4103e8`。
- selfie.onnx 为 Selfie Multiclass 256 × 256 ONNX，SHA-256 为 `35ec1ecd9ee7f85073c99c00020b7f6751b69506eeacf683bc8665f6117f85b0`。
- 原历史定位报告只记 RTMPose 名称。旧数据依靠当前文件哈希与本次重新推理比对，无法追溯证明当时使用的文件。新定位报告会附上模型哈希。重放包保留 pose_hash_in_report 区分。

## 5　复现、失败与验收边界

从 cv-retouch 目录执行，依赖本地三张原片和对应 M1.7.1 冻结数据。所有试跑指定新目录。perception 需要现有 RTX 2060 DirectML 环境。现场集成检查使用临时数据库和回环服务，结束后保留检查摘要，临时原尺寸导出随临时工程回收。

```powershell
$py = ".\local\env\.venv\Scripts\python.exe"
$tag = Get-Date -Format "yyyyMMdd-HHmmss"
foreach ($stage in "baseline","guarded","probes","contact","perception") {
    & $py -B -X utf8 src/scripts/benchmark_face.py --stage $stage --out "local/checks/$tag-$stage"
}
& $py -B -X utf8 tests/check_face_live.py "local/checks/$tag-live"
& $py -B -X utf8 -m unittest discover -s tests -p test_face_slim.py -v
& $py -B -X utf8 -m unittest discover -s tests -v
```

[单元测试](../tests/test_face_slim.py)的 11 项与[全量回归日志](../local/checks/m34-01-suite.log)的 188 项均通过。包含恒等、上下界、步长、版本、左右、低置信度和遮挡、毛发衣饰保护、Alpha、剪切中止、分辨率、分块、选区约束、超程、模型与蒙版失配、缓存、过期版本、撤销和重做。单独调用 face_replay.py 对 2692、2718 常规包及 2692 交界包逐一校验，三次输出 SHA-256 均与原始实测记录相符。另检查两篇文档的本地链接和 JSON 示例、12 个脚本的语法、--describe 与参数表的一致性，以及最终摘要中的保护区、Alpha、端点和重放记录。交界实验的 scope.png 是原面部基准，selection.png 是手工选区，实际执行蒙版见 face-replay/scope.png。

[真实工作台回环检查](../tests/check_face_live.py)的[结果](../local/checks/m34-live-03/summary.json)及[审阅指标](../local/checks/m34-live-03/profile.json)验证 2692 工作本、PNG 回读、冻结包、局部层、替换、撤销、重做、局部重放、M1.4 导出与 replay、交界层替换及撤销。工作台合成底图改变 36,911 像素，保护、外部、Alpha 和新增端点改动为 0。没有在用户工程执行写操作。

失败和中间样本保留在 local/checks 中。

- [首次基线](../local/checks/m34-baseline-01/summary.json)的三次 liquify 传入了 NumPy 标量，校验拒绝，修正为 Python float 后重测。初次斜向插值邻域过严，改为先收缩取样范围、再计算保护距离。
- [第一轮](../local/checks/m34-guarded-01/summary.json)和[细线保护后](../local/checks/m34-guarded-02/summary.json)为开发记录。早期包的参数表摘要与最终版本不同，请使用 guarded-03 和 contact-01 重放。交界预试的[检查图](../local/checks/m34-contact-pilot-01/view.png)显示被锁定的亮暗边缘，预试 24 条剖面中位内移仅 0.125 px，手工扩展上部允许皮肤后为 0.5 px。
- 第一次[回环检查](../local/checks/m34-live-01/profile.json)在单层冻结时漏记 count 抛错，修复后[第二次](../local/checks/m34-live-02/summary.json)通过，第三次增加了真实 M1.4 重放。合成遮挡测试最初把整个目标区封死，触发了预期的拒绝，后续分为完全遮挡拒绝和局部保护不变两组。超程失败、侧脸与未标注样本均单列。

待人工在原尺寸与正常观看尺寸审片。逐项确认身份、左右脸比例、眼线和唇缘、原有妆容、毛孔与细纹、发丝交叉、耳饰、指尖、衣领、背景直线及透明边缘。检查是否出现断线、重影、接缝、拉伸或曲率突变，尤其注意单侧下颌过渡及几乎看不出变化的样本。几何检查只能阻止已识别的风险，无法自动证明所有视觉问题均不存在。尚未获得人工认可。
