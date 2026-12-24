# 独立修图工程

双击 [new-project.cmd](../new-project.cmd)，输入工程名，脚本会建好并打开文件夹。同一任务继续用这个目录。另起任务时再新建，同日重名会加序号。原片保留在原位置。

```text
local/projects/20261224-DSC_2692-漫展/
├── project.json          工程名、创建时间和格式
├── work/                 试修和中间文件
│   ├── 001-preview/result/
│   ├── 002-full/result/
│   └── 003-眼睛/         本轮提示词、脚本、蒙版和对照
└── final/                单独留存的成片
```

## 怎样清理

1. 结束该工程的运行。将需要的成片复制到 `final`，打开核对。这里不会自动收集每次试修的图片。
2. 若还要重放或继续调参，保留完整轮次和它用到的前序文件。单张成片不含配方、蒙版和脚本。
3. 确定只需保留成片时，在资源管理器将该工程的 `work` 移入回收站。下一轮会重新建立 `work`，编号从 001 开始。清理后以前的试修链接会失效。
4. 整个工程都不需要时，确认 `final` 也无需保留或已另存，再将工程目录移入回收站。系统回收站仍占用磁盘。操作前检查系统是否提示永久删除。

此操作仅适用于 `local/projects` 下的独立工程。共享原片、模型、缓存、旧输出和工作台数据库不在这里。[工作台回收站](photo-projects-m40.md)独立管理。历史索引只指向原路径，不随工程清理。

## 脚本调用

在 `cv-retouch` 目录运行。已通过双击创建过工程时，直接给 `$job` 赋已有目录路径，跳过 new。

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$tool = 'src/scripts/retouch_job.py'
$job = & $py -B -X utf8 $tool new 'DSC_2692-漫展'
$src = 'local/inputs/DSC_2692.png'
$run = & $py -B src/scripts/studio.py --input $src --job $job | ConvertFrom-Json
if (-not $run.ok) { throw $run.error }
# 选定要保留的成片后，单独复制，重名时拒绝覆盖
& $py -B -X utf8 $tool keep $job "$($run.out)/retouched.png" --name '自然版'
```

`studio.py` 与 `style_m14.py` 的输出参数二选一。用 `--job` 自动分轮，或用原有 `--out` 指定路径。试修失败可能留下空轮次。其他独立脚本先执行下列命令，再把 `$out` 传给要求目标不存在的脚本。本轮检查图和临时脚本直接写到 `$round`。

```powershell
$round = & $py -B -X utf8 $tool step $job '眼睛'
if ($LASTEXITCODE) { throw 'step failed' }
$out = Join-Path $round 'result'
```
