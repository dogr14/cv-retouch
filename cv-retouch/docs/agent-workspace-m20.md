# M2.0 · 蒙版与 Agent 工作台

[英文开发提示词](../prompts/agent_workspace_m20.md) · [启动器](../start-review.cmd) · [工程管理](workspaces-m19.md)

## 在一张图上完成修改

1. 在旧服务窗口按 Ctrl+C，双击启动器。打开工程和照片，右侧默认进入「局部选区」。
2. 点击左侧「自动分区 → 面部皮肤.png」或画笔添加、擦除。青色表示选区，红色表示保护区域。画笔滑块只改变画笔或蒙版显示。保护层作用于整条处理流程，应用后生成新版本。
3. 点击「交给 Agent」。工作台自动保存选区。使用网页本地短指令，例如“提亮一点，冷一点”，或点击「复制 Agent 任务参数」，将内容和修图要求一起交给能访问该工程的外部 Agent。网页不会自行唤醒聊天模型。
4. 在原画布上审阅，按住空格查看本次交接前的画面。「撤回一步」在草稿内操作，「取消」结束本次交接，「应用」确认一个局部处理步骤。连续多次预览后确认一次，只新增一层。再次交接同一蒙版可以叠加新层。
5. 点击「返回编辑」。合成效果继续显示。顶部「处理记录」可以开关 CV 步骤及局部层、移除局部层、撤销、重做、恢复历史版本及下载当前处理记录 JSON。Ctrl+Z 和 Ctrl+Y 只操作当前画笔笔迹。
6. 顶部「导出成片」和应用后的「合成导出」都按当前已确认版本执行，自动跳过关闭的层。导出目录保留成片、配方、蒙版数据及 retouch.ipynb。屏幕上的彩色选区和画笔光标不会写入成片。

CV 脚本、全局配方和工程预设在工作台中只读，支持下载。全局参数由 Agent 通过本机接口设置。每个版本先做全身肤质和面部细节，再按顺序叠加局部修改。面部锁定的照片不能开启面部细节。

## Agent 命令

在本项目根目录使用 PowerShell。端口以启动窗口为准，其他工程可在左上角复制工程编号。以下按默认工程举例。

```powershell
$py = ".\local\env\.venv\Scripts\python.exe"
$project = "default"
$port = 8765
& $py -B src\scripts\local_agent.py --project $project --port $port
& $py -B src\scripts\local_agent.py active --project $project
```

交接中先读取 active 返回的 task 和 revision。下例让 Agent 预览提亮 0.10 EV，最后在网页确认。任务版本与处理记录版本独立。

```powershell
$task = "<任务编号>"
$draft = 0
& $py -B src\scripts\local_agent.py adjust --project $project --task $task --revision $draft --exposure 10
```

全局操作前在工作台中打开目标照片，读取处理记录。将照片编号填入下列命令，按实际地址指定端口。

```powershell
$photo = "<照片编号>"
$scope = @("--project", $project, "--port", $port, "--id", $photo)
& $py -B src\scripts\local_agent.py pipeline @scope
& $py -B src\scripts\local_agent.py pipeline @scope --history
& $py -B src\scripts\local_agent.py pipeline @scope --save-as "棚拍珠光"
```

以下是三个独立的写入示例。每次写入前重新读取 pipeline 的 revision。提交成功后全局两步使用新配方，保留局部层和保护层。网页检测到更新后，点击「载入 V…」查看。若有画笔草稿，请先保存或放弃。可从处理记录撤销。

```powershell
$revision = 0
& $py -B src\scripts\local_agent.py pipeline @scope --revision $revision --preset "棚拍珠光"
& $py -B src\scripts\local_agent.py pipeline @scope --revision $revision --profile ".\profile.json"
& $py -B src\scripts\search_agent.py @scope --style common --radius 10 --commit-revision $revision
```

搜索默认只返回结果。加上 --commit-revision 才写入工程。搜索目标是全局参数，沿用当前保护层，局部层在搜索结束后重新合成。预设只保存全局十项参数。旧版独立 CLI 导出仍按其传入的配方执行，需要完整工程效果时请使用工作台导出。

## 数据、边界与验证

- 工程 SQLite 的 edit_steps 表按照片编号和冻结配方摘要隔离版本。每次确认新建快照，历史快照保留。两个标签页并发写入时拒绝过期版本。局部处理最多 8 层，关闭的层仍占名额，移除后可在历史版本中找回。
- 首次打开照片时尝试导入该站点、端口下兼容的旧参数和图层。旧数据冲突时可选择跳过，浏览器旧数据保留。新版已确认的处理版本可跨端口重开。未保存画笔和临时预览不会自动成为历史版本。
- 下载的记录引用原工程中的选区和保护层编号，单独的 JSON 不含照片、像素蒙版或完整时间线。备份时保留工程目录、数据库及其关联原片。Notebook 由导出流程生成。
- 此版本仅使用本机分割与传统 CV。网页短指令解析范围见[交接指南](local-agent-m1731.md)。旧文档中的手调面板、JSON 参数编辑和分离导出入口以本页为准。
- 回归命令为 `.\local\env\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests`。浏览器验证使用临时工程和独立数据库。
