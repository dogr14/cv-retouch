# M3.4 自然瘦脸与液化 · face_slim/1

[英文开发任务书](../prompts/natural_face_m34.md) · [参数注册表](../config/face_slim_v1.json) · [示例计划](../config/natural_jaw.json) · [实测与选型](natural-face-results-m34.md)

**审美验收待确认。** 这是一组需要显式调用的实验步骤。最稳妥的起点是局部预览。旧的 liquify、reshape、beauty 和已有配方继续保留原行为，默认工作本、模型和前端没有切换。

- 常规模式在面部皮肤内轻推，保护真实外缘。在本轮两张正面照中，17 个原始轮廓点都保持不动。适合调整下颌内侧的纹理和明暗过渡，无法据此宣称脸宽缩小了 2%。
- 如需移动清晰可见的下颌线，可用下文的 selected_jaw 单独验证一段面部与颈部相接的区域。只在 DSC_2692 的一小段做过原图实测。阴影边缘内移中位数 0.5 px，仍需审片。没有针对头发、背景或透明剪影做补画。
- 需要现有 M1.7.1 精细分割、同源的基础报告、68 点和 detail 定位。侧脸、报告缺失、保护过多、轮廓不可靠会中止。报告缺失时，旧流程仍可使用。

## 在当前工程试跑

在 cv-retouch 目录运行 PowerShell。启动[工作台](../start-review.cmd)，打开精细版本。用实际端口、工程和照片 ID 替换示例。只读预览不会新增处理版本。

```powershell
$py = ".\local\env\.venv\Scripts\python.exe"
$photo = @("--project", "default", "--port", "8765", "--id", "<24位照片编号>")
& $py -B -X utf8 src/scripts/agent_notebook.py --describe
$v = & $py -B -X utf8 src/scripts/local_agent.py pipeline @photo | ConvertFrom-Json
& $py -B -X utf8 src/scripts/agent_notebook.py @photo --revision $v.revision --plan config/natural_jaw.json
```

工作本的 step-1 和 review 给出对比图、检查值与 metrics.face_slim。底图来自工程已确认的原尺寸合成。可加 `--cell review` 单独重算。该版本限定一个自然瘦脸步骤，不混跑其他几何步骤、推理选区或 prevent_clipping。保护层和已保存选区生效。工作本预览时已有同类层需先停用，避免双重变形。

在确认要写入处理记录时使用下面的命令。第一次添加一层，再次提交则在原位置替换该层并启用。每次提交都会保留旧版本。使用最新 revision，过期请求会被拒绝。退回原状态可撤销、停用或移除该层。

```powershell
$saved = & $py -B -X utf8 src/scripts/local_agent.py pipeline @photo --revision $v.revision --face-slim config/natural_jaw.json | ConvertFrom-Json
$undo = & $py -B -X utf8 src/scripts/local_agent.py pipeline @photo --revision $saved.revision --undo | ConvertFrom-Json
& $py -B -X utf8 src/scripts/local_agent.py pipeline @photo --revision $undo.revision --redo
& $py -B -X utf8 src/scripts/local_agent.py pipeline @photo --history
```

对应本机接口为既有的 POST /api/pipeline，工程前缀沿用工作台协议。请求包含 id、revision、action。action 为 face_slim 时再传 step，交界实验额外传 selection。undo 和 redo 直接使用原处理记录。提交一组笔迹为一个版本，若需逐笔撤销，按笔依次提交完整笔迹列表。

## 参数与笔迹

所有参数、笔迹都使用 face_slim/1。脸宽基准取校正方向后第 0 到第 16 点的像素距离，坐标编号从 0 开始。宽度值是双侧总请求量，每侧分一半，再乘各侧权重。正负号说明目标的可见方向，检查报告的 inverse_px 是从输出坐标回查输入坐标的向量，方向相反。实际位移会因羽化、保护和遮挡衰减。

| 参数 | 单位 | 闭区间 | 步长 | 恒等值 | 正方向 |
|---|---|---|---|---|---|
| face_width | 脸宽百分比 | −3 至 3 | 0.25 | 0 | 上面颊向外 |
| jaw_width | 脸宽百分比 | −3 至 3 | 0.25 | 0 | 下颌向外 |
| cheekbone_height | 脸宽百分比 | −1.5 至 1.5 | 0.25 | 0 | 外侧颧区上移 |
| chin_length | 脸宽百分比 | −1.5 至 1.5 | 0.25 | 0 | 下巴向下 |
| left、right | 双侧各自的百分比 | 0 至 100 | 1 | 100 | 提高本侧参与度 |

left 指人物左侧，未经镜像的正面照中对应画面右侧。左右权重只影响成对参数。下巴位于中轴。范围是实验上限，组合后仍须通过局部几何检查。每个百分比均用数值 1 表示 1%。

可将示例计划的 steps[0] 替换为下列结构。路径坐标仅说明格式，需基于对应照片的清晰皮肤取点。可参考[实测笔迹](../local/checks/m34-probes-01/DSC_2692/probes.json)中的 push 和 protected。

```json
{
  "op": "face_slim",
  "version": "face_slim/1",
  "adjust": {"jaw_width": -1, "left": 0},
  "strokes": [
    {"kind":"push","path":[[0.27,0.68],[0.275,0.68]],"radius":15,"strength":60,"feather":80},
    {"kind":"freeze","path":[[0.275,0.68]],"radius":5,"strength":100,"feather":60}
  ]
}
```

- 路径是按 EXIF 转正后全图的归一化 [x,y]，左上为 [0,0]，右下为 [1,1]。最多 16 条、共 64 点。push 至少两点，沿路径逐段在同一输入上叠加，作用后的总路程不得超过半径的 15%。freeze 可单点或连线，保护整个步骤，重叠处取更强的保护。
- radius 为脸宽的 4% 至 28%，步长 0.5，越大覆盖越广。strength 为 0 至 100%，步长 1，越大推移或保护越强。feather 为半径的 25% 至 100%，步长 1，越大过渡越宽。省略 strokes、空列表配合空 adjust，或笔迹强度为 0 时笔刷恒等。冻结笔本身不改变像素。

### 小范围下颌交界实验

仅用于肉眼可见、无发丝、手指、耳饰和衣领的下颌与颈部皮肤交界。先在[现有工作台](agent-workspace-m20.md)保存小选区，覆盖目标侧的第 6 或 10 点以及两侧皮肤，排除手指。body_skin 无法区分颈部与手部。选区需包含 face_skin 和 body_skin，两类有效选区总面积须小于脸宽平方的 14%。再在计划里使用该照片保存的 64 位选区 ID。以下为人物右下颌单侧示例。

```json
{
  "pipeline":"portrait/1",
  "scope":{"selection":"<该照片已有的选区 ID>"},
  "steps":[{"op":"face_slim","version":"face_slim/1","boundary":"selected_jaw",
            "adjust":{"jaw_width":-2,"left":0}}]
}
```

此选项仅支持 jaw_width 和左右权重，限制在第 5 至 11 点附近的窄带。缺少选区、任一启用侧的定位点无法移动、保护范围不足时拒绝。常规模式始终排除 body_skin。交界实验目录中计划使用独立蒙版摘要作为占位引用，工作台必须使用自己保存的选区 ID。

## 版本、导出与离线校验

1. 在尚未叠加自然瘦脸层的工作本上显式加 `--export-png`。通过全流程检查才写入新导出目录。除原有四个文件，还会在本地保存 face-replay 文件夹，含原尺寸合成输入 input.png、scope.png 和 face-slim.json。注意额外磁盘与人像隐私。仅预览不写这个输入副本。
2. 离线时无需启动服务或模型推理。检查版本、模型哈希记录、参数表、OpenCV、NumPy、输入像素和选区，重算并比对统计与完整像素 SHA-256。无 --out 只校验，指定新 PNG 路径才写验证图，拒绝覆盖。实测包不重复存放原片，需传 --input。
3. 已提交的局部层走原 M1.4 导出与 replay，随配方保存定位上下文、选区、笔迹和几何检查。已启用该层的合成图直接从处理记录导出，避免在工作本中再次施加同一层。

```powershell
& $py -B -X utf8 src/scripts/face_replay.py --bundle "<导出目录>\face-replay"
& $py -B -X utf8 src/scripts/face_replay.py --bundle local/checks/m34-guarded-03/DSC_2692/face-replay --input local/inputs/DSC_2692.png
& $py -B -X utf8 src/scripts/style_m14.py replay --recipe "<局部图层导出目录>\recipe.json" --input "<对应原片>" --out "<全新校验目录>" --full
```

[感知适配](../src/scripts/face_guard.py)核对原片、报告和模型，读取冻结关键点与分割。保护区域包括两眉、双眼、鼻唇凸包及 5.5% 脸宽的扩展，非全不透明像素，非授权语义区域，边界低色差高光及多尺度亮度残差形成的细线。这些是保护权重，不能保证识别全部妆容和发丝。

[几何步骤](../src/scripts/face_slim.py)复用 beauty_warp.Field 和 retouch_core.sample。仅计算局部反向采样场，留出插值邻域并按边界距离平滑衰减。共用同一原始 ROI，按 512 像素块进行预乘 Alpha 双线性重采样。全 ROI 的位移与导数仍驻留主存，超过 1600 万像素或单边达到 32767 的 ROI 会被拒绝。Jacobian 行列式必须在 (0.52,1.55) 内，交叉偏导之和的绝对值小于 0.55。这些是保守工程阈值，尚无审美标定。越界、采到保护区、局部过度压缩、剪切、保护像素或 Alpha 改动会中止并报告原因。背景重影、错分的细饰品和接缝仍须人工复核。

工作本对此步骤跳过历史证据和原尺寸中间图复用，已确认图层在读取时复核上下文。重放只读冻结数据，无法保证不同依赖版本、不同硬件上的浮点结果一致。模型哈希变更、版本或像素不一致时拒绝认定重放成功。回滚可直接停用新层，旧计划无需迁移。
