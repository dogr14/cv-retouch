# M3.8 下颌连续位移实验

**人工审美待确认。** 固定 M3.7 的原片、选区、冻结模型和参考线，单独测试 face_slim/5。DSC_2692 原片的连续位移范围扩大，DSC_2721 原片不变。DSC_2692 在工作台精修底图上的 v4 与 v5 输出哈希也相同。保留原默认版本。

[英文任务书](../prompts/jaw_coverage_m38.md) · [原片对照与位移曲线](../local/checks/m38-coverage-01/coverage.png) · [数据与失败案例](../local/checks/m38-coverage-01/summary.json) · [测试日志](../local/checks/m38-01-suite.log)

## 原因和处理

两条参考线各 33 个采样点都在选区内。v4 的细线保护分别命中 13 和 12 个点，叠加边缘收缩后可移动的区域进一步缩小。DSC_2692 沿颈部到下颌出现先缓慢变暗再变亮的宽阴影。DSC_2721 部分位置从衣物标签直接变成面部，缺少连续面颈皮肤证据。后者继续保留保护。

[感知脚本](../src/scripts/jaw_shadow.py)只允许从 v4 已确认的连续段向相邻射线延伸。每端沿网格弧长上限复用 v4 最短连续段长度，即脸宽 3.5%。每条射线仍须通过面颈分割、显式选区和不透明度检查。新增条件要求暗谷在颈侧、半深度宽度至少 5 像素且不小于约 20% 的采样半径，深度小于后续亮度上升的 45%，单像素亮度跳变小于上升的 24%。谷底后继续检查 v4 的色差、反转和渐亮条件。遇到不合格射线即停止。未改变几何、采样足迹、极值拦截或模型。阈值仅在这一组样本上探索过，平滑深色遮挡仍可能与阴影混淆。

## 原片对照

与 [M3.7](jaw-shadow-m37.md) 同一参考线、同一法线和 9×9 纹理块，按 0.25 px 步长搜索 ±10 px。连续长度以最长一段达到阈值的点数表示。没有点触及搜索上限，也没有测到向外位移。参考线只覆盖手工选定的一段皮肤。

|原图|版本|连续 ≥0.25 px|连续 ≥1 px|中位数|峰值|
|---|---|---:|---:|---:|---:|
|[2692](../local/checks/m38-coverage-01/DSC_2692/selected/v4-v5.png)|v4|15/33|12/33|0|6.25 px|
|2692|v5|21/33|19/33|2.25 px|7 px|
|[2721](../local/checks/m38-coverage-01/DSC_2721/selected/comparison.png)|v4 和 v5|11/33|10/33|0|3.75 px|

探索时直接加入宽阴影候选可达到 22/33。限制延伸距离和起点后最终为 21/33。2692 中 99 个原细线像素被重新分类，其中 53 个实际变化，全图共变化 10636 个像素。2721 重新分类 3106 个，其中 1397 个变化，全图共变化 6726 个像素，与 v4 字节一致。两图五官、选区外、保留细线、头发、衣物、背景、饰品、人工禁动区、非全不透明区、Alpha 和新增极值均为零变化。雅可比行列式范围 0.638–1.34952，最大剪切 0.34885。原尺寸渲染分别为 272 ms 和 632 ms，复用冻结感知，整卡采样峰值分别为 58 和 0 MiB。与工作台检测并行运行，单次计时和显存无法归因到模型推理。

2709 侧脸提前退出。2718、2710 双侧，2713 和 2721 另一侧仍无连续可见交界。[2729](../local/checks/m38-coverage-01/DSC_2729/selected/refused.png) 新增通道极值像素由 328 增至 330，继续拒绝写回。7 个失败选区验证原像素未变。两个成功选区验证 127 像素分块、v4 历史重放和 v5 离线重放。

## 工作台与复现

[实际工作台输入的对照](../local/checks/m38-proof-02/coverage.json)使用 Notebook 导出包中的精修底图与冻结选区。在 DSC_2692 上，两版均有 15/33 个点连续内移，12/33 个点至少移动 1 px，峰值 6.25 px，重新分类 0 像素，改变 9957 像素。两版输出哈希相同。原片上的提升没有在精修底图上复现。下一步应定位精修前后哪些射线失去连续证据，先验证可重复性，再考虑调整保护条件。

[参数注册表](../src/scripts/face_slim.py)由 agent_notebook.py --describe 的 face_slim_extended 返回。复用 [v4 调用示例](jaw-shadow-m37.md)，仅将独立计划中的 version 改为 face_slim/5。jaw_width 为脸宽百分比，范围 −3 到 3，步长 0.25，恒等值 0，正值向外，每侧分配一半。left 和 right 为人物自身左右参与百分比，范围 0 到 100，步长 1，100 保持原强度，0 停用。仍需保存 selected_jaw 所用的局部选区。可撤销图层或复用旧版本计划。没有新增界面或依赖。

在 cv-retouch 下用新目录复现。保留 M3.6 与 M3.7 实测输入。绘图使用 Windows 微软雅黑字体。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -B -X utf8 src/scripts/benchmark_shadow.py --compare-v4 local/checks/m37-shadow-02 --out local/checks/m38-repeat
& $py -B -X utf8 tests/check_face_live.py local/checks/m38-repeat-proof --extended --mesh-proof
& $py -B -X utf8 tests/check_face_live.py local/checks/m38-repeat-live --extended --mesh
& $py -B -X utf8 -m unittest discover -s tests -v
```

全套 215 项测试通过，包括新增的宽阴影与细线、延伸距离与空隙、版本注册与参数检查。[工作台](../local/checks/m38-live-01/mesh.json)完成图层撤销重做、局部冻结重放和 M1.4 导出重放。[Notebook](../local/checks/m38-proof-01/summary.json)预览、PNG 和冻结重放一致。仍需人工核对弧线两端过渡、皮肤纹理、手指和发丝边缘、妆容与身份保持。
