# M6.4.2 多尺度人脸复核

[英文任务书](../prompts/stability_m642.md) · [批处理](../examples/batch_m642.py) · [复核算法](../examples/recover_m642.py) · [技术验收](../examples/evaluate_m642.py) · [人工标注](../examples/labels_m642.py)

### 运行条件与复现

使用项目 Windows 虚拟环境、已安装的 changzhao SDK、OpenCV FaceDetectorYN 和 RTX 2060。模型安装脚本从 [OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) 下载 YuNet 2023mar 权重和 MIT 许可证，已有文件保留。权重的 SHA-256 在安装和检测时核对。照片与标注仅在本地处理。

在 cv-retouch 目录执行。批处理需要通过验收的 M6.4.1 工程及其 32 个不同的原始输入。将 `$base` 改为本机基准工程路径，`$album` 改为本地相册路径，其中至少有 12 张内容互异且未出现在基准里的 JPG。相册由使用者单独保管。批处理会生成新工程并保留任务副本。独立重放仍依赖对应模型、引擎和解释器。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$base = 'local/projects/20261226-M641-stability-03'
$album = 'local/inputs/album'
& $py -I -B examples/install_yunet_m642.py
if ($LASTEXITCODE) { throw '模型安装失败' }
& $py -I -B -m unittest discover -s tests -p 'test_*m642.py' -v
if ($LASTEXITCODE) { throw '单元测试失败' }
$log = & $py -I -B -X utf8 examples/batch_m642.py $base $album
if ($LASTEXITCODE) { throw '批处理失败' }
$job = $log[-1]
& $py -I -B -X utf8 examples/audit_m64.py $job
if ($LASTEXITCODE) { throw '像素验收失败' }
& $py -I -B -X utf8 examples/evaluate_m642.py $base $job
if ($LASTEXITCODE) { throw '跨版本检查失败' }
& $py -I -B -X utf8 examples/labels_m642.py $job
```

### 处理范围

1. [试修入口](../examples/stability_m642.py)先执行 M6.4.1 流程。仅在定位或蒙版面积不足时启动复核。原始定位诊断保留在报告顶层，新检测数据在 recovery 下，实际合成区域以 roi_xyxy 为准。
2. [YuNet](../examples/detect_m642.py)使用 OpenCV 默认 CPU 后端。在预览图的 0、90、180、270 度方向分别使用 62.5% 和 100% 尺度。跨方向映回同一画面，不重合的检测框导致跳过。最高分至少 0.80，短边至少 32 个预览像素。
3. 回到原尺寸取头肩区域，使用 DirectML 重新估计关键点。要求眼距至少 25 个原图像素、置信度至少 0.60，并复核眼鼻与检测框的一致性。分别分割头肩和面部区域，皮肤概率取较低值，头发、服装、背景和饰品的合计概率取较高值。继续使用 M6.4.1 的重试五官保护、面积和输出限制。
4. 新旧组按输入文件 SHA-256 对齐。留出组从同相册剔除基准后按摘要排序取前 12 张，批处理开始前固定清单和任务脚本。同一人物、相似场景或再编码的照片仍可能出现。不能用这组结果推断跨摄影师泛化效果。
5. 通过 work/labels.html 按组和变化筛选。人工分别标注可见度、遮挡、处理判断和审美，关闭前导出 JSON。未检出仅表明模型缺少足够证据。没有人工真值前，不能计算误拒率或成片合格率。
### 2026-12-26 实测

工程 local/projects/20261226-M642-multiscale。45 轮技术验收通过，包含 44 张独立输入及一次 78 号重放。M6.4 系列 19 项测试通过。OpenCV 运行中提示新图引擎不支持目标设置，YuNet 使用默认后端，关键点与分割用 DirectML。

| 样本 | 候选 | 定位跳过 | 蒙版跳过 |
|---|---:|---:|---:|
| M6.4.1 基准 | 10 | 16 | 6 |
| M6.4.2 同组复测 | 18 | 13 | 1 |
| M6.4.2 留出组 | 5 | 4 | 3 |

原有 10 张候选的解码像素摘要完全一致。新增 1、14、15、18、19、20、23、50 号。14 张持续跳过中有 8 张存在不重合的检测框，3 张几何不一致，2 张框弱或偏小，1 张未检出。留出组 5 张候选中，2 张通过首轮，3 张通过多尺度复核。

已目视检查 8 张新增与 5 张留出候选的预览。建议复核 14 号脸部彩绘、15 和 50 号贴脸发丝、78 号细线、89 号遮眼发丝及 92 号眼下饰品。尚无人工审美标签，候选均未转入 final。
