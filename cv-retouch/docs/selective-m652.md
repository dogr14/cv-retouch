# M6.5.2 人工确认后的逐点试修

[逐点审片页](../local/projects/20261227-M652-review/work/review.html) · [本机启动器](../local/projects/20261227-M652-review/work/apply.cmd) · [英文任务书](../prompts/selective_m652.md) · [命令行入口](../examples/select_m652.py)

## 从选点到查看结果

1. 在本机浏览器打开逐点审片页。当前批次有 5 张人像、12 处疑点，初始选择全空。点击脸上圆圈或右侧编号，按住“按住看试淡前”可在右侧局部对照原有强度。“显示改动范围”用青色标出真实变化像素。
2. 只对希望单独修补的位置点“淡化”。再点一次可以撤销。保留、难判断和未评价的位置都沿用该档位原有像素。疑点可能来自妆点、普通纹理或发丝阴影。
3. 在“整张输出”选择档位。上方三档按钮只切换预览。没有明确选档时，默认轻柔、均衡、加强各生成一张。选择“保留原片”或“都不合适”会跳过整张，即使该图已有局部淡化标记。试修单按人物汇总，多处淡化合并到同一张图。
4. 点“核对试修单”，检查照片、人物、疑点编号和预计张数，再导出 `m652-selection.json`。未完成时可保存 `m652-draft.json` 并在下次打开时导入。草稿不能直接生成图片，网页关闭后未导出的选择会丢失。
5. 双击与审片页同目录的 `apply.cmd` 选择试修单，或把文件拖到启动器上。校验通过后在新工程生成全尺寸 PNG，自动打开 `work/results.html`。页面并排展示局部变化，点击“查看全尺寸试修”打开对应的完整图。不会将试修图提升为正式成片。

可导入匹配这一批次的 [M6.5.1 审片页](skin-m651.md)导出的 `m651-review.json`。原有“整张偏好”会映射到“整张输出”。导入后可以重新核对与更改。直接把旧版标注交给启动器也会执行其中已明确选择的“淡化”。M6.5.2 试修单还会核对具体的预览验收摘要和明细，避免把其他批次的试淡结果用于本批。

## 命令行与重放

从 `cv-retouch` 目录使用项目 Python 环境。以下入口同时接受已有的 M6.5.1 局部试淡工程或 M6.5.2 审片工程。传入文件时按实际下载位置调整路径。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$review = 'local/projects/20261227-M652-review'
$file = Join-Path $env:USERPROFILE 'Downloads/m652-selection.json'
# 只核对标注身份、试修单和输出档位，不生成图片
& $py -I -B -X utf8 examples/select_m652.py $review --labels $file --plan-only
# 通过受限进程试修，完成后打开结果
& $py -I -B -X utf8 examples/select_m652.py $review --labels $file --open
```

其他批次先按 [M6.5.1](skin-m651.md) 完成局部试淡，再将对应的试淡工程路径传给 `--prepare`。保留原片、原有皮肤试修、局部试淡和审片工程的位置，页面与重放会引用这些文件。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$spot = 'local/projects/20261227-M651-spot-review-04'
& $py -I -B -X utf8 examples/select_m652.py $spot --prepare
& $py -I -B -X utf8 examples/select_m652.py $spot --verify
```

## 合成与校验

- 处理前核对完整标注，包括跳过记录、输入摘要、轮次、目标人物、试修报告摘要和疑点顺序。有待试修的位置时，重新核验源候选与预览。整单检查完成后才开始写入新工程。没有符合条件的位置时不建试修工程。
- [受限脚本](../examples/worker_m652.py)从同档位候选出发，仅读取已审核预览中相对该候选发生变化的像素。放大窗可以重叠，实际改动像素不能冲突。已自动处理的点不会重复提亮。旧候选的皮肤处理仍保留，未选区域与该候选相同。
- [独立验收程序](../examples/audit_m652.py)按照每行的像素位置重建预期图像，逐像素核对保存后的全尺寸 PNG、裁片、透明度、方向和允许区。单点预览附加提亮至多 7 级，合计相对原片的绝对通道差至多 14 级。没有实际变化的档位不会另存空副本。
- `work/plan.json` 保存来源、所选编号、输出档位与标注文件摘要。`work/evaluation.json` 记录实际检查和首轮重放结果。主结果位于各轮 `result/portrait_<档位>.png`，重放轮不计入交付张数。此流程不更新全局偏好，不会覆盖原片、旧版本或 `final`。

## 2026-12-27 验证结果

[真实批次验收](../local/projects/20261227-M652-check/work/evaluation.json)使用 5 张照片的 12 处疑点。三档全选及多点照片的部分选择共 24 组，另重放首组。全部在内存核对，保护区和所选范围外的新增改动均为 0。本轮没有收到真实人工标注，未给这些照片保存新的全尺寸修补图。

另用非方形 RGBA 合成色块测试保存路径。四个旋转方向、三个档位共 12 张测试输出。每张选择两个点，保留中间一个点。解码、方向、写入范围、透明度、保留点和重放均通过。浏览器测试覆盖 36 张局部预览、撤销、整张跳过、草稿恢复、旧标注导入、错配拒绝、手机宽度及试修单与 Python 计划的一致性。454 项单元测试通过。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -B -X utf8 -m unittest discover -s tests -v
& $py -I -B -X utf8 tests/check_m652_fixture.py
$env:NODE_PATH = (Resolve-Path local/checks/m24-browser/node_modules).Path
node tests/check_m652.cjs local/projects/20261227-M652-review
```

若要同时核对合成测试的结果页，将 `check_m652_fixture.py` 输出的 `results.html` 路径作为上面 Node 命令的第二个参数。浏览器中的真实样本只走计划检查，测试选择不会写入个人偏好。
