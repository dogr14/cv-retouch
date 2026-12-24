# M3.5 可见下颌线与网格定位

**审美验收待确认。** 两张照片的局部轮廓更贴近可见明暗边缘，但只有一张通过变形前检查，实际内移仍小。保留 [M3.4 默认行为](natural-face-m34.md)。[英文任务书](../prompts/jaw_line_m35.md) · [实测原始数据](../local/checks/m35-mesh-02/summary.json)

## 同片对照

首先重放 DSC_2692 的旧交界选区，原始像素哈希不变。第 6 点距最近的采样峰 51.18 px，24 条剖面的内移中位数 0.5 px。下表重新用采样峰到各自轮廓折线的最近距离作对照，取 24 个距离的中位数。图中橙线为原始 68 点中的下颌段，青线为 478 点中的下半脸，绿色为测量剖面的亮度梯度峰。

| 原片 | 68 点距离 px | 网格距离 px | 变形结果 |
|---|---:|---:|---|
| [2692](../local/checks/m35-mesh-02/DSC_2692/contours.png) | 48.12 | 2.79 | 两版均允许，人物右侧 |
| [2709](../local/checks/m35-mesh-02/DSC_2709/contours.png) | 未测 | 未测 | 侧脸 broad，仅研究定位，禁止变形 |
| [2718](../local/checks/m35-mesh-02/DSC_2718/contours.png) | 47.22 | 10.85 | 旧点 10 未覆盖，新版未找到连续可见边缘，输入均未改变 |

2692 沿用原有测量剖面和手工选区。2718 绑定自身原片哈希，在画面右下颌独立指定选区，沿法线搜索正负 40 px 内的最强绝对梯度。阴影峰受光线、纹理和遮挡影响，局部距离不能当作整脸标注精度。2709 即使检测到人脸也不能可靠确定遮挡侧。

[2692 原方案](../local/checks/m35-mesh-02/DSC_2692/v1.png) · [网格方案](../local/checks/m35-mesh-02/DSC_2692/v2.png) · [2718 失败记录](../local/checks/m35-mesh-02/DSC_2718/checks.json)。图从左至右为输入、处理结果、绝对差放大 5 倍。

| 2692 同选区、jaw_width = −2 | face_slim/1 | face_slim/2 |
|---|---:|---:|
| 几何与保护耗时，秒 | 0.3506 | 0.4473 |
| 原始内移中位数，px | 0.5 | 0.625 |
| 内移、保持、反向剖面数 | 13、9、2 | 13、10、1 |
| 最大反向采样位移，px | 8.2083 | 8.2083 |
| 行列式最小至最大 | 0.599 至 1.406 | 0.613 至 1.394 |
| 最大剪切 | 0.407 | 0.393 |
| 面部 / 相邻皮肤改变像素 | 1950 / 7176 | 2115 / 7127 |

新版第 13 条剖面报告 13 px，超出采样场位移范围，标为不可靠。复查时原图局部峰在 6 和 13.75 px，处理后峰在 8.5 和 19 px，最强峰从前者跳到后者。汇总保留全部读数，不能把 13 px 当作真实收缩。新版同时改变了锚点和推移方向，无法把视觉变化全部归因于模型。没有为追求更大数值放宽蒙版。两版的五官检查区、细线保护区、头发、衣物、饰品、背景、选区外、Alpha、非全不透明像素和新增端点变化均为 0。手指也属身体皮肤，仍须通过选区及审片排除。

## 可选模型与版本

复用 RTMPose 进行首轮定位和眼线校正，保留原六类分割。新增 [senty-au 的 MediaPipe ONNX 转换权重](https://huggingface.co/senty-au/face_landmarks_detector-ONNX/tree/337d58218b5b1cc597ca3c67360880b920f6ce7b)，来自 [Google Face Landmarker](https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker) float16 v1 中的关键点子模型，opset 17。发布者标注 © Google LLC，Apache-2.0。[轮廓拓扑来源](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/python/solutions/face_mesh_connections.py) · [固定版本、来源及 SHA-256](../config/face_mesh_478.json)。本地文件 local/models/face-landmarks-478.onnx，4,920,995 字节，校验通过。许可证文本沿用 local/models/LICENSE-Apache-2.0.txt。无新增 Python 依赖。重建时按清单的 source、/resolve/、revision、/、path 拼接下载地址，验证哈希后放到指定文件名。模型文件位于本地忽略目录。

RTX 2060、DirectML、禁止 CPU 推理回退。首次 GPU 记录 222 个节点事件。三张原图各执行 4 次，网格首次调用 2492.6 ms，其余 11 次 27.3 至 51.4 ms，包括对齐裁切和会话调用，不含文件读取、原 RTMPose 与分割。100 ms 间隔的整卡采样从 248 升至 306 MiB，短时调用可能漏峰。几何计时单列，线上还需原片读取、验证与缓存管理。

## 调用与回滚

沿用 [M3.4 下颌小选区和 Agent 命令](natural-face-m34.md)。明确保存一段可见面颈交界，避免手指、发丝和饰品。以下示例需替换选区编号。保持当前版本即可沿用旧算法，已提交层可撤销或停用。

```json
{
  "pipeline":"portrait/1",
  "scope":{"selection":"<该照片的64位选区编号>"},
  "steps":[{"op":"face_slim","version":"face_slim/2","boundary":"selected_jaw",
            "adjust":{"jaw_width":-2,"left":0}}]
}
```

--describe 中的 face_slim_mesh 为新版注册表。仅支持 jaw_width 和左右权重，范围、步长、恒等值与 [v1](../config/face_slim_v1.json) 相同。每侧名义距离为脸宽乘请求百分比的一半，再乘权重。沿局部法线运动，负值向内。第 6、10 点只用于限定侧别和搜索范围，实际控制点见 controls.xy。常规参数和笔迹仍使用 v1。新版从冻结的 21 个下半脸网格点中选取连续同极性边缘，要求有足够亮度差、取样余量和可信原定位。拒绝时不写成片。在线计算需要模型，导出重放包只读冻结数据。

## 复现与检查

在 cv-retouch 目录执行。前两条实测命令使用独立新目录。工作台检查只写临时工程。

```powershell
$py = ".\local\env\.venv\Scripts\python.exe"
$tag = Get-Date -Format "yyyyMMdd-HHmmss"
& $py -B -X utf8 src/scripts/benchmark_jaw.py --out "local/checks/$tag-mesh"
& $py -B -X utf8 tests/check_face_live.py "local/checks/$tag-live" --mesh
& $py -B -X utf8 tests/check_face_live.py "local/checks/$tag-proof" --mesh-proof
& $py -B -X utf8 src/scripts/face_replay.py --bundle "local/checks/$tag-mesh/DSC_2692/v2-replay" --input local/inputs/DSC_2692.png
& $py -B -X utf8 -m unittest discover -s tests -v
```

- [全量回归](../local/checks/m35-01-suite.log) 203 项通过，含 [新版专项测试](../tests/test_jaw_mesh.py) 的无效证据、低置信度、平坦皮肤、作用方向、版本与重放。
- [临时工程](../local/checks/m35-live-01/mesh.json)验证 v2 替换、合成、撤销与重做。旧版工作本、导出、局部冻结、M1.4 重放仍通过。[新版独立工作本实测](../local/checks/m35-proof-01/summary.json)审阅、全尺寸 PNG 回读和重放与临时工程的 v2 图层像素哈希完全一致。工作台合成输入与裸原片不同。另校验本文本地链接、计划格式和相关脚本语法。
- 2692 两版 127 与 512 像素分块一致，冻结包逐像素重放。将网格模型路径指向不存在的位置再次验证 M3.4 常规、交界及新版交界包，三组哈希均相同。[第一轮定位记录](../local/checks/m35-mesh-01/summary.json)保留，初版 samples 字段混用了采样点和显存计数，最终记录改为 profile_xy。
- 人工审片待确认。请检查下颌曲线、毛孔拉伸、细发与耳饰、指尖和颈部过渡。仅两段局部测量，一张有效变形，仍缺多人及不同发型样本。后续优先改进双峰剖面的对应和弱对比下的拒绝判断。
