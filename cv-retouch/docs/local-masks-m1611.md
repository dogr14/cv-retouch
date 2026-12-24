# M1.6.1.1 · 命名选区与 Agent 局部调整

[英文开发提示词](../prompts/local_masks_m1611.md) · [审片台](review-m15.md) · [画笔](../src/web/review/masks.js) · [调色](../src/scripts/local_grade.py) · [Agent 客户端](../src/scripts/local_agent.py)

## 摄影师操作

本页介绍单选区流程。多选区合成、皮肤磨皮和明暗塑形见 [M1.6.1.2 操作指南](local-stack-m1612.md)。

1. 重启 start-review.cmd，选照片并调好当前照片。若有必须保持原样的区域，先在「蒙版 → 保护层」涂红并应用。等待当前预览完成。
2. 切到「蒙版 → 局部选区」。从空白开始，或点击某个语义分区、肤质权重来替换整个选区。用「添加」「擦除」精修。可以撤销最近 30 笔。笔径相对照片短边计算，硬度控制边缘衰减，不透明度控制每笔最大混合量。单笔内重复经过取最大覆盖，多笔可叠加。叠加透明度只影响显示。
3. 青色显示局部调整范围，红色保护优先。填写名称，例如「左脸颊」，点「保存选区」。保存包含当前照片的十项参数、当前保护层编号和灰度图。调整后再次保存生成独立版本，完全相同的内容去重。重启后从下拉框恢复，可复制完整编号给 Agent。
4. 设置曝光、冷暖、饱和度。点「局部预览」看调整后裁片，按住按钮查看调整前。三个参数初始为零。点「局部导出」才会把调整写入完整成片。顶部普通导出只用 当前常规参数。旧选区按保存时的保护层和参数执行，改动保护层或调整常规参数 后请先重新保存选区。
5. 选区按原片和冻结配方绑定，一次调用一个选区。网格为 1024 × 1024，微小边缘有网格精度限制。全分辨率执行时按原图像素中心读取灰度。透明、半透明、保护区和零权重区域不受局部调色影响。手绘可覆盖任意不透明区域，包括五官，细节需要手动检查。

## Agent 操作

以下命令在第二个 PowerShell 窗口执行。把端口改成启动窗口 READY 所示数字。先看照片列表，再填入目标照片 ID 和选区 ID。

~~~powershell
Set-Location E:\changzhao\cv-retouch
$python = '.\local\env\.venv\Scripts\python.exe'
$port = 8765
& $python -B src/scripts/local_agent.py --port $port
$photo = Read-Host "照片 ID"
& $python -B src/scripts/local_agent.py --port $port --id $photo
$selection = Read-Host "选区完整 ID"
$job = @('--port', $port, '--id', $photo, '--selection', $selection, '--exposure', 5, '--warmth', -2, '--saturation', 3)
& $python -B src/scripts/local_agent.py @job
~~~

审片确认后运行 `& $python -B src/scripts/local_agent.py @job --export`。预览 JPG 保存在 local/processed/review-local/agent-previews 下的独立目录。客户端不发送偏好投票。Agent 可以多次调用预览来比较参数，每次从同一基准渲染，变化不会累加。

### 可直接交给 Agent 的指令

> 在本机审片服务列出照片和选区。对我指定照片的「左脸颊」选区，比较曝光 +0.03、+0.05、+0.08 EV，保持冷暖与饱和度为零。多个同名版本时列出编号和创建时间让我选择。保持保护层，检查选区边界与高光，返回对照裁片及参数。仅预览，不代替我投票。

## HTTP 契约

GET /api/registry 的 local 字段列出参数范围。POST 发送 application/json 并带 X-Desk 请求头，值为 1。只连接本机回环地址。

| 请求 | 输入与输出 |
|---|---|
| GET /api/state | items 提供照片 ID、base 与 params |
| POST /api/selections | id、name、params、weights、可选 mask。params 合并 base 与 params，weights 为逐行 1024² 字节无符号灰度的 Base64，mask 为保护层版本号。返回 selection |
| GET /api/selections/{id} | 该图可用选区，包含名称、编号、UTC 创建时间、冻结参数和保护层编号 |
| GET /api/selections/{id}/{selection} | 选区元数据与 weights |
| POST /api/local/preview | 返回 before 和 after 两张 Base64 JPEG、原图裁片坐标 box 及实际变化像素数 changed |
| POST /api/local/export | 与预览同一请求体。原尺寸渲染，经过剪切和肤色检查，返回 folder、url 和常规 profile 路径 |

~~~json
{"id":"PHOTO_ID","selection":"SELECTION_ID","adjust":{"exposure":5,"warmth":-2,"saturation":3}}
~~~

三项均为必填整数。曝光范围 −50 至 50，单位 0.01 EV，使用 gamma 2.2 近似。冷暖 −30 至 30，正值增红减蓝。饱和度 −50 至 50，按亮度轴调整百分比。以 8 位灰度除以 255 混合。预览不承诺通过最终质量门限。

## 复现和存储

本机 reviews.sqlite 中的 selections 表保存不可变版本。导出目录中的 local.png 已扣除保护区域。recipe.json 的 local 字段包含选区编号、名称、保护层编号、调整量、变化像素数和蒙版 SHA-256。profile.json 只用于通用调参。保留整个导出目录和原片即可脱离数据库重放。Notebook 的 tone 步引用局部配方和蒙版。输出目录须为新目录。

~~~powershell
& $python -B src/scripts/style_m14.py replay --input 原片路径 --recipe 导出目录\recipe.json --out 新目录 --full
~~~

## 开源方案评估

| 上游 | 借鉴或复用方式 |
|---|---|
| [darktable 画笔与蒙版](https://docs.darktable.org/usermanual/development/en/darkroom/masking-and-blending/masks/drawn/) · [GPL-3.0](https://github.com/darktable-org/darktable) | 参考笔径、硬度、不透明度及多笔叠加交互。未引入其源码或桌面渲染器。 |
| [Konva](https://github.com/konvajs/konva) · [MIT](https://github.com/konvajs/konva/blob/master/LICENSE) | 可用于后续可移动的路径、图形和对象选择。当前原生 Canvas 已具备坐标换算、拖动和缩放，保留现有实现可直接复用保护笔和历史管理。 |

本阶段沿用 NumPy、Pillow、SQLite 和原生 Canvas。手绘灰度栅格、不可变版本、Agent 接口和重放逻辑由项目实现。无需额外安装依赖。
