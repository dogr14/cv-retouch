# M4.1 缓存生命周期

在工作台左上角点工程名 → **缓存管理**，查看当前工作区的磁盘预览、压缩内存节点，以及单独保存的 Notebook 历史。点「清理可重建缓存」后，当前画布继续显示，重新打开照片时按需重建。第一次使用这个版本需重启工作台服务。

[英文开发提示词](../prompts/cache_lifecycle_m41.md) · [配置](../config/cache_policy.json) · [预览管理](../src/scripts/preview_cache.py) · [原尺寸节点](../src/scripts/portrait_pipeline.py)

## 默认策略

|配置键|默认值|适用范围|
|---|---:|---|
|preview_bytes|5368709120（5 GiB）|每个工作区的可重建磁盘预览|
|idle_days|7|预览组按最后读取时间计算空闲天数，0 禁用按天回收|
|native_bytes|67108864（64 MiB）|每工作区的全尺寸压缩差分数据|
|native_per_photo|3|普通版与精细版合计的全尺寸中间节点上限|

修改配置后重启服务。容量和节点数取非负整数，0 表示不保留对应缓存。工作区之间独立计算，多个工作区的总占用可能超过 5 GiB。内存限制计压缩块的数据长度，不包含对象开销、正在渲染的图像、GPU 显存或浏览器内存。已有 Agent 草稿过期策略独立生效。

- 打开工作区、导入、生成精细版及重建预览时检查容量和空闲时间。没有后台计时器。已超过容量时先回收最近最少使用的照片版本。访问记录保存在当前工作区 reviews.sqlite 的 preview_access 表中，旧照片首次按预览文件修改时间计算。
- 只处理已登记照片当前版本下的 original.jpg、base.jpg、raw.png、crop.png、mask1.png 和 mask2.png。这里的 original.jpg 是预览副本。实际源文件不属于清理目标。目录索引 item.json 与导航缩略图 thumb.jpg 保留。
- 清理会在临时目录调用原有预览生成流程，核对原片哈希和版本，再比较各文件 SHA-256。发现不一致或重建失败时保留该组，界面报告跳过数量。链接、未知文件和旧版本目录不计入可回收空间。限额是回收目标，异常文件可能导致超额。清理时需要临时空间，照片较多时可能需要等候。
- 读取缺失的预览时整组重建。单组超过上限或磁盘不支持硬链接时，仍可直接返回所请求的图像。移入回收站时释放该照片的内存节点，回收站文件不参与扫描。
- 原片、历史配方、图层与蒙版、冻结感知数据、Notebook 输出、正式导出、回收站、开发实验 local/checks 和独立 Studio 推理缓存 local/cache 不在此清理范围。运行证据按 agent-runs.sqlite 中压缩载荷长度求和，包含保留记录，不等于 SQLite 文件大小。工作本统计在用照片归档的文件长度。反复运行新方案仍会增加历史占用，可以在工作台选择不再需要的运行记录单独删除。

## Agent 与复现

在 cv-retouch 下执行，端口和工程编号替换成当前值。第一条命令只读，第二条显式清理。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -B -X utf8 src/scripts/local_agent.py cache status --project default --port 8765
& $py -B -X utf8 src/scripts/local_agent.py cache clear --project default --port 8765
```

GET /api/cache 返回当前工程统计。POST /api/cache 只接受 {"action":"clear"}。返回 removed_bytes（移除的预览文件逻辑字节）、released_native_bytes（释放的压缩块字节）和 skipped（跳过的版本编号）。不接收客户端文件路径。

```powershell
& $py -B -X utf8 -m unittest discover -s tests -p test_preview_cache.py -v
& $py -B -X utf8 -m unittest discover -s tests -v
& $py -B -X utf8 tests/check_photo_projects.py
```

[单测](../tests/test_preview_cache.py)覆盖容量、重启后访问顺序、过期、零预算、重建失败、文件改动、历史保护、跨工程隔离、回收站、内存节点和硬链接不可用。[Edge 隔离实测](../local/checks/m41-02-browser.log)使用已有的精细导入副本、Edge 与 playwright-core。预览文件从 2,218,992 字节清到 0，再恢复为 2,218,992 字节。导入目录及预览目录共 28 个文件经过清理、重建、移入回收站和恢复后 SHA-256 全部一致。[完整回归日志](../local/checks/m41-02-suite.log)
