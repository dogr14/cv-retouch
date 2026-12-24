# M3.7 下颌阴影与遮挡

**人工审美待确认。** 沿用 [M3.6](jaw-curve-m36.md) 的 7 张原图和 9 个固定选区。可重放的局部结果从 1 段增加到 2 段，新增 DSC_2721。两个选区各自的参考线都有过半采样点未测到位移。现阶段只用于指定区域预览，不建议默认启用。

[英文任务书](../prompts/jaw_shadow_m37.md) · [只读定位诊断](../local/checks/m37-diagnose-01/diagnostics.json) · [原尺寸实测与失败记录](../local/checks/m37-shadow-02/summary.json) · [自动化日志](../local/checks/m37-01-suite.log)

## 变化与限制

v3 拒绝的 8 段中，诊断时仅在定位环节临时去掉细线检测，5 段能找到连续候选点。DSC_2718 两侧仍太短，DSC_2721 另一侧的明暗方向冲突。诊断未用放宽后的保护生成成片。

[感知脚本](../src/scripts/jaw_shadow.py)沿用已有 478 点模型和 1024 分割。每侧沿四段下颌网格取 256 条法线，检查每条线上 33 个标签是否只从颈部皮肤过渡到面部皮肤。采样深度为脸宽的 4% 加分割单元半对角线，补偿网格量化。两侧判断结果随配方冻结。只在显式选区内，沿法线两侧各约 2.9% 脸宽检查 RGB 同向渐亮、反转、突变和色差，连续长度至少为脸宽的 3.5% 才能将部分细线重新归为阴影。其余保护、透明度遮罩及 v3 连续曲线保持原样。

这些阈值来自本组样本的探索，未做独立数据集验证。平滑的遮挡仍可能与阴影相似。手工多边形仅覆盖指定局部，不能证明整个轮廓或所有饰品都安全。v4 在写回之前额外拒绝任一变化通道变到 0 或 255 的情况，可能同时挡住已有高光的正常移动。未新增模型、依赖或界面。

## Agent 用法与回滚

在未镜像照片中保存人物右侧（画面左侧）可见的下颌与颈部皮肤交界选区。避开发丝、衣服、耳饰、手和背景。按 [工作台与回放](natural-face-m34.md) 的 --plan 流程执行下面的独立计划，将占位值替换成该照片的选区编号。

```json
{
  "pipeline": "portrait/1",
  "scope": {"selection": "<64位选区编号>"},
  "steps": [{"op":"face_slim","version":"face_slim/4","boundary":"selected_jaw",
             "adjust":{"jaw_width":-2,"left":0}}]
}
```

agent_notebook.py --describe 返回 [face_slim_shadow 注册表](../src/scripts/face_slim.py)。jaw_width 以脸宽百分比计，范围 −3 到 3，步长 0.25，0 为恒等，正值向外，两侧各分配名义宽度一半。left 和 right 以人物自身左右为准，分别为 0 到 100%，步长 1，100 保持原强度，0 关闭该侧。实际推移随局部保护衰减。拒绝时检查选区与遮挡，不自动切换版本。可在工作台撤销或停用图层，复用原计划时保留原版本。v1 笔迹、v2 和 v3 无需迁移。

## 实测

|原图与选区|结果|最大逆映射位移|参考线上向内移动点数及最大值|渲染耗时|
|---|---|---:|---:|---:|
|[2692](../local/checks/m37-shadow-02/DSC_2692/selected/comparison.png)|与 v3 同像素，改变 9883 像素|7.7605 px|15/33，6.25 px|251 ms|
|[2721](../local/checks/m37-shadow-02/DSC_2721/selected/comparison.png)|重新分类 3106 像素，其中 1397 改变，共改变 6726 像素|7.8246 px|11/33，3.75 px|331 ms|
|2709|侧脸提前拒绝|—|—|未进入渲染|
|2718 两侧、2710 两侧、2713、2721 另一侧|无连续可见交界，6 段拒绝|—|—|120–437 ms|
|[2729](../local/checks/m37-shadow-02/DSC_2729/selected/refused.png)|328 个像素触及通道极值，拒绝|—|—|180 ms|

对照图从左到右为原图、候选、五倍绝对差。参考线由原图预先标定，见 [2692](../local/checks/m37-shadow-02/DSC_2692/selected/reference.png) 和 [2721](../local/checks/m37-shadow-02/DSC_2721/selected/reference.png) 的青线，红色为独立保护检查区。每条线沿固定法线用 9×9 RGB 纹理块在 ±10 px 内以 0.25 px 搜索。两条线中位数均为 0，无点触及搜索上限。测量位置与 M3.6 不同，不能直接比较中位数。

两个候选的五官、选区外、头发、衣物、背景、饰品、非全不透明区、Alpha、保留的细线和手工保护区均无像素变化。新增极值为 0。雅可比行列式总范围 0.638–1.34952，最大剪切 0.34885。127 像素分块与离线重放逐像素一致。7 个被拒绝的局部选区均验证输入未改变。

首轮 m37-shadow-01 在 2729 的极值审计失败，未写该图成片。单独跟踪发现 328 处均为红通道变到 255，双线性邻域内已有饱和红色。加入写回前拦截后重新运行到 m37-shadow-02。耗时为单次 CPU 渲染，不含读取、冻结、审计和模型推理。复用冻结感知，整卡显存采样起始与峰值均为 8 MiB，不能用于估计在线推理成本。

## 复现与检查

在 cv-retouch 下保留 M3.6 实测目录及原片，输出使用新目录。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -B -X utf8 src/scripts/benchmark_shadow.py --previous local/checks/m36-curve-01 --out local/checks/m37-repeat
& $py -B -X utf8 src/scripts/face_replay.py --bundle local/checks/m37-repeat/DSC_2721/selected/face-replay --input local/inputs/DSC_2721.png
& $py -B -X utf8 -m unittest discover -s tests -v
& $py -B -X utf8 tests/check_face_live.py local/checks/m37-repeat-proof --shadow --mesh-proof
& $py -B -X utf8 tests/check_face_live.py local/checks/m37-repeat-live --shadow --mesh
```

实跑 212 项通过，含 [4 项新增测试](../tests/test_jaw_shadow.py)。另在模型目录不可用时重放 DSC_2692 的 v1、v2、v3 冻结包，均通过记录校验。DSC_2721 的 v4 命令行重放通过。[Notebook、PNG 与重放](../local/checks/m37-proof-02/summary.json)和[工作台撤销、重做](../local/checks/m37-live-01/mesh.json)的 DSC_2692 图层哈希一致。工作台完整流程在增加极值拦截前运行，拦截后复跑了 Notebook、全套单测与原尺寸实验。

人工审片仍需检查下颌弧线是否局部凹陷、阴影衔接、皮肤纹理、妆容、发丝和项链边缘。下一步先评估连续覆盖长度和可见效果，再决定是否扩大试用。
