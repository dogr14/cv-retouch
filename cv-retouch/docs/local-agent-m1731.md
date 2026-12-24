# M1.7.3.1 · 交给 Agent

> 当前版本参见 [M2.0 蒙版与 Agent 工作台](agent-workspace-m20.md)。以下保留历史说明。新版通过 Agent 调参，顶部导出已包含启用的局部层。

在工作台中圈出区域，交接后用聊天 Agent 或网页输入框提要求。在同一张照片上查看结果，应用后可合成导出。此版本使用本地传统 CV，网页常用指令由本地规则解析。无需下载模型或配置云端密钥。

## 第一次操作

1. 双击 [start-review.cmd](../start-review.cmd)，旧版服务若在运行请先在原窗口按 Ctrl+C 停止。保留启动窗口，浏览器地址以 READY 为准。
2. 选照片，在「蒙版 → 局部选区」用画笔、分区或智能点选生成青色范围。红色保护层用于排除。需要时先在「保护层」涂抹并应用，再进入「局部选区」。
3. 点击「交给 Agent」。无需预先保存或抄编号。工作台保存选区快照、当前全局参数和保护层。未命名选区自动命名，已有记录保留。首次准备原尺寸底图需要等待，之后本轮复用底图。
4. 保持页面打开，回到可访问本项目的 Codex 对话，直接说「把刚才的选区提亮 0.10 EV，冷暖减 2，其他保持不变」。也可以在网页输入「提亮 0.1 EV，冷一点」并点「预览」。交接按钮只创建任务，不会自行唤醒聊天。网页约每 1.1 秒查询一次，实际等待还包括渲染与传输时间。
5. 继续说「提亮减半」「冷暖恢复原样」，或使用「撤回一步」。焦点离开输入框后，按住空格查看本轮开始的合成图。预览为长边最多 2400 的 JPEG，边界检查在压缩前按原尺寸完成。
6. 「取消」丢弃本轮调整，已保存的选区仍在。「应用」写入浏览器当前照片的合成图层，随后可「撤销应用」「合成导出」或「返回编辑」。**成片请用合成导出**。返回编辑后在「蒙版 → 局部选区」下方仍可合成预览、导出。顶部普通导出不含这些局部图层。换端口可能无法看到旧端口的浏览器图层草稿，请保留导出的完整目录。

## 常用中文指令

| 输入 | 效果 |
| --- | --- |
| 提亮一点，稍微冷一点 | 曝光加 0.05 EV，冷暖减 2 |
| 亮度加 8，饱和度减 5 | 曝光加 0.08 EV，饱和度减 5 |
| 磨皮调到 30，增加立体感 | 磨皮设为 30，塑形加 5 |
| 磨皮降低一点 | 磨皮减 10，若超界则整条拒绝 |
| 提亮减半 | 最近一次曝光改动减半，例如 8 → 18 后得到 13 |
| 冷暖恢复原样 | 恢复本轮最初的冷暖值 |
| 再减半 | 上一步只改了一个参数时使用 |

网页使用有限语法。多个动作以逗号分开，遇到未识别动作、越界、冲突或整块无可用磨皮权重时拒绝整条指令。更自由的表达可交给聊天 Agent 转成五项数值。未实现区域重绘、单独色相、自动审美搜索。不会发送偏好投票。

## Agent / CLI

在本项目子目录运行。默认通过同一个 review-local 数据库发现任务，无需知道端口。仅在工作台有活动交接时才会返回任务。通常由 Agent 操作，摄影师不必执行。

```powershell
Set-Location E:\changzhao\cv-retouch
$py = '.\local\env\.venv\Scripts\python.exe'
$jobs = @((& $py -X utf8 -B src/scripts/local_agent.py active | ConvertFrom-Json) | ForEach-Object { $_ })
if ($jobs.Count -ne 1) { throw '请核对当前网页交接，不要猜测目标' }
$t = $jobs[0]
$r = & $py -X utf8 -B src/scripts/local_agent.py adjust --task $t.task --revision $t.revision --relative --exposure 10 --warmth -2 | ConvertFrom-Json
& $py -X utf8 -B src/scripts/local_agent.py adjust --task $r.task --revision $r.revision --text '提亮减半'
```

- 数字默认设置绝对值，加 `--relative` 表示相对当前草稿增减。未传项保持原值，显式传 0 可归零。曝光每格 0.01 EV，范围 −50 至 50，冷暖 −30 至 30，饱和度 −50 至 50，磨皮 0 至 100，塑形 −100 至 100。
- `active` 返回 task、revision、photo、name、selection、start、adjust、last_delta、cells、skin_cells、changed、clipped 和 outside_changed 等摘要。cells 是选区非零网格数。changed 是相对本轮交接前的原尺寸变化像素数。clipped 是发生变化且有 RGB 通道达到 0 或 255 的像素数，包含先前已到极值的像素。outside_changed 必须为 0。
- 如果有多条交接，先核对照片和区域名称，不能按时间自动选择。提交前读取最新版本。遇到超时或旧版本错误先查询 active，避免重复累加。可显式传 `--request-id` 重试同一请求。CLI 只能提案，确认留在工作台。
- 两个命令都可追加 `--port 8765` 改用 HTTP，端口以实际地址为准。旧式 `--id` 命令仍独立工作。聊天环境需要能读写同一项目数据库或访问该工作台端口。
- 草稿和图像缓存在服务内存，SQLite 的 handoffs 表只交换短指令与任务摘要。页面停止轮询约 120 秒后失效。每个服务最多两个并行交接。原片、配方和已保存选区均不覆盖。正式导出沿用灰度蒙版、recipe.json 和 retouch.ipynb，未记录逐句聊天。

## 实现与测试

- [Web 后端](../src/scripts/review_web.py) 复用选区、保护层和基础修图逻辑。[任务](../src/scripts/agent_tasks.py) 将已生效的前置图层冻结，更新最后一层或新增末尾层。若目标已在中间层，请另取名称新增末尾层。最多 8 层，基准不一致时重新保存相关选区。应用后图层草稿按当前浏览器及端口保留。
- [本地语法](../src/scripts/agent_commands.py) 和 [CLI](../src/scripts/local_agent.py) 均只提交五个局部参数。[SQLite 通道](../src/scripts/task_bridge.py) 由对应页面轮询时消费。HTTP 入口为 POST /api/local/tasks、GET /api/local/tasks/active、POST /api/local/tasks/{task}/preview、poll 和 resolve。后两者需要交接页持有的 owner。沿用本机 X-Desk 校验。
- [自动化测试](../tests/test_agent_tasks.py) 覆盖多窗口、版本冲突、撤销、中文指令、越界、保护、透明度、HTTP 与 SQLite。运行 `& $py -X utf8 -B -m unittest discover -s tests`。
- 隔离实测使用 DSC_2692 身体皮肤区，独立进程提交曝光 10 和冷暖 −2，网页提亮减半再撤回，在 Edge 中应用、合成导出并撤销应用。预览与导出的改动数均为 3,746,687，选区外改动 0，导出含一个局部层和 Notebook。测试目录为临时目录，未写入个人审片记录。
