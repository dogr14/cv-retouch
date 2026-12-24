# M2.5 · Agent 调色引擎

[运行提示词](../prompts/color_runtime_m25.md) · [开发提示词](../prompts/agent_color_m25.md) · [示例方案](../config/agent_color_m25.json)

外部 Agent 负责理解要求、选择区域、试方案和审片。脚本负责验证、计算、对比和版本管理。引擎不自动调用语言模型，也不需要新增调色面板。原有网页交接和短指令仍使用原接口。

## 无浏览器流程

以下命令在 cv-retouch 目录的 PowerShell 中执行。已有新版服务时直接使用其端口。需要单独启动本机服务时执行下方命令。

```powershell
.\local\env\.venv\Scripts\python.exe -B -X utf8 src\scripts\review_web.py --port 8765
```

在另一个终端选择工程和照片。首次 `open` 为尚无历史的照片创建初始版本，已有历史时读取当前版本。CLI 不导入旧浏览器未保存的草稿。已有工程可通过原来的 `local_agent.py` 列出照片和选区。

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$cli = @('-B','-X','utf8','src\scripts\local_agent.py')
$project = @('--project','default','--port','8765')
& $py @cli color describe
& $py @cli @project
$photo = @('--id','替换为照片编号')
& $py @cli @project @photo
$v = & $py @cli color open @project @photo | ConvertFrom-Json
$rev = $v.revision
$info = & $py @cli color inspect @project @photo --revision $rev | ConvertFrom-Json
$info.artifacts
$p = & $py @cli color preview @project @photo --revision $rev --plan config\agent_color_m25.json | ConvertFrom-Json
$p.metrics
$p.artifacts
$draft = @('--draft',$p.draft,'--owner',$p.owner)
& $py @cli color evaluate @project @photo --revision $rev @draft
```

示例只作用于已分割的头发，保护面部皮肤、身体皮肤及服装。没有对应区域就停止。检查裁片和对比图后，按目标选择取消或确认。取消命令为 `& $py @cli color cancel @project @photo @draft`。取消不增加处理版本，已生成的审片文件保留。

得到授权并确认方案合适后执行以下命令。重试相同写入时沿用同一请求编号和参数。每次成功确认只增加一个图层和一个版本。

```powershell
$request = [guid]::NewGuid().ToString('N')
$saved = & $py @cli color accept @project @photo --revision $rev @draft --request-id $request | ConvertFrom-Json
$current = $saved.revision
```

需要撤销、重做时执行下列命令，均返回新的版本号。

```powershell
$back = & $py @cli color undo @project @photo --revision $current | ConvertFrom-Json
$again = & $py @cli color redo @project @photo --revision $back.revision | ConvertFrom-Json
$current = $again.revision
```

导出另行执行，沿用原有全图质量检查。重放只校验指定工程内该照片已登记的导出，在临时目录重建并对比解码像素。原片与完整导出目录必须可用。

```powershell
$out = & $py @cli color export @project @photo --revision $current | ConvertFrom-Json
$out.pixel_sha256 -eq $saved.pixel_sha256
& $py @cli color replay @project @photo --run $out.run
```

## 配方与证据

- `scope` 三选一，分别为 `{"whole":true}`、`{"region":"hair"}`、`{"selection":"已保存选区编号"}`。调色不接受隐含全图。只读 `inspect` 默认统计全图，也接受仅含 scope 和可选 protect 的 JSON。
- `protect` 接受语义分区名或同照片已存选区编号，任意正权重均保护。语义分区来自工程冻结的 1024 网格。确认时会冻结已扣除保护区的有效选区。之后新增的工程保护层依然生效。透明度低于 255 的像素保留原值。
- `steps` 按顺序执行，最多 12 步。每步 opacity 为 0–1。以浮点 sRGB 计算，每步按不透明度混合，整组结束后应用一次选区权重并量化为 8 位。整组占用现有 8 个局部层名额中的一个。
- `curves` 支持 rgb、r、g、b。控制点为 0–255 输入输出对，输入严格递增、首尾输入为 0 和 255，分段线性插值。
- `hsl` 的 center 是色相中心，width 是中心两侧各自的角度，falloff 是两侧额外的平滑过渡角度。范围跨越红色时自动环绕。hue 为旋转角度，saturation 和 lightness 为百分点增量。完全中性的灰色不变。
- `limits` 可指定 max_skin_changed 和 max_new_clipped，单位是像素。任一通道新到达 0 或 255 即计作一个新增剪切像素。无变化、约束失败或已过期的草稿不能确认。
- `inspect` 和 `preview` 返回 JPEG 全图与原尺寸 PNG 裁片，默认存入 `local/processed/agent-color/<工程编号>/` 的独立子目录，可用 `--out` 指定父目录。裁片只取一处，分散选区需要结合全图审阅。coverage 是有效像素占全图比例，亮度统计为编码 RGB 的灰度分位数。无皮肤样本时 skin_mean_rgb 为 null。检查通过不能代替审美判断。
- 每个工程最多保留 4 份内存草稿，30 分钟后失效，服务重启清空。owner 只交给创建草稿的调用方。服务在内存中记录最近 128 次写入回执。若工程版本已变化，重新 open、检查、预览。不要把旧草稿覆盖到新版本。
- Python 调用使用 `local_agent.color_command(argv)`，参数从动作名开始。底层 `color_ops.apply` 接收 uint8 RGB/RGBA 数组、1024 × 1024 的 uint8 权重和版本化调整参数。HTTP 接口为工程前缀下的 `POST /api/color`，动作字段见 `color describe`。遇到 CLI 错误先检查退出码和标准错误，再按错误提示修正。

## 验证记录

使用 DSC_2692.png（5504 × 8256 RGBA）的已有精细版配方，在临时工程内独立启动回环服务，逐次启动 CLI。两次预览之间取消草稿，记录保持在初始版本。冷底图预览 8.01 秒，缓存命中后 3.60 秒。服务进程整个验证过程峰值工作集约 1014 MiB，不包含独立 CLI 进程。计时含检查、两张全图预览及两张裁片，不能直接与单块滤镜运算比较。

示例修改 1,387,428 个像素，选区外、保护区、肤色分区、透明度和新增剪切的变化均为 0。相同请求重复确认未增加版本。撤销、重做后导出的完整像素摘要与候选一致，原尺寸裁片逐像素一致，按导出配方重放也一致。结果仅说明这张照片的数值和版本行为。
