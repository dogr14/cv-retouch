# M2.6 · Agent 分区调色与亮度蒙版

[英文运行指南](../prompts/color_runtime_m26.md) · [五步测试配方](../config/agent_color_m26.json) · [命令与版本管理](agent-color-m25.md)

本次只扩展 Python 引擎、Agent 命令和检查报告。服务需加载新代码，命令沿用 M2.5。确认一个多步方案仍只占一个局部层。新层记录为 changzhao.color/2，已有 changzhao.color/1 层继续按原参数执行。

## 使用方法

在 cv-retouch 下启动本机服务，已有新版服务时复用其端口。以下示例只做预览，照片编号取自当前工程。只有明确要求整图调整时才使用 whole。

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$cli = @('-B','-X','utf8','src\scripts\local_agent.py')
& $py @cli color describe
& $py @cli --project default --port 8765
$photo = @('--project','default','--port','8765','--id','替换为照片编号')
$v = & $py @cli color open @photo | ConvertFrom-Json
$p = & $py @cli color preview @photo --revision $v.revision --plan config\agent_color_m26.json | ConvertFrom-Json
$p.metrics
$p.artifacts
```

五步配方用于验证引擎组合能力，针对示例照片的头发选区。实际任务从最小修改开始，按目标选用一种或几种工具。保护层优先，透明度小于 255 的像素不参与计算。各步在浮点 sRGB 中顺序执行，先按本步透明度和亮度蒙版混合，整组最后应用一次空间选区权重。

## 参数

| 操作 | 计算与限制 |
|---|---|
| selective_color | 以 RGB 通道相对大小为红、绿、蓝、青、洋红、黄分配权重，另有白色、中性色、黑色。正青减红、正洋红减绿、正黄减蓝、正黑压暗。absolute 按固定比例调节，relative 按各通道剩余空间调节。属于 RGB 近似，未做 Photoshop 逐像素匹配。 |
| color_balance | shadows、midtones、highlights 各为三个 RGB 偏移，单位为 8 位色阶，范围 ±100。暗部到中间调、中间调到亮部之间平滑插值。默认去掉偏移中的亮度分量并限制在色域内。 |
| gradient_map | stops 为 2–32 个从 0 至 255 严格递增的亮度位置和 RGB 色标。按当前步骤输入的灰度在线性分段间插值。 |
| channel_mixer | matrix 每行指定一个输出通道的三个输入系数，单位为百分比，范围 ±200。bias 为三个 8 位色阶偏移，范围 ±255。 |
| split_tone | shadow_hue 和 highlight_hue 使用角度，强度各为 0–100。balance 为 −100 至 100，正值增加亮部颜色权重。保持编码灰度，接近纯黑或纯白时降低染色量。 |

所有七种操作，包括 curves 和 hsl，均可附加 `"luma":{"low":160,"high":230,"feather":20}`。此例在 160–230 全强度生效，140–160 和 230–250 平滑过渡，其余区域权重为零。各步以该层开始前的灰度为亮度蒙版基准，避免前一步改变下一步的选区。灰度按 0.299R + 0.587G + 0.114B 量化为 8 位，不能当作线性光强。

## 评估与验证

报告中的 luma_bins_16 为 16 档灰度直方图。luma_eligible_pixels 按步骤列出空间选区内亮度权重非零且步骤不透明度非零的像素量，多个步骤可重叠。outside_luma_changed 统计所有有效亮度窗口并集之外的改动，非零即拒绝确认。审片裁片优先对准改动密集的区域。

实测使用临时工程和 DSC_2692.png（5504 × 8256 RGBA），已有精细分割。通过 CLI 执行五步示例，清空底图缓存后预览 8.61 秒，缓存命中后 4.01 秒。计时包含全尺寸计算、检查、审片图和 CLI 开销。验证期间本机服务峰值工作集约 1015 MiB，不包含独立 CLI 进程。

有效空间选区 1,393,447 个像素，实际改变 1,360,863 个。未检测到选区外、亮度窗口外、保护区、皮肤、透明度改动或新增通道剪切。取消、重复确认、撤销与重做后，导出与预览的全尺寸像素摘要一致，原尺寸裁片逐像素一致，临时重放校验通过。这是单图工程验证，未评定最终审美效果。
