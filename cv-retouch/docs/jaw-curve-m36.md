# M3.6 连续下颌线实验

**人工审美待确认。** 7 张实拍中，1 张侧脸提前退出，6 张共试了 9 个手工局部选区，只有 DSC_2692 的一段通过。这个实验可用于对比局部变形，暂不适合默认批处理。[英文任务书](../prompts/jaw_curve_m36.md) · [对比图](../local/checks/m36-comparison.png) · [全部原始数据和失败记录](../local/checks/m36-curve-01/summary.json)

## 改动与调用

沿用 [M3.5](jaw-line-m35.md) 的冻结网格、M1.7.1 分割、保护和拒绝条件。未增加模型、依赖或前端控件。旧计划无需迁移。计划单独运行，先在工作台保存明确可见的面颈皮肤交界，避开发丝、耳饰、手指、衣服及背景。以下示例只调整人物右侧。请使用当前照片已有的选区 ID。

```json
{
  "pipeline":"portrait/1",
  "scope":{"selection":"<当前照片的64位选区编号>"},
  "steps":[{"op":"face_slim","version":"face_slim/3","boundary":"selected_jaw",
            "adjust":{"jaw_width":-2,"left":0}}]
}
```

[参数注册表](../src/scripts/face_slim.py)由 agent_notebook.py --describe 的 face_slim_curve 返回。jaw_width 的单位为脸宽百分比，范围 −3 至 3，步长 0.25，恒等值 0。每侧取名义宽度的一半，沿局部法线推移，正值向外。left、right 为各侧参与百分比，范围 0 至 100，步长 1，恒等值 100。未镜像照片中的人物左侧位于画面右边。其他参数与推移笔继续使用 v1。

将计划保存为独立 JSON，按 [Agent 调用与处理记录](natural-face-m34.md) 的命令替换 --plan 或 --face-slim 后的路径。工作本先只读预览。可撤销、重做或停用图层，回滚到 v2 时使用原选区和原版本号。网格步骤只接受显式选区。遇到拒绝时保留原图，不自动改跑旧算法。

[定位](../src/scripts/jaw_mesh.py)从 v2 最佳点所在的同一段连续可见轮廓中取 3 至 9 个锚点，拒绝过短、法线突变、跨越独立保护区域和双侧重叠。每侧的紧支撑核半径为脸宽 19%，对法线加权归一化，避免逐点相加放大变形。每侧按独立请求量和到保护区的距离平滑限幅，只重采样一次。原有双线性插值、Alpha、几何雅可比、剪切与选区检查继续生效。单侧不连通的其他选区被固定。

## 同一选区的对照

DSC_2692 原尺寸 5504 × 8256，复用 M3.5 的输入、网格、选区、jaw_width = −2、left = 0，v2 输出与旧记录 SHA-256 相同。24 个剖面中有 7 个中心落在保护区。8 个连续控制点位于同一段近直线，方向近似相同。

| 检查 | [单点 v2](../local/checks/m36-curve-01/DSC_2692/selected/v2.png) | [只换控制场](../local/checks/m36-curve-01/DSC_2692/selected/curve-only.png) | [多点和独立过渡 v3](../local/checks/m36-curve-01/DSC_2692/selected/v3.png) |
|---|---:|---:|---:|
| 锚点个数 | 1 | 8 | 8 |
| 纹理内移中位数 px | 1.000 | 1.000 | 1.625 |
| 相邻位移二阶差分均方根 px | 0.648 | 0.648 | 0.459 |
| 原亮度峰内移中位数 px | 0.625 | 0.625 | 1.250 |
| 最大反向采样位移 px | 8.208 | 8.208 | 7.761 |
| 最大剪切 | 0.393 | 0.430 | 0.344 |
| 行列式范围 | 0.613 至 1.394 | 0.573 至 1.403 | 0.650 至 1.343 |
| 改动像素 | 9,242 | 9,140 | 9,883 |
| 冻结后几何与保护，秒 | 0.2551 | 0.2409 | 0.2427 |

中间列只作隔离实验，保留旧羽化，不发行对应配方。单独换控制场没有改善这组剖面。改动集中在过渡段。新结果相对旧版的纹理二阶差分均方根下降约 29%，描述了这 24 个采样点的变化，不能证明真实脸宽缩小、身份稳定或多点适用于其他照片。单次计时不作速度排名。

纹理跟踪在每条原始剖面固定的亮度峰中心取 9 × 9 的 RGB 块，沿同一法线在正负 10 px 内以 0.25 px 间隔最小化平方差。已用合成平移验证方向和量纲。局部伸缩、模糊、重复纹理仍会造成偏差。亮度剖面第 13 条在三组中均发生了异常跳峰，原始 13 px 读数超出采样场上限，保留并标记。v3 同处纹理匹配为 3.25 px。初期二维搜索曾出现边界命中，改用固定法线，最终三组均未命中搜索边界。

v3 变化中，面部皮肤 2,354 px、明确允许的相邻身体皮肤 7,529 px。五官检查带、被保护的细线、发丝与衣饰标签、背景、选区外、非全不透明像素、Alpha 和新增 RGB 端点变化均为 0。[逐点报告](../local/checks/m36-curve-01/DSC_2692/selected/checks.json)包括原始读数、控制向量、保护区及像素哈希。原图路径和工作台合成路径的输入不同，应分别核对哈希。

## 失败与限制

| 原片 | 实际处理 |
|---|---|
| DSC_2709 | 侧转 broad，进入网格变形前拒绝 |
| DSC_2718 | 沿用原选区，另测对侧，均缺少连续可见边缘 |
| DSC_2710、DSC_2721 | 各试两侧，均拒绝 |
| DSC_2713、DSC_2729 | 各试一侧，均拒绝 |

原始 8 个拒绝选区在 v2 和 v3 都未改变输入。四张新增照片可查看[网格总览](../local/checks/m36-locate-01/compare.png)。有的局部存在较强阴影，细线保护也会锁住下颌本身，另有样本出现亮度先降后升。当前未放松保护。建议下一轮单独验证如何区分发丝、饰品与真实皮肤交界的阴影，先做局部标注，保留拒绝样本。早期半径取脸宽 12% 时触发了剪切或压缩中止，最终沿用 v2 的法线半径 19%。

人工审片仍需比对下颌外形是否自然、指尖和发丝是否拖影、皮肤是否拉伸、颈部明暗是否出现折线，并检查身份与妆容。原图中的手指属于 body_skin，标签检查不能证明手指完全不动。同组拍摄不能代表不同人物。

## 复现与已执行的检查

使用 cv-retouch 本地环境、[已登记的网格模型](../config/face_mesh_478.json)、7 张原片和 M3.5 对照目录。前三张读取已有冻结数据，另外四张通过原 GPU 链路重新定位。新建目录，禁止覆盖旧结果。M3.5 对照目录缺失时先按其文档运行 benchmark_jaw.py，将新目录传给 --previous。

```powershell
$py = ".\local\env\.venv\Scripts\python.exe"
$tag = Get-Date -Format "yyyyMMdd-HHmmss"
& $py -B -X utf8 src/scripts/benchmark_curve.py --out "local/checks/$tag-curve"
& $py -B -X utf8 src/scripts/benchmark_curve.py --plot "local/checks/$tag-curve" --out "local/checks/$tag.png"
& $py -B -X utf8 tests/check_face_live.py "local/checks/$tag-proof" --curve --mesh-proof
& $py -B -X utf8 tests/check_face_live.py "local/checks/$tag-live" --curve --mesh
& $py -B -X utf8 src/scripts/face_replay.py --bundle "local/checks/$tag-curve/DSC_2692/selected/v3-replay" --input local/inputs/DSC_2692.png
& $py -B -X utf8 -m unittest discover -s tests -v
```

- [实测程序](../src/scripts/benchmark_curve.py)记录整卡显存 100 ms 采样，冻结试验峰值 8 MiB，新增四张原片感知与处理阶段峰值 262 MiB。新增四张含原始推理、网格、模型校验及重复读图的准备时间依次为 5.879、4.799、4.922、4.596 秒。显存包含其他进程，短峰可能漏采。
- [专项测试](../tests/test_jaw_mesh.py) 8 项、[全量回归](../local/checks/m36-01-suite.log) 208 项通过。覆盖方向、强度边界、恒等、合成曲线、低置信度、透明区、孤立选区、拒绝、已知位移及离线重放。实际 127 和 512 像素分块比对一致。模拟网格文件不可用时，DSC_2692 的 v1、v2、v3 交界重放包均与各自记录一致。
- 临时工作台中[完整工作本、PNG 与离线回读](../local/checks/m36-proof-01/summary.json)和[局部层、撤销与重做](../local/checks/m36-live-01/mesh.json)结果哈希一致。未修改用户处理记录。
