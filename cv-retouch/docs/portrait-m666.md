# M6.6.6 面部光影与脸颈协调（试验）

[开发任务](../prompts/portrait_m666.md) · [光影算法](../src/changzhao/portrait/finish_m666.py) · [受限执行](../examples/worker_m666.py) · [批处理](../examples/batch_m666.py) · [像素审计](../examples/audit_m666.py) · [一致性检查](../examples/compare_m666.py) · [专项测试](../tests/test_finish_m666.py)

本步骤在 [M6.6.5](portrait-m665.md) 的均衡档上处理脸部皮肤。若上游没有修正颜色，则沿用已核验的上游基准。颈部只用于取样。工作台默认参数、人工祛瑕选点和成片目录保持不变。

## 复现

在 `cv-retouch` 目录运行，使用项目虚拟环境和已配置的 DirectML 模型。当前示例明确选择 RTX 2060。从原片开始和复用工程是两种入口。下面的路径对应本次本地复测。

~~~powershell
$py = '.\local\env\.venv\Scripts\python.exe'
& $py -I -B -X utf8 examples/batch_m666.py --input local/projects/20261226-M642-multiscale/inputs/album_92_1ad09156.jpg --subject 1
& $py -I -B -X utf8 examples/batch_m666.py --previous local/projects/20261230-M665-color-03
& $py -I -B -X utf8 examples/compare_m666.py local/projects/20261230-M666-finish-05 local/projects/20261230-M666-finish-06
~~~

每次试修都新建工程。复测时把最后一行的两个路径换成本次单图和批量命令打印的工程目录。比较脚本按原片摘要、人物编号、脚本版本和光影模式匹配唯一记录，核对三档解码像素、连续修正场、颈部蒙版、目标色差及重放。仅当批次也选中该记录重放时，结果中 `batch_replayed` 为真。

- 多人照先看上游的 `subjects.png`。颈部有手、毛领、彩光或反射时，可加 `--light-only` 禁用脸颈调色。
- 打开新工程的 `work/evaluation.json`，按 `rows[].folder` 找到 `result/portrait_{light,balanced,editorial}.png`。零改动档位沿用基准。
- `proofs/` 展示面部，`crops/` 展示原尺寸细节。两者均依次为上游基准、轻柔、均衡、加强。`references/` 的青色为面部核心，橙色为候选颈部区域。橙色不代表已经用于调色。

## 方法与边界

在受保护的皮肤内估计低频光照，优先轻提已有亮面，给深阴影和高光留出余量。对调整量做平滑和斜率限制，按实际 8 位量化结果检查细节变化。眼下与法令纹预留区、疑点、五官、其他人物和半透明位置受保护。三档系数为 0.38、0.70、1.00。

颈部候选受下巴方向、两种裁切的身体皮肤分割、亮度、纹理和连通面积限制。在双方曝光重叠的范围比较 R−G、G−B 中位数。仅取差值的 23%，各色差轴上限为 2 级。皮肤分割仍可能把手指当成颈部，无法仅凭置信度保证解剖位置正确。

## 2026-12-30 验收

M6.6.5 提交 `52c9b17` 加本版代码，冻结的 M6.6.6 执行脚本摘要为 `21a58867b82dd26c14ec424eba6485e53f5b8dd9b031e538c7b19229c8a0d611`。全量回归 511 项通过，其中 11 项为本版算法专项。44 张原片共 48 条选人记录，沿用上游 26 条跳过，22 条进入处理。新批次与历史批次 04 的 evaluation.json 摘要一致。第 041 条的独立单图、批量和各自重放结果一致。

| 档位 | 输出 | 发生调色 | 单通道本步最大 / 累计最大 | 核心区平均提亮的记录中位数 | 保护区新增改动 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 轻柔 | 22 | 3 | 4 / 10 | 1.16 | 0 |
| 均衡 | 22 | 4 | 7 / 12 | 2.21 | 0 |
| 加强 | 22 | 4 | 10 / 14 | 3.17 | 0 |

### 脸颈采样复核

| 记录（均为人物 1） | 采样图观察 | 同曝光色差距离，基准 → 均衡 |
| --- | --- | ---: |
| [012 · photo19](../local/projects/20261230-M666-finish-06/work/references/012-skin12.png) | 颈带上方的亮面，避开下巴最暗处 | 7.21 → 7.21 |
| [022 · photo50](../local/projects/20261230-M666-finish-06/work/references/022-skin22.png) | 下颌投影与红色衣领之间，留意阴影边界 | 7.62 → 6.71 |
| [037 · album_89](../local/projects/20261230-M666-finish-06/work/references/037-skin37.png) | 浅色发束之间的窄区，有细发穿过的风险 | 12.81 → 12.21 |
| [041 · album_92](../local/projects/20261230-M666-finish-06/work/references/041-skin41.png) | 项链上方，接近光影分界，未见大块饰品混入 | 8.49 → 8.49 |

均衡档四条记录都有像素发生调色，只有两条的中位数距离下降。该距离无法证明审美改善。其余 18 条只调整光影。以下为各类跳过原因和抽查记录。

- 皮肤不足 9 条。002 颈部被遮挡。
- 光照差异大 4 条。013 颈部在下巴阴影内。
- 混色或差异过大 3 条。[026 · DSC_2692](../local/projects/20261230-M666-finish-06/work/references/026-skin26.png) 的候选包含手指。本次跳过调色，后续仍需保留为遮挡反例。
- 曝光无交集 1 条。039 仅在衣领中间找到偏暗皮肤。
- 颜色已接近 1 条。046 的手靠近颈部，候选范围很窄。

建议把脸颈协调保留为可选项，遮挡或混光时先查看采样图。检查过的裁片没有明显大块误改，仍需摄影师按成片用途判断是否值得开启。

[回归日志](../local/checks/m666-20261230-220430/regression.log) · [单图报告](../local/projects/20261230-M666-finish-05/work/evaluation.json) · [批量报告](../local/projects/20261230-M666-finish-06/work/evaluation.json) · [一致性记录](../local/checks/m666-20261230-220430/parity.json)
