# M6.4 单人面部试修与跨图验收

[英文任务书](../prompts/stability_m64.md) · [试修](../examples/stability_m64.py) · [验收](../examples/audit_m64.py)

使用已安装 SDK 的项目环境、RTX 2060 和 DirectML。输入为受限进程不可写的单人 RGB(A) 照片。每次选择新工程，替换示例输入即可扩展样本。重放选择一轮已产生候选的记录。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$job = & $py -I -B -X utf8 -c "import changzhao as cz; print(cz.project.create('M64-trial'))"
& $py -I -B -X utf8 -m changzhao.run $job trial --input (Resolve-Path local/inputs/DSC_2718.png).Path --script (Resolve-Path examples/stability_m64.py).Path
& $py -I -B -X utf8 -m changzhao.run $job repeat --replay "$job/work/001-trial"
& $py -I -B -X utf8 examples/audit_m64.py $job
& $py -I -B -m unittest discover -s tests -p test_stability_m64.py
```

沿用 M6.3 的关键点、分频与曝光试修。新增关键点越界检查，排除发丝、衣物、背景、饰品概率合计达到 0.18 的区域并留边，移除小于眼距平方 1% 的碎片。预览眼距不足 25 像素、置信度低、鼻尖位置偏侧等记为 skip_pose。权重大于 0.35 的面积不足眼距平方的 20% 记为 skip_mask。原尺寸 allowed.png 是允许改动范围，绿色预览表示权重。仅输出候选，不做液化。

验收重新解码，检查输入与脚本摘要、蒙版外像素、透明度、新增黑白截断、单通道变化上限 14 和重放一致性。缺报告或缺候选重放时整体验收失败。蒙版来自算法本身，仍须人工确认语义边界。

## 2026-12-26 实测

本地工程 local/projects/20261226-M64-stability。32 张独立照片，另有一次权限拒绝和一次重放。第 008 轮发现原路径可写，未运行任务，整体验收保留失败。第 009 轮使用相同内容的受保护副本。其余新增 JPEG 同样逐一复制并核对 SHA-256。

M6.3 六张中五张保留候选，2709 仍跳过。2729 改动从 56184 降至 51229 像素。2692 也产生候选。新增 25 张 JPEG 中仅 90 号产生候选，16 张未通过几何检查，8 张可用面积不足，包含 43 号。2718 重放像素一致。抽查 2718 和 90 号预览，仍需原尺寸复核眼妆及细发。未做多人、不同肤色和光照的分层评估。建议先记录逐项过滤面积并标注误拒样本，再决定是否调整固定色差和姿态阈值。
