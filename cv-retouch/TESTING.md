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

Ruff 首轮检查语法、未定义引用和典型逻辑错误。历史风格与旧测试里的路径注入按模块逐步清理。portrait/worker.py 的外部符号由流水线拼接提供，额外对拼接后的完整程序执行 F821 检查。
若 python 未指向 3.12，请传入 `-Python` 和解释器完整路径。检查环境独立放在 local/env/checks，工作台启动器仍使用 local/env/.venv。

Edge 合成检查只替换模型推理输出，使用固定的分区和关键点。文件选择、HTTP 上传、渲染、工作区写入和人像面板均走实际代码。它不验证 DirectML 质量。CI 对全部 test_*.py 执行发现，独立的 check_* 及真实照片验收留在本机。

## 定位检查失败

`[Worker]` 检查拼接内核，`[Edge]` 检查浏览器导入，`[Regression]` 运行单元与集成测试。任一阶段失败会中止后续步骤。回归阶段也会拒绝跳过、未执行完或空的测试集。

依赖安装完成后可在精修目录单独复查。第一行仅运行回归，第二行覆盖内核、Edge 与回归。

~~~powershell
& .\local\env\checks\Scripts\python.exe -I -B -X utf8 tools/run_suite.py
& .\local\env\checks\Scripts\python.exe -I -B -X utf8 tools/verify.py
~~~
