# M2.7 · 只读人像分析

[英文运行指南](../prompts/perception_runtime_m27.md) · [分析脚本](../src/scripts/portrait_perception.py) · [已有 Agent 命令和本地服务](agent-color-m25.md)

外部 Agent 可以分析当前已确认画面，也可以分析自己持有的调色草稿。两个命令只读取工程，CLI 会在本地新建审片图目录。不会写入图层、工程历史、成片或原片。无需打开浏览器。若服务在升级前已启动，需要重新加载服务。

## 当前版本

在 cv-retouch 目录运行。端口与照片编号按实际工程替换。首次使用 open 会为没有历史的照片初始化版本 0。analyze 本身要求已有版本。

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$cli = @('-B','-X','utf8','src\scripts\local_agent.py')
& $py @cli color describe
& $py @cli --project default --port 8765
$photo = @('--project','default','--port','8765','--id','替换为照片编号')
$v = & $py @cli color open @photo | ConvertFrom-Json
$a = & $py @cli color analyze @photo --revision $v.revision | ConvertFrom-Json
$a.report.suggestions
$a.report.facial_detail
$a.artifacts
```

analyze 默认读取当前画面的全部有效像素。指定 `--plan scope.json` 可缩小范围，文件只接受 scope 和可选 protect。例如 `{"scope":{"region":"face_skin"},"protect":["已保存选区编号"]}`。保护层与非完全不透明的像素均排除。软选区按正权重计入统计，结果不按权重加权。空选区会返回错误。

## 已有调色草稿

以下示例创建一个临时候选，分析后取消。实际调用可直接使用已有的 preview 返回值。草稿的范围和保护层由已评估的方案决定。版本、所有权、原片、冻结配方或候选摘要不一致时停止。

```powershell
$p = & $py @cli color preview @photo --revision $v.revision --plan config\agent_color_m26.json | ConvertFrom-Json
$draft = @('--draft',$p.draft,'--owner',$p.owner)
$b = & $py @cli color analyze-draft @photo --revision $v.revision @draft | ConvertFrom-Json
$b.pixel_sha256 -eq $p.metrics.pixel_sha256
$b.report
& $py @cli color cancel @photo @draft
```

## 如何读报告

| 字段 | 测量含义 | 注意事项 |
|---|---|---|
| exposure | 逐像素统计通道端点、16 档灰度直方图、5/50/95 分位数、0–5 和 250–255 像素比例 | 分位差是 8 位编码灰度跨度，不能换算成相机动态范围 |
| skin | 肤质权重至少 128 的脸部与身体样本分别计算 Lab 中位数、a*b* 平面离散程度及两区中位数距离 | 每区至少 128 个样本。光线、妆容和分割都能改变结果 |
| palette | 按语义区域统计彩色样本的环形平均色相、集中度及背景色相差 | 少于 64 个有效样本或色相过于分散时不返回代表色相 |
| facial_detail | 只检查完整覆盖的面部 9 × 9 邻域。亮点要求灰度至少 240、RGB 极差不超过 36。暗点需位于排除五官后的内脸，同时通过局部对比与环形邻域检查 | 暗点是候选像素数量，不能解读成瑕疵个数。妆容、噪点和细小阴影可能触发 |
| texture_ratio | 面部灰度与 3 × 3 均值之差的绝对值截断至 12 后求平均，再与参考图相除 | analyze 参考原片，analyze-draft 参考同一已确认版本。低于 0.65 时建议检查细节。参考纹理太弱时不计算比例 |
| under_eye | 根据 68 点模型中两眼的起始编号 36、42，比较同侧脸颊和眼下的灰度中位数 | 正值表示眼下更暗。侧脸、定位不足、部分遮挡或保护导致样本不足时返回缺测。眼妆也会造成明暗差 |
| suggestions | 按优先级排列的复核事项，包含依据、阈值、可用工具及停止条件 | 数字越小越优先。只用于引导审片，不自动执行 |

肤色和色相关系统计按 sample_stride 从原图取样。曝光和局部纹理使用原生分辨率。坐标以方向校正后的照片左上角为原点，裁片边界按左、上、右、下排列，右下边界不包含在内。最多提供四组 384 × 384 的当前与参考 PNG。裁片中选区外、保护区和非完全不透明像素以灰色遮挡。默认保存在 `local/processed/agent-color/<工程编号>/` 的独立目录，可传 `--out` 指定父目录。

## 实测范围

在临时工程中用 DSC_2692.png（5504 × 8256 RGBA）测试，首次分析 9.60 秒，重复分析 5.51 秒，头发调色草稿分析 4.23 秒。服务进程峰值工作集约 943 MiB。计时包括 CLI 调用和裁片生成。两次分析报告一致，头发草稿与原预览的像素摘要一致，面部项目返回样本不足。取消草稿后版本和选区数量均未变化。

这些阈值用于初步筛查，尚未经过多组场照标注校准。人工复核时应重点检查舞台光、假发、彩妆和有意保留的面部标记。
