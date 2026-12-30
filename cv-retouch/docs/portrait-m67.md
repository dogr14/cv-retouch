# M6.7 统一人像试修

[打开本机审片页](../local/projects/20261230-M67-portrait-05/work/index.html) · [试修配方](../config/portrait_m67_trial.json) · [处理代码](../src/changzhao/portrait/) · [专项测试](../tests/test_portrait_m67.py)

M6.7 用一条命令完成选人、保护区检查、逐步试修和像素复核。每个有效人物按一份配方生成一个原尺寸候选。每次运行都会新建工程，原片、历史版本、镜序偏好和 `final/` 保持不变。

## 从原片或已有工程开始

在 `cv-retouch` 下使用[本地 SDK 和模型](../README.md#首次配置)。新照片使用 DirectML 定位人物，颈部采样也依赖 GPU，沿用项目已验证的 RTX 2060 环境。下列命令按需要分别运行，原片路径可替换。

~~~powershell
$py = '.\local\env\.venv\Scripts\python.exe'
& $py -I -B -X utf8 -m changzhao.portrait --input local/inputs/DSC_2692.png
& $py -I -B -X utf8 -m changzhao.portrait --input local/inputs/DSC_2692.png local/inputs/DSC_2713.png
& $py -I -B -X utf8 -m changzhao.portrait --previous local/projects/20261227-M661-skin --inspect-neck
~~~

- `--input` 可接收多张原片。选人不确定时先看「查看选人」，再对一张原片加 `--subject` 和对应的正整数编号。不同照片分别选人。
- `--previous` 接受已审核的 M6.6.1 或本版 M6.7 工程，复用冻结的选人和保护区，重新计算每步效果。可用 `--row 21` 只跑列表第 21 条。**新工程从 1 重新编号**，`input_row` 记录上游行号。
- `--inspect-neck` 只生成颈部采样预览。默认关闭。手指、衣领、假发和阴影都可能混入候选，须查看实际采样。
- 结束时打开输出的 `work/index.html`。左为原片，右为候选。展开「每步强度与改动像素」看当前步骤的贡献。点「原尺寸候选」打开完整 PNG，点「处理记录」查看分步摘要。

## 改配方与重放

[试修配方](../config/portrait_m67_trial.json) 是本轮实验起点，正式默认参数待摄影师评审。复制这份 JSON，将任一步设为 `off`、`light`、`balanced` 或 `strong`，保留六个步骤和版本字段。配方不携带选人、颈部授权或祛瑕点位。

| 顺序 | 字段 | 本轮 | 输入和限制 |
| --- | --- | --- | --- |
| 1 | skin | 轻柔 | 计算基础肤质与明暗，保留疑点供查看，禁用旧检测器的自动祛瑕 |
| 2 | recovery | 轻柔 | 恢复部分小脸阴影细节。与基础层共同量化，关闭基础层时只用恢复增量 |
| 3 | relief | 轻柔 | 根据当前像素淡化眼下与法令纹。关闭时仍保留对应区域，防止后续叠加 |
| 4 | sculpt | 均衡 | 根据原光向调整明暗，避开预留区和疑点 |
| 5 | color | 关闭 | 仅处理局部红黄偏色，暖色妆点需复核 |
| 6 | finish | 均衡 | 在实际上游结果上调整光影，脸颈颜色协调另需逐图确认 |

~~~powershell
$job = 'local/projects/20261230-M67-portrait-05'
& $py -I -B -X utf8 -m changzhao.portrait --previous $job --row 21 --recipe config/portrait_m67_trial.json
& $py -I -B -X utf8 -m changzhao.portrait --replay $job
~~~

`--replay` 对已通过审核的同版工程重新执行原配方和已确认的操作，可加 `--row`。重放会检查原片、执行脚本版本、配方、保护文件、预览文件和原始处理记录，逐条核对结果。代码版本变化时用 `--previous` 新建预览，重新确认人工操作。请保留原片路径、工程和运行环境。

## 明确确认后才执行的操作

以下为操作格式。只有确认本张照片和对应预览后才使用，不能把行号或点号移植到另一工程。

| 目的 | 追加到 `-m changzhao.portrait` 后的参数 | 条件 |
| --- | --- | --- |
| 允许脸颈协调 | `--review 工程目录 --row 行号 --confirm-neck` | 已用 `--inspect-neck` 查看过采样，处理记录中的 neck.reason 为 matched，且采样确属同一人的可用颈部 |
| 选择祛瑕点 | `--review 工程目录 --row 行号 --confirm-spots 点号1 点号2` | 核对「疑点位置」与对应左右对照，每个编号只填一次，可只选一个 |

先确认脸颈再确认祛瑕时，要从新工程查看更新后的点位预览。祛瑕使用 M6.6.2 局部算法，在本次完整候选上按均衡力度生成预览，执行时核对选区、候选像素和点位。改选点位时返回未合入祛瑕的预览工程。

## 核验与回退

- `work/recipe.json` 保存实际配方，`portrait.py` 冻结本轮处理代码，`protection/` 保存与原片摘要绑定的保护数据。算法核心位于 `src/changzhao/portrait/`，打包时还会读取 `examples/` 中已验证的定位、基础肤质和点选函数。
- `work/evaluation.json` 保存每条状态、上游编号和结果路径。每个有效轮次的 `result/layers.npz` 保存非零步骤的有符号 RGB 增量，`report.json` 保存工作区、强度、输入输出摘要、改动数量与取样依据。
- 控制器逐层重建原尺寸画面，检查保护区、透明度、溢出、累计单通道变化不超过 14 级，以及最终 PNG 是否逐像素相同。没有变化时沿用原片。失败行保留原片并写明错误，其他照片继续执行。只查看审片页列出的已验收候选。若有失败，命令返回非零状态。

## 2026-12-30 验收记录

[固定样本](../local/projects/20261230-M67-portrait-05/work/evaluation.json) 和[全批重放](../local/projects/20261230-M67-portrait-08/work/evaluation.json) 的 48 条处理报告一致。44 张原片中有 4 张额外指定人物。22 条生成候选，26 条跳过，包括选人 10、姿态 6、蒙版 6、检测 2、关键点 2。试修配方本轮累计单通道最大变化 11 级。12 个疑点和 4 条匹配的颈部采样均只供预览。

[单图重新定位](../local/projects/20261230-M67-portrait-06/work/evaluation.json) 与[两张原片新批次](../local/projects/20261230-M67-portrait-09/work/evaluation.json) 的第 041 条人物 1，以及新批次的第 021 条，分别与固定样本的输出像素及逐层增量一致。[六步全关](../local/projects/20261230-M67-portrait-10/work/evaluation.json) 沿用原片。

[全均衡对照](../local/projects/20261230-M67-portrait-07/work/index.html) 开启六个自动步骤，未授权脸颈调色。18 条完整输出与 M6.6.6 均衡档一致，其余 012、022、037、041 是旧版匹配脸颈的四条。这四条在综合光影前均与 M6.6.5 均衡档逐像素相同。

[全量测试](../local/checks/m67-start/regression.log) 通过 526 项。10 项新增测试覆盖开关、越界、重建、输入篡改、人工确认和失败隔离。确认后的改色与祛瑕路径使用合成数据测试。本轮没有替摄影师确认任何实际点位或脸颈调色，也没有决定工作台的默认配方。
