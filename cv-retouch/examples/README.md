# 试修脚本

[精修首页](../README.md) · [环境与模型](../README.md#首次配置) · [文档索引](../docs/README.md) · [对应提示词](../prompts/README.md)

## 用自己的照片试修

需要在一份配方里开关六个步骤时，请看 [M6.7 统一试修](../docs/portrait-m67.md)。下面的独立脚本继续用于分阶段对照和历史复测。

安装本地 SDK，准备[人像分割](../docs/retouch.md)和[面部定位模型](../docs/protection-m643.md)。在 `cv-retouch` 目录打开 PowerShell，将下方路径改为自己的照片。

~~~powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$photo = '.\local\inputs\portrait.jpg'
& $py -I -B -X utf8 examples/batch_m664.py --input $photo
~~~

这个命令会从原片开始，按顺序完成主体定位、保护区检查和明暗调整。多人照若未确定主体，先查看本次的 `subjects.png`，再用 `--subject` 指定图中编号。

成功时末行给出 `work/evaluation.json` 路径。先看报告中的跳过记录，再查看 `proofs/` 的明暗分布和 `strengths/` 的三档对照。按 `rows[].folder` 找到对应的 `result/`，有变化的档位才会另存全尺寸 PNG。保留上游工程以便重放。

## 选择处理步骤

| 目的 | 运行入口 | 复用已有结果时的输入 | 核对结果 |
| --- | --- | --- | --- |
| [自然磨皮](../docs/portrait-m66.md) | [batch_m66.py](batch_m66.py) | M6.5.1 工程 | [同档对照](compare_m66.py) |
| [小脸阴影提亮](../docs/portrait-m661.md) | [batch_m661.py](batch_m661.py) | M6.6 工程 | [同档对照](compare_m661.py) |
| [局部祛瑕](../docs/portrait-m662.md) | [batch_m662.py](batch_m662.py) | M6.6.1 工程，先预览再选点 | [逐点检查](audit_m662.py) |
| [眼下与法令纹淡化](../docs/portrait-m663.md) | [batch_m663.py](batch_m663.py) | M6.6.1 工程 | [区域检查](audit_m663.py) |
| [面部明暗塑形](../docs/portrait-m664.md) | [batch_m664.py](batch_m664.py) | M6.6.3 工程 | [逐像素检查](audit_m664.py) |
| [局部肤色均匀化](../docs/portrait-m665.md) | [batch_m665.py](batch_m665.py) | M6.6.4 工程 | [色差与亮度检查](audit_m665.py) |
| [光影与脸颈协调](../docs/portrait-m666.md) | [batch_m666.py](batch_m666.py) | M6.6.5 工程 | [光影与颈部检查](audit_m666.py) · [一致性](compare_m666.py) |

除局部祛瑕外，上表各入口支持 `--input` 从单张照片开始，或用 `--previous` 指向对应的上游工程。M6.6.2 和 M6.6.3 都基于 M6.6.1，分开执行。M6.6.2 用位置参数接收工程路径，指定审片轮次、点位和强度后才会尝试修补。

## 其他入口

对同一批人像做[分阶段审片](../docs/portrait-m667.md)时，使用 [review_m667.py](review_m667.py) 打包已通过验收的 M6.6.6 工程，再用 [audit_m667.py](audit_m667.py) 复核原片、面部裁片和改动蒙版。

- **先检查人物和保护区**　[单图定位](single_m643.py) · [批量复测](batch_m643.py) · [操作说明](../docs/protection-m643.md)
- **复核皮肤疑点**　[疑点预览](spot_review_m651.py) · [人工选点](select_m652.py) · [审片方法](../docs/selective-m652.md)
- **编写 Python 任务**　[生成预览](agent_preview.py) · [图像感知](agent_perception.py) · [局部调色](agent_grade.py) · [匹配参考图](agent_match.py)

`agent_*.py` 示例需要通过[受限运行器](../docs/agent-runtime-m60.md)调用。`worker_*.py` 与同版本的算法模块由批处理入口组装，直接执行会缺少任务上下文。
