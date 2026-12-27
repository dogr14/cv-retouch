# M6.0 本地 Python 接口与受限试修

[英文任务书](../prompts/agent_runtime_m60.md) · [预览示例](../examples/agent_preview.py) · [GPU 示例](../examples/agent_perception.py) · [工程目录](retouch-jobs.md)

## 首次配置

开发者在 cv-retouch 目录使用现有 Windows 环境执行一次。以下命令都用 PowerShell。

```powershell
$root = 'E:\changzhao\cv-retouch'
$py = "$root\local\env\.venv\Scripts\python.exe"
& $py -B "$root\install-sdk.py"
& $py -I -B -X utf8 -c "import changzhao as cz; print(cz.tools()); cz.help('apply')"
```

安装脚本仅在项目虚拟环境注册 changzhao-local.pth，指向当前检出的 src。没有复制算法、安装系统包或发布 wheel。移动工程后要检查注册路径。卸载时仅移除这个注册文件。导入后内部兼容层会将 src/scripts 加入当前进程的模块搜索路径以加载旧算法，建议使用专用解释器。

## 使用已有工程

后续可从任意目录运行。保留上面的 $root 和 $py。选择已有工程的准确路径。新任务才创建新工程。

```powershell
$job = "$root\local\projects\20261224-DSC_2692-漫展"
$src = "$root\local\inputs\DSC_2692.png"
& $py -I -B -X utf8 -m changzhao.run $job '中间调' --input $src --script "$root\examples\agent_preview.py" --args 10
if ($LASTEXITCODE) { throw '试修失败，请检查日志' }
```

将自己的单文件 Python 任务保存在工程 work 下。通过 --script 指定脚本。任务进程的 sys.argv[1] 是原片绝对路径，其余来自 --args。工作目录为新轮次的 result，保存相对路径即可。启动器会先复制脚本为 task.py，记录输入及脚本 SHA-256、参数和原片路径至 round.json。每轮使用新目录。失败轮次可能保留元数据，不能当作成功记录。

```python
import sys
import changzhao as cz

photo = cz.load(sys.argv[1], small=True)
ids, names, report = cz.segment(photo, gpu="RTX 2060")
skin = cz.mask(ids == names.index("face_skin"), like=photo, feather=3)
candidate = cz.frequency(photo, skin, low=0.18, high=0.04)
cz.save(cz.compare(photo, candidate), "compare.png")
```

查看 cz.tools()、cz.describe("warp") 或 cz.help("frequency")。默认 sRGB、RGB(A) 通道顺序、uint8 或 uint16。编辑函数返回新数组。蒙版用 bool、uint8 0～255 或浮点 0～1。apply 使用引擎的 1024 网格，不能代替原尺寸硬保护。warp 要求原尺寸硬保护。preview 和 compare 返回 8 位数组，save 只写新 PNG。需要高精度母版、RAW 显影、P3 交付或正式图层时继续走原流程。受限任务无法填充引擎的共享 RAW 缓存。

需要原尺寸调色或组合多个颜色步骤时，使用 [cz.grade 与三种试调配方](sdk-grade.md)。保护蒙版中的满值区域保持原样。用 [cz.filters 与本地 .cube](open-filters.md) 加载摄影滤镜。

有一张指定参考照片时，可用 [cz.match](sdk-match.md) 得到可编辑的 grade 配方。示例支持用 `--reference-sha256` 固定第二个输入，便于检查重放时参考图是否改变。

## 重放与留存

将 $old 改成之前打印的完整轮次目录。重放校验脚本与输入文件，然后分配新轮次。

```powershell
$old = "$job\work\002-SDK重放"
& $py -I -B -X utf8 -m changzhao.run $job '复核' --replay $old
```

脚本需自行固定随机种子并保留外部依赖。记录未冻结解释器、引擎、模型和其他素材。比较解码后的像素，动态 sRGB 配置的创建时间可能改变文件哈希。只有确认保留某张成片时，才从控制进程调用 cz.project.keep(job, source, name)。它只复制单个文件。需要重放时保留完整轮次。

## 权限边界

控制进程通过 cz.project.create/open/step/keep 管理工程。运行任务时用 changzhao.run，不能直接用普通 Python 运行脚本来代替权限检查。启动器只在新 result 创建时赋予低完整性标签。子进程降低自身 Windows 完整性级别，并用 OPEN_EXISTING 申请写句柄，检查引擎目录、代表性源码、输入、任务副本和 final 的拒写结果。失败即退出。不会给开发目录或原片改权限。

这能减少日常脚本误写，不能限制仍有普通权限的父 Agent 或 Shell。低完整性进程也可能写到其他低完整性目录，包括过去的 result。没有隔离网络、读取和所有进程间通信，不适合执行不可信代码。正式留存请使用 final。若要强制限制整个 Agent，需在宿主层使用受限账户或沙箱。

## 测试

```powershell
& $py -B -m unittest discover -s "$root\tests" -p test_changzhao.py -v
& $py -B -m unittest discover -s "$root\tests" -p test_retouch_job.py -v
```
