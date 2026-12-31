# CV Retouch · 人像精修

[仓库首页](../README.md) · [工作台指南](docs/review-m15.md) · [试修脚本](examples/README.md) · [提示词](prompts/README.md) · [文档与版本索引](docs/README.md)

用 [NumPy、OpenCV 和 Pillow](requirements.txt) 处理静态照片，使用 ONNX Runtime DirectML 做本地模型推理。镜序工作台支持手动编辑与独立人像试修。自动试修也可通过脚本重放。两种方式均保留原片。

**M6.9 镜序工作台**　[启动镜序](start-review.cmd)，点顶部「人像试修」。可先识别人物，逐步比较原片与候选，再局部减弱、回退或批量导出已确认版本。[操作与验收](docs/portrait-m69.md) · [本机界面截图](local/checks/m69-desk/local-reduce.png) · [英文开发提示词](prompts/portrait_m69.md)

[M6.8 自适应试修指南](docs/portrait-m68.md) · [原片、全均衡与自适应对照](local/projects/20261230-M68-compare-02/work/index.html) · [M6.7 固定配方](docs/portrait-m67.md) · [M6.6.7 分阶段审片](local/projects/20261230-M667-review-02/work/index.html) · [下一步开发计划](next/README.md)

## 开发者入口

在干净的 Windows 副本中，按[测试指南](TESTING.md)运行 `.\tools\check.ps1`。仅使用工作台可直接按下方步骤安装。

[架构与工作台 SDK 示例](ARCHITECTURE.md) · [开发约定](CONTRIBUTING.md) · [版本变化](CHANGELOG.md) · [发布与回退](RELEASING.md)

本文和历史文档中指向 local/ 的截图、日志及对照页仅在生成它们的本机可用，首次安装无需这些材料。

## 首次配置

在 Windows 上准备 64 位 Python 3.12，打开 PowerShell 并进入 `cv-retouch`。下文所有命令都在此目录运行。已有可用环境时可以直接跳到[启动工作台](#启动工作台)。

~~~powershell
py -3.12 -m venv local/env/.venv
$py = '.\local\env\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py -B -X utf8 install-sdk.py
& $py -I -B -X utf8 -c "import changzhao as cz; print(cz.tools())"
~~~

[注册脚本](install-sdk.py)只在项目虚拟环境中登记当前源码路径。若 `py` 无法定位 3.12，可改用 [Python 解释器完整路径](docs/retouch.md)。模型文件需要按功能另外准备。

| 用途 | 本机准备 |
| --- | --- |
| 人像分割、点选与框选 | [DirectML、Selfie 和 SAM 2.1](docs/retouch.md) |
| 人脸复核、选人及保护区 | [YuNet 安装与校验](docs/stability-m642.md) · [478 点模型信息](config/face_mesh_478.json) · [人物选择](docs/protection-m643.md) |
| Python 试修与重放 | [SDK 注册、受限运行和参数](docs/agent-runtime-m60.md) · [工程结构](docs/retouch-jobs.md) |

部分示例以 RTX 2060 为验证设备。换用其他硬件时，先核对脚本的设备选择和模型校验条件。

## 启动工作台

~~~powershell
.\start-review.cmd
~~~

看到 `READY` 后使用本次打开的审片页。端口占用时启动器会另选端口。结束时在控制台按 `Ctrl+C`。

人像试修从原片开始，支持 8 位 JPEG 和 PNG。空工程可直接点「人像试修」导入。已有照片时，可在试修窗口选择「原色导入」。试修版本使用窗口内的「批量导出」。手动图层仍走以下流程。

1. [建立工程并导入照片](docs/workspaces-m19.md)，在[单图编辑页](docs/workspace-m18.md)选择要处理的照片。
2. 用[智能选区](docs/segmentation-m172.md)定位目标，检查[蒙版](docs/local-masks-m1611.md)，再叠加[局部图层](docs/layers-m22.md)。
3. [预览修改](docs/layer-preview-m24.md)，需要高精度交付时先看[工作色域](docs/working-color-m45.md)和[导出打样](docs/delivery-proof-m46.md)。

启动异常时可运行自检，进程结束后按[排查指南](docs/review-m15.md)查看结果。

~~~powershell
& .\local\env\.venv\Scripts\python.exe -B src/scripts/review_web.py --port 0 --diagnose
~~~

## 按任务选择脚本

| 任务 | 操作指南 |
| --- | --- |
| 按人物选择处理步骤与强度 | [自适应批量试修](docs/portrait-m68.md) · [查看逐图配方与跳过原因](local/projects/20261230-M68-adaptive/work/index.html) |
| 磨皮与明暗调整 | [自然磨皮](docs/portrait-m66.md) · [小脸提亮](docs/portrait-m661.md) · [眼下与法令纹](docs/portrait-m663.md) · [面部塑形](docs/portrait-m664.md) |
| 检查和修补局部瑕疵 | [疑点复核](docs/skin-m651.md) · [人工选点与肤色修复](docs/portrait-m662.md) |
| 减轻局部偏红或偏黄 | [在明暗塑形后均匀肤色](docs/portrait-m665.md) |
| 调整光影与检查脸颈色差 | [采样与验证](docs/portrait-m666.md) · [分阶段对照与评分](docs/portrait-m667.md) |
| 手动控制部位与轮廓 | [按部位选区和液化](docs/parts.md) · [下颌曲线](docs/agent-jaw-m52.md) |
| 调色与风格匹配 | [Python 调色](docs/sdk-grade.md) · [滤镜与 LUT](docs/open-filters.md) · [参考图调色](docs/sdk-match.md) |
| 通过 Agent 操作 | [本地 Skill](skills/changzhao-retouch/SKILL.md) · [中文指令示例](prompts/retouch_by_chat.md) · [对话试修设计稿](docs/chat-retouch-m653.md) |

M6.6 系列通过[独立试修脚本](examples/README.md)生成候选。M6.6.2 的祛瑕要手动确认选点，M6.6.4 的明暗塑形不会自动合入这些点。审片时请结合面部原尺寸裁片和整张照片判断效果。

## 开发与测试

[图像处理和服务](src/scripts/) · [审片台前端](src/web/review/) · [Python SDK](src/changzhao/) · [配方与配置](config/) · [自动化测试](tests/)

~~~powershell
& .\local\env\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests -v
~~~

## 本地文件

| 路径 | 用途 |
| --- | --- |
| `local/env/`、`local/models/` | 项目虚拟环境、模型与许可证 |
| `local/inputs/` | 自备原片 |
| `local/projects/` | [独立脚本工程](docs/retouch-jobs.md)，试修放在 `work/`，确认保留的成片放在 `final/` |
| `local/processed/` | 工作台数据库、历史配方与处理结果 |
| `local/analysis/`、`local/checks/`、`local/cache/` | 选区、实验记录与推理缓存 |

`local/` 由 [Git 忽略规则](.gitignore)排除，请单独备份。保留原片和历史版本，后续试修使用新输出目录。人像精修和[动态壁纸](../wallpaper/README.md)各自保存素材和产物，具体边界见[工作区约定](../AGENTS.md)。
