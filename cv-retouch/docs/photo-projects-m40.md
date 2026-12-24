# M3.9 / M4.0 照片工程与回收站

[M4.1 缓存管理](cache-lifecycle-m41.md)已支持清理工作区内可重建的预览，回收站继续独立保留。

[英文开发提示词](../prompts/photo_projects_m39_m40.md) · [资源索引与移动](../src/scripts/photo_projects.py) · [接口测试](../tests/test_photo_projects.py)

## 工作台操作

重新启动 [审片台](../start-review.cmd) 后打开工程。左侧每张原片显示一行，选中后展开该照片的蒙版、Agent 运行和导出。点击照片旁的「…」或右键照片，查看版本、图层、处理记录、选区、保护蒙版、运行和导出数量，以及文件占用。

先下载需要保留的临时工作本并保存画笔。点击「移入回收站」会关闭该照片在当前页面的关联标签，普通版和精细版一同移除。其他浏览器页面需要刷新。若有 Agent 交接或正在运行的任务，请先完成或停止。打开左侧「回收站」，点击照片并确认「恢复工程」。空工程也有「打开回收站」入口。再次导入同一张已移除原片时，工作台会提示先恢复。

## 归属与占用

同一工作区按原片 SHA-256 前 24 位和精细版 parent 关系分组，原片完整哈希用于校验。不同工作区独立管理。沿用原目录和数据库，启动时建立照片映射，详情按需扫描，不需要批量迁移或重新推理。

|资源|移入回收站后的处理|
|---|---|
|assets 和 run-notebooks 下的专属目录|移动至当前工作区 photo-trash/原片编号/ 下，恢复时移回|
|处理历史、图层、蒙版、选区、运行、证据、修正记录|保留在原数据库，通过照片关联隐藏，恢复后重新可用|
|原片、imports、refined、历史配方、已发布导出|保持原位，原有合法下载链接继续可用|
|共享预设、已学习偏好、模型和开发实验 local/checks|不随照片移除|

显示文件的逻辑字节数。预览与工作本按专属目录统计，历史资源按当前关联配方目录及导入或精细版的 base 目录统计，导出按已登记运行目录统计。单独统计数据库记录数量，不将整个共享数据库大小计入单张照片。图层数累计各关联版本当前编辑栈，包含停用层。未保存的浏览器工作本无法从回收站恢复。

**回收站仍占磁盘空间。** 点击回收站中的照片，选择「真删除 · 移到 Windows 回收站」并确认，可将该照片的专属资源目录交给系统回收站。原片、历史、数据库记录和导出仍保留。系统回收站仍占空间。若需恢复，先在 Windows 回收站还原对应编号的文件夹，刷新工作台后恢复工程。清空系统回收站后无法通过工作台恢复该工程或重新导入同一原片。不要手动清理 photo-trash 或拆分复制数据库。发现路径冲突、资源异常或恢复时原片哈希不符，先检查本地目录，避免强行覆盖。

## Agent 调用

以下 PowerShell 命令在 cv-retouch 下运行，端口与工作区使用实际值。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$agent = 'src/scripts/local_agent.py'
$target = @('--project','default','--port','8765')
& $py -B -X utf8 $agent photos list @target
$id = '<照片编号>'
$info = & $py -B -X utf8 $agent photos inspect --id $id @target | ConvertFrom-Json
$info
```

仅当确认要移除该工程时，使用刚才检查返回的根编号和 token。恢复使用回收站中的根编号。

```powershell
& $py -B -X utf8 $agent photos trash --id $info.id --token $info.token @target
& $py -B -X utf8 $agent photos restore --id $info.id @target
```

GET /api/photos 列出当前工作区分组及回收站。POST /api/photos 接收 action、id 和可选 token。token 校验本次统计快照，不能代替文件内容校验。客户端不能提交文件路径。SQLite 的 photo_bin 记录移动阶段，正常失败会回滚，进程中断后在启动时回滚未完成的移动。只支持一个工作台服务拥有同一工作区，避免多个进程同时改写目录。

## 验证

[全量回归日志](../local/checks/m40-02-suite.log) 共 220 项通过。新增用例覆盖同图跨工作区隔离、普通版和精细版关联、历史蒙版恢复、发布链接、重复导入、重启、忙碌拒绝、快照失效、目录冲突、移动失败回滚、中断恢复与原片变化。另用 Edge 在一张现有精细导入照片的临时副本上验证菜单、文档关闭、空工程、刷新与恢复。浏览器测试使用本机已有的 playwright-core 与 Edge，未安装新依赖。

```powershell
& $py -B -X utf8 -m unittest discover -s tests -v
& $py -B -X utf8 tests/check_photo_projects.py
```
