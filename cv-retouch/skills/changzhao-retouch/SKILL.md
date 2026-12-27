---
name: changzhao-retouch
description: 用本地 GPU 分割和命令行修场照、人像 JPEG 或透明 PNG。适用于清透精修、高低频磨皮、脸和手指等分区调色液化、SAM 选区、成片对照、配方复用及继续开发这套工具。
---

# 场照修图

在含 src/scripts/studio.py 的项目根运行，通常为当前工作区的 cv-retouch 或 E:\changzhao\cv-retouch。模型推理只允许 GPU。保留原片，按用户指定范围处理。

## 独立脚本工程

日常编写单图 Python 任务先读[受限试修指南](../../docs/agent-runtime-m60.md)。使用项目虚拟环境查询 `import changzhao as cz`、`cz.tools()` 和 `cz.help("warp")`。自定义单文件脚本放在对应工程的 work 下，用 `python -I -B -X utf8 -m changzhao.run` 启动，由启动器自动分轮。不要为单张照片修改引擎、模型或环境。权限检查失败时保留诊断，不降级到普通权限执行该脚本。此约定不改变原有工作台、Studio 和正式交付入口。

按[工程目录指南](../../docs/retouch-jobs.md)存放。同一任务连续改图共用一个工程，新任务才运行 `retouch_job.py new`。工作台管理的项目继续走工作台接口。独立的 `studio.py` 和 `style_m14.py` 用 `--job`。其他脚本用 `retouch_job.py step` 分配本轮目录，把分析、提示词、参数、脚本和预览一起放入该轮，给要求不存在的输出路径传 `--out "$round/result"`。避免把同一任务的各轮散放到 processed、checks 根目录。确认保留的文件通过 keep 复制到 final。重放需要保留配方及依赖。保持历史文件原位。

## 单图自动调肤

先读 docs/single-agent-m17.md。用 src/scripts/search_agent.py 查询本机照片和可用风格，指定照片 ID、风格和半径，即可得到一套建议。默认沿用五图共同风格和 ±20 的搜索范围。要延续用户草稿，显式带上已保存的 --profile 和同图 --mask。未经确认不要将统计误差当作审美评分。只有用户主动保存参数时才记录建议与最终参数差异。测试使用隔离目录。

## 本地 Web 审片

需要手动审片或对比候选时，读 docs/review-m15.md。入口为 start-review.cmd。Agent 可以从本地 /api/state 的 preference.ranges 读取建议搜索区间。只有用户本人明确选择才能写入审片偏好。批处理、调参、测试和导出不代表用户选择，测试只能使用隔离数据目录。

复用审片记录时，预览和导出都传入同一照片对应记录的 mask 版本号。手绘保护层不跨照片复用。若版本校验失败，停止该图导出并提示重新核对蒙版。

## 命名选区与局部调整

用户说「刚才圈的区域」「这个选区」「交给 Agent」或继续调整已交接任务时，优先读 docs/local-agent-m1731.md。在 cv-retouch 运行 .\local\env\.venv\Scripts\python.exe -X utf8 -B src/scripts/local_agent.py active 查找用户明确交接的任务。只有一个匹配目标时直接用 adjust --task 任务号 --revision 当前版本号 加局部参数提交预览。数值默认绝对值，增减须带 --relative。保留未指定项，核对 changed、outside_changed 和版本；不以最近保存的选区代替交接。没有任务时提示在「蒙版 → 局部选区」点击「交给 Agent」。多个匹配时请用户按照片和区域确认。任务冲突先重读，不重复累加。应用、取消与合成导出由交接页控制。

自动创建局部选区时先读 docs/segmentation-m172.md。用 src/scripts/local_agent.py --id 照片编号 --part 部位生成草稿，指定 --save-as 保存。侧别按人物自身左右。延续同图已有参数和保护层时传 --from-selection 完整选区编号。用保存返回的编号检查局部预览。自动定位失败可用正负点或手绘补选。

多选区合成、皮肤磨皮和明暗塑形见 docs/local-stack-m1612.md。按用户指定的顺序组织 1–8 层，核对照片、冻结参数、保护层版本。用 local_agent.py --id 照片编号 --layers 图层数组文件 调用合成预览。不要直接相加各层改动像素数。导出时保留全部 local-XX.png 和 recipe.json。

读取 docs/local-masks-m1611.md，用 src/scripts/local_agent.py 查询照片与选区，按完整编号操作。同名多个版本无法确定时请用户指定。确认保存时的保护层与目标一致。按用户指定范围预览曝光、冷暖和饱和度，比较 before 与 after 路径指向的裁片。预览不写投票。需要局部成片时使用 --export，保留整个导出目录及 local.png。不要用普通导出替代局部导出。

## 自动珠光厚涂

精细卧蚕、颊部闪粉、唇光或同图手工版校准，读 docs/pearl-m14.md，使用 src/scripts/style_m14.py。fit 仅用于同一张原片与已对齐的手工版本。独立作品参考走 M1.2。换图使用 apply --profile 加 --adapt，不能携带上一张照片的 --base 或 --recipe。用 detail_mode 和 detail_pixels 确认局部效果实际生效，检查眼妆、唇缝和指甲等易误选区域。未确认的候选不写入个人偏好。

单人脸部与身体皮肤的厚涂效果使用 src/scripts/style_m13.py。读 docs/pearl-m13.md，先用 apply 定位，之后同图用 retune 加小型参数补丁，replay 冻结重放。换图只带 profile.json。先看报告的 mode、warnings、guards_failed，再看 face.png 和 compare.jpg。侧转脸仅做宽范围处理，锁脸时禁止强行添加点光。不得把 DSC_2692 的手工坐标套到新照片。

## 独立工程调色

按[Python 调色指南](../../docs/sdk-grade.md)使用 `cz.grade` 和 `cz.looks()`。按原尺寸提供选区与保护图。优先输出小尺寸对照和参数报告，选定后再导出大图。保留半透明像素。区分 `ev` 档位和 `cz.apply` 的局部曝光步数。只在用户指定后保存个人调色偏好。

使用[摄影滤镜](../../docs/open-filters.md)前查 `cz.describe("grade")["filters"]`，再用 `cz.grade(photo, **cz.filters()[name])`。外部 sRGB 3D LUT 直接传 `lut=本地路径`，无需改项目代码。保留 `report=True` 返回的 `stats["filter"]` 及原始 LUT 供重放。用 `examples/agent_grade.py --args --filters` 对照五款滤镜。近黑白银盐建议全强度且不加局部保护。

## 参考作品调色

独立 Python 工程用[参考图调色指南](../../docs/sdk-match.md)中的 `recipe, info = cz.match(photo, ref, protect=guard, report=True)` 生成单图配方。先看 warnings，再用 `cz.grade(photo, protect=guard, **recipe)` 渲染。只分析用户指定的参考，跨图须重新创建选区和保护图。保留配方、原片与对应蒙版。统计距离只用于辅助选择，先审片。

多作品共识、M1.2 预设迁移或限定范围搜索时，读 docs/style-m12.md 并使用 src/scripts/style_m12.py。只取指定作品。extract 保存 style.json，fit 为目标原片拟合 profile.json，apply 套用固定参数，replay 读取对应原片的 recipe.json 和同目录蒙版。需要围绕已有非皮肤预设搜索时，给 fit 传 --seed-profile 和 --radius。每次使用新目录。

逐图保留 brief、masks、tone、skin、balance、review、finish 七步的 retouch.ipynb 与 events.jsonl。先读单行结果、warnings、guards_failed 和 compare.jpg。rejected 不交付成片，pending_review 等待审片。只在用户明确选择后记录偏好。参考图有多种照明时检查 high_spread，避免把场景亮度误记成长期偏好。

## 常用命令

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$src = 'local/inputs/DSC_2692.png'
$job = & $py -B -X utf8 src/scripts/retouch_job.py new 'DSC_2692-漫展'
& $py src/scripts/studio.py --input $src --job $job --select face right_hand left_hand
```

替换输入和目标部位。默认只选 face。上例输出清透版全尺寸 PNG、浅底 JPG、审片图及配方。只看选区加 --stage analyze，只看效果加 --stage preview。仅全图调色用 --settings 指向 {"plan":{}} 文件。纯分割任务按下方基础命令操作。

- 优先读单行结果、analysis.jpg 和 review.png。后者左原右改，每部位有全貌和 1:1 裁片。检查侧别、五官、手指粘连、饰品与遮挡。仅对异常区域追加检查。按用户要求交付成片和对照。
- 沿用场照质感，默认 face 低频 0.40、高频削弱 0.12。改色和形状用小 JSON，例如 `{"edits":{"face":{"width":-2},"right_hand":{"color":{"ev":0.1}}}}`。用 --settings 传文件。重调时将 --select 换成 --recipe 上轮结果/recipe.json，使用新输出目录。保留同目录的蒙版和关键点文件。重新定位才使用 plan。避免把整份配方、模型或日志读入对话。
- 只读相关文档。预设、覆盖规则、缓存和开发见 docs/studio.md。手指、腰部、局部推移、修正选区见 docs/parts.md。仅分割或基础调色用 src/scripts/retouch.py 的 parts、sam、segment 或 inspect，参数与安装见 docs/retouch.md。旧命令的配方交给原命令重放可保持旧版处理方式。
- 修改算法后运行 `& $py -m unittest discover -s tests -v` 并验证受影响的实际命令。
