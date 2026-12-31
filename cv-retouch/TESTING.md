# 测试与验收

在 Windows x64 的 cv-retouch 目录使用 PowerShell、Python 3.12、Node.js 24 或 26、npm 和已安装的 Microsoft Edge。普通检查只用合成数据。先在独立的干净源码副本中运行。

~~~powershell
.\tools\check.ps1
~~~

检查脚本安装锁定依赖和可编辑 SDK，检查导入、静态规则和拼接后的处理器源码。随后启动临时服务并执行 Edge 无头导入。浏览器检查成功后，独立的 Python 进程才开始发现测试。浏览器使用 playwright-core 与 msedge 通道，不下载浏览器。未发现测试或任一步失败均返回非零。远端结果单独记录。

## 本机复核

使用已准备好模型和本机输入的独立测试工程，按[首次配置](README.md#首次配置)准备原有环境。

~~~powershell
$py = '.\local\env\.venv\Scripts\python.exe'
& $py -B -X utf8 -m unittest discover -s tests -v
& $py -B -X utf8 src/scripts/review_web.py --auto-port --diagnose
~~~

核对用例名称和跳过原因。tests/check_* 是按需执行的单独实测，按相应[版本指南](docs/README.md)准备依赖。真实照片、模型和历史任务不得进入托管运行器。

参照 [M6.9 验收](docs/portrait-m69.md)逐案核对 003 待选、017 沿用原片、025/026/029/035/037 候选解码像素。再做局部减弱、确认与撤销、切换工作区、重启、跨图复用和批量导出。记录圆外变化数、导出与批准版本像素差异、偏好变化和缺失样本。证据留在 local/checks。

## 环境更新

运行依赖以 requirements.txt 为准，pyproject.toml 直接读取它并声明开发工具。支持完整源码目录中的可编辑安装。单独复制 SDK 会丢失脚本、配置与重放内核。

在全新 Python 3.12 x64 虚拟环境中执行以下命令以更新锁定版本。先评审传递依赖变化，再在干净副本执行检查。Node 依赖只在 package.json 中维护直接版本。

~~~powershell
python -m pip install setuptools==84.2.1
python -m pip install --no-build-isolation -e ".[dev]"
python -m pip check
python -m pip freeze --exclude-editable | Set-Content -Encoding ascii requirements-win.lock
npm.cmd install --package-lock-only --ignore-scripts
~~~

Ruff 首轮检查语法、未定义引用和典型逻辑错误。自动发现的 test_*.py 依赖已安装的 SDK，单独运行的 check_* 仍有旧式路径注册。portrait/worker.py 的外部符号由流水线拼接提供，额外对拼接后的完整程序执行 F821 检查。
若 python 未指向 3.12，请传入 `-Python` 和解释器完整路径。检查环境独立放在 local/env/checks，工作台启动器仍使用 local/env/.venv。

Edge 合成检查只替换模型推理输出，使用固定的分区和关键点。文件选择、HTTP 上传、渲染、工作区写入和人像面板均走实际代码。它不验证 DirectML 质量。CI 对全部 test_*.py 执行发现，独立的 check_* 及真实照片验收留在本机。

## 定位检查失败

`[Worker]` 检查拼接内核，`[Edge]` 检查浏览器导入，`[Regression]` 运行单元与集成测试。任一阶段失败会中止后续步骤。回归阶段也会拒绝跳过、未执行完或空的测试集。

依赖安装完成后可在精修目录单独复查。第一行仅运行回归，第二行覆盖内核、Edge、回归和覆盖率统计。

~~~powershell
& .\local\env\checks\Scripts\python.exe -I -B -X utf8 tools/run_suite.py
& .\local\env\checks\Scripts\python.exe -I -B -X utf8 tools/verify.py
~~~

## SDK 版本与覆盖率

`tools/check.ps1` 先核对可编辑安装的包版本、源码目录与[运行时版本](src/changzhao/_version.py)。源码注册方式通过 `changzhao.__version__` 查看版本，不依赖开发工具。

已完成开发环境安装时，可直接运行以下命令。前者校验可编辑安装，后者在当前目录下重新发现测试并采集覆盖率。

~~~powershell
& .\local\env\checks\Scripts\python.exe -I -B tools/check_version.py
& .\local\env\checks\Scripts\python.exe -I -B -X utf8 tools/coverage_suite.py
~~~

每次在 local/checks/coverage 下分配新目录。测试通过后，控制台的 [Coverage] 行给出目录和两项比例。打开该目录的 html/index.html 查看逐行结果，coverage.json 用于自动分析。空集、跳过和失败会使检查返回非零，当前轮次不生成成功报告。旧报告保留在各自目录。

统计范围是回归主进程内 src/changzhao 和 src/scripts 的 Python 代码。行覆盖率按已执行语句数除以可执行语句数计算，分支覆盖率按已走过的分支出口数除以分支出口总数计算。HTML 默认总百分比合并了两项。没有分支的文件只报告行数。Edge 页面、独立进程、动态拼接的内核和真实照片验收需单独判断。当前仅记录基线，不设覆盖率门槛。

## 第四轮 · 工作区异常与硬件复核

回归检查使用临时工程。浏览器与 HTTP 用例共用 [合成推理结果](tests/synthetic_portrait.py)，从 PNG 上传开始经过实际渲染和持久化。故障测试只锁定测试库或在其中安装临时触发器，不可对个人工作区执行故障注入。

- 日常排查先运行 `test_review_transport.py`、`test_portrait_m69.py` 和 `test_gpu_sessions.py`。下例中的文件名可替换。
- 仅在已有模型与 DirectML 的本机运行[硬件检查](tools/check_directml.py)。传入能唯一匹配一块硬件的名称。每次用新进程启动，首次执行读取 GPU 节点证据，第二次核对会话复用、坐标、置信度与分割概率。模型校验失败、缺少 DirectML 或设备不明确均应停止。
- [综合光影对照](tools/compare_finish.py) 需要可重放的 M6.8 工程及其原片。只适用于综合光影为加强、未人工确认局部操作、未启用颈部检查的候选。每行新建两份试修，最后生成独立对照工程。页面引用本机 PNG，保留试修目录才能继续查看。全部材料留在本机。

~~~powershell
$py = '.\local\env\.venv\Scripts\python.exe'
& $py -I -B -X utf8 -m unittest discover -s tests -p test_review_transport.py
& $py -I -B -X utf8 tools/check_directml.py --gpu "RTX 2060"
& $py -I -B -X utf8 tools/compare_finish.py local/projects/20261230-M68-adaptive --rows 25 35
~~~

硬件检查使用固定合成图，只验证推理路径和重复性。受限进程的重放另以历史报告、保护证据和候选像素校验。上述两项实测不进入回归主进程的覆盖率。
