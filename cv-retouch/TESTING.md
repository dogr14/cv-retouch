# 测试与验收

在 Windows x64 的 cv-retouch 目录使用 PowerShell、Python 3.12、Node.js 24 或 26、npm 和已安装的 Microsoft Edge。普通检查只用合成数据。先在独立的干净源码副本中运行。

~~~powershell
.\tools\check.ps1
~~~

检查脚本安装锁定依赖和可编辑 SDK，检查导入、静态规则、自动化用例、启动诊断和 Edge 无头测试。浏览器使用 playwright-core 与 msedge 通道，不下载浏览器。未发现测试或任一步失败均返回非零。远端结果单独记录。

## 本机复核

使用已准备好模型和本机输入的独立测试工程，按[首次配置](README.md#首次配置)准备原有环境。

~~~powershell
$py = '.\local\env\.venv\Scripts\python.exe'
& $py -B -X utf8 -m unittest discover -s tests -v
& $py -B -X utf8 src/scripts/review_web.py --auto-port --diagnose
~~~

核对用例名称和跳过原因。tests/check_* 是按需执行的单独实测，按相应[版本指南](docs/README.md)准备依赖。真实照片、模型和历史任务不得进入托管运行器。

参照 [M6.9 验收](docs/portrait-m69.md)逐案核对 003 待选、017 沿用原片、025/026/029/035/037 候选解码像素。再做局部减弱、确认与撤销、切换工作区、重启、跨图复用和批量导出。记录圆外变化数、导出与批准版本像素差异、偏好变化和缺失样本。证据留在 local/checks。
