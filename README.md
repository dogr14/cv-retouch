# 人像精修与动态壁纸工程

本仓库包含两个相互独立的本地创作工程，各自使用独立的目录、代码、文档、运行环境和产物：

| 项目 | 目录 | 定位 | 入口 |
| --- | --- | --- | --- |
| **传统人像精修（CV Retouch）** | [cv-retouch/](cv-retouch/) | 本地离线人像精修与审片工作台 | [cv-retouch/README.md](cv-retouch/README.md) |
| **建模与动态壁纸（Wallpaper）** | [wallpaper/](wallpaper/) | 基于 Blender、CV 与局部扩散的动态壁纸制作工作流 | [wallpaper/README.md](wallpaper/README.md) |

两个工程不共用输出目录、版本号或发布状态；跨项目读取素材时应保持只读，不覆盖对方的原片、历史版本或已发布产物。Agent 协作约定见 [AGENTS.md](AGENTS.md)。

## 1. 传统人像精修（CV Retouch）

`cv-retouch/` 是一个本地运行的人像精修工作台，面向静态照片的传统精修流程，不生成人物主体。

- **核心能力**：工作区与工程管理、照片导入与回收站、人像分割与智能选区、蒙版/保护层、局部图层与实时预览、分频磨皮与面部细节、液化与下颌调整、区域调色、Agent 任务与运行记录、RAW/多格式导入导出、16 位与广色域交付。
- **技术栈**：Python、NumPy、OpenCV、Pillow、ONNX Runtime DirectML、静态 HTML/CSS/JavaScript 前端。
- **核心入口**：[src/scripts/review_web.py](cv-retouch/src/scripts/review_web.py)（本地服务与业务调度）、[src/scripts/retouch_core.py](cv-retouch/src/scripts/retouch_core.py)（图像处理核心）、[src/web/review/desk.js](cv-retouch/src/web/review/desk.js)（审片台主交互）。
- **文档入口**：[docs/review-m15.md](cv-retouch/docs/review-m15.md)（审片台与接口）、[docs/retouch.md](cv-retouch/docs/retouch.md)（基础命令与环境）、[cv-retouch/README.md](cv-retouch/README.md)（完整功能索引）。

### 启动

```powershell
cd cv-retouch
.\start-review.cmd
```

工作台运行数据、虚拟环境、模型、原片、缓存和处理结果集中在 `cv-retouch/local/`，不纳入 Git，备份时需单独保留。

### 测试

```powershell
cd cv-retouch
.\local\env\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -s tests
```

## 2. 建模与动态壁纸（Wallpaper）

`wallpaper/` 用于将 Cosplay 场照制作成可无缝循环的桌面动态壁纸，以 **Blender Python API（bpy）** 为核心，结合计算机视觉、局部扩散重绘和 2.5D 摄影投射 / 局部三维建模。

- **当前版本**：两幕循环 V0.6，枫林与道场各 480 帧、30 fps，共 16 秒。
- **统一工作流**：阶段定义、依赖检查、指纹跳过、发布校验与清单生成由 `wf.cmd` 统一调度，当前发布定义位于 `workflow/releases/v06.yaml`。
- **主要目录**：`scripts/`（阶段脚本）、`workflow/`（发布与流程定义）、`docs/`（制作记录与路线）、`06_wallpaper/`（Web 壁纸交付包）；本地环境、模型、源素材、Blender 工程与渲染缓存按 `.gitignore` 保留在本地。
- **文档入口**：[wallpaper/README.md](wallpaper/README.md)（版本与交付物）、[wallpaper/docs/workflow.md](wallpaper/docs/workflow.md)（工作流与命令）、[wallpaper/AGENTS.md](wallpaper/AGENTS.md)（工程约束）。

### 常用命令

```powershell
cd wallpaper
.\wf.cmd doctor
.\wf.cmd status
.\wf.cmd run all --dry-run
.\wf.cmd verify
```

渲染和发布依赖于本机 Blender 与本地素材目录，缺少这些资源时 `doctor` / `status` 会给出缺失项。已发布产物和原片只读，新版本应使用新的版本号与输出目录，不要手工修改渲染帧、视频、`release.json` 或工作流状态。
