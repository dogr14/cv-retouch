# Agent 工作约定

本工作区包含两个独立工程。开始操作前先确认任务属于哪一个，并读取对应入口：

- **传统人像精修**：`cv-retouch/`。先读 [cv-retouch/README.md](cv-retouch/README.md)，再按任务读取 `cv-retouch/docs/` 下的指南；修图约束和命令以该目录为准。
- **建模与动态壁纸**：`wallpaper/`。先读 [wallpaper/AGENTS.md](wallpaper/AGENTS.md)、[wallpaper/README.md](wallpaper/README.md) 和当前发布定义；工作流命令在该目录执行。

不可越界：

- 不要把一个人像精修的运行产物写入 `wallpaper/`，也不要把建模或发布产物写入 `cv-retouch/`。
- 原片、历史版本与已发布产物只读；修改问题应改源工程、源素材或脚本后重新运行对应阶段。
- 不因整理目录而删除、覆盖或手工编辑渲染帧、视频、Web 包、`release.json` 或工作流状态。
