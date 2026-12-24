# M4.2 单张照片工程包

[英文任务书](../prompts/photo_package_m42.md) · [格式实现](../src/scripts/photo_package.py) · [自动化用例](../tests/test_photo_package.py)

## 在工作台迁移

1. 重启 [工作台](../start-review.cmd)。先保存图层、画笔和选区，结束 Agent 交接，等待运行结束。
2. 左侧右键一张照片，或者点旁边的「…」，选择「导出工程包」。浏览器会下载以照片名命名的 .cvproj 文件。两种处理版本关联在同一个文件内。
3. 在目标工作台打开一个空工程，或者切换到尚未导入此图的工程。点左上角工程名 → 「导入工程包」。也可直接使用「导入照片」选择 .cvproj。
4. 核对图层、选区与历史。查看已有运行时，保留原来的输出。当前处理版本匹配且运行环境兼容时，可以重新运行工作本。历史版本需先核对当前编辑状态。

同一原片已存在于当前工作区或回收站时会拒绝导入。可以新建工程，或直接从回收站恢复同图。原有资源不会被合并或覆盖。导入完成后仍可按 [M4.0](photo-projects-m40.md) 整组移入回收站和恢复。

**工程包包含原片、照片元数据、已保存的调整和工作本输出，未加密。** 只与可信人员共享，只导入可信来源的文件。文件摘要用于检查内容是否损坏，不能验证发送者身份。

## 内容与边界

|内容|处理方式|
|---|---|
|原片|每包保存一份原始字节，保留源格式。RAW 含显影参数。独立显影版本分别打包，见 [M4.4](precision-m44.md)|
|普通版、精细版|保留当前关联的基础处理、细节配方、感知分区、细节图与处理报告|
|编辑记录|保存处理版本、撤销重做关系、图层、选区、保护蒙版和照片修正记录|
|Notebook|保存已登记运行的代码、输出证据及已有的离线工作本归档。工作台内的运行副本重新绑定到目标工程，历史输出单独保存，避免用作新执行的缓存命中|
|未带入|未保存的浏览器标签页、临时草稿、工作区预设和偏好、独立发布的成片、外部开发实验、模型权重、其他照片及回收站内容|
|预览|根据冻结的原片和配方重建，继续由 [M4.1](cache-lifecycle-m41.md) 管理|

使用相同版本的 cv-retouch 和兼容的模型环境。部分重新执行的步骤仍依赖已安装的感知模型及 GPU。已验证本机跨工作区和重启，异机、跨模型版本及旧软件兼容性尚未验证。

## Agent 命令

工作台保持运行，使用实际端口和两个工作区编号。照片编号可从 photos list 返回的 id 读取。CLI 导出目标目录需存在，文件名须唯一，目标卷需支持硬链接。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$agent = 'src/scripts/local_agent.py'
$source = 'default'
$target = '<目标工程编号>'
& $py -B -X utf8 $agent photos list --project $source --port 8765
& $py -B -X utf8 $agent package export 'local/单图备份.cvproj' --project $source --id '<照片编号>' --port 8765
& $py -B -X utf8 $agent package import 'local/单图备份.cvproj' --project $target --port 8765
```

[M4.3](media-io-m43.md) 起新写 cvproj/2，仍可读 cvproj/1。两版均使用无压缩 ZIP，清单为 project.json 与 project.sha256。总大小上限 2 GiB，最多 10000 条目，索引上限 64 MiB。新版原片上限 256 MiB 和 6000 万像素。大图打包和校验需要额外磁盘、内存，打包期间会占用当前工程的处理锁。

导入按程序指定的文件名读取，校验摘要、版本和引用，在工作区临时目录重建预览。原片、预览与历史目录仅发布到全新的目标路径。SQLite 记录通过两个关联数据库事务写入。失败时回滚，中断后启动会将有待处理标记的目录隔离到 package-recovery。不会直接解压整个 ZIP、执行 Notebook 代码或接受外部数据库。

## 检查与复现

```powershell
& $py -B -X utf8 -m unittest discover -s tests -v
& $py -B -X utf8 tests/check_photo_package.py
& $py -B -X utf8 tests/check_dual_package.py
```

- [单测日志](../local/checks/m42-01-suite.log)覆盖双版本归属、同图冲突、回收站恢复、截断包、未知路径、哈希和历史引用异常、发布失败回滚、中断恢复。
- [CLI 和 Edge 实测](../local/checks/m42-browser-02.log)需要已有精细版导入样本、Edge 和 playwright-core。使用临时副本创建保护蒙版、局部选区、灰度图层和工作本，迁移后比较图层合成、历史输出及重做和重启结果。
- [双版本实测](../local/checks/m42-dual-01.log)使用 DSC_2692 的已有原片与冻结目录，核对普通版和精细版的独立像素摘要。两项实测均在隔离目录执行，不保留含原片的测试包。
