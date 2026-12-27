# 传统人像精修（CV Retouch）

本目录是本地静态人像精修子项目。它用 NumPy、OpenCV、Pillow 和 ONNX Runtime DirectML 完成选区、分频磨皮、局部液化、调色、审片和配方重放，不生成人物主体，也不参与 `wallpaper/` 的壁纸建模与发布流程。

人像精修相关的说明、提示词、脚本、Skill、测试和输出都收在本目录，和 `wallpaper/` 中的 `01_analysis`～`06_wallpaper`、`04_blender`、`scripts`、`workflow` 等建模工程分开。

工作区总览见[根目录 README](../README.md)。

## 入口

- **M6.6.4 面部明暗塑形（试验）**　[效果对照与实测](docs/portrait-m664.md) · [英文开发提示词](prompts/portrait_m664.md) · [单图与批量试修](examples/batch_m664.py)

- **M6.6.3 眼下与法令纹阴影淡化（试验）**　[原尺寸对照与实测](docs/portrait-m663.md) · [英文开发提示词](prompts/portrait_m663.md) · [单图与批量试修](examples/batch_m663.py)

- **M6.6.2 局部祛瑕与肤色修复（试验）**　[逐点对照与实测](docs/portrait-m662.md) · [英文开发提示词](prompts/portrait_m662.md) · [预览与指定修补](examples/batch_m662.py)

- **M6.6.1 小脸阴影自适应提亮（试验）**　[原尺寸对照与实测](docs/portrait-m661.md) · [英文开发提示词](prompts/portrait_m661.md) · [单图与批量试修](examples/batch_m661.py)

- **M6.6 自然磨皮与边缘保护（试验）**　[原尺寸对照与实测](docs/portrait-m66.md) · [英文开发提示词](prompts/portrait_m66.md) · [单图与批量试修](examples/batch_m66.py)

- **M6.5.3 对话试修（设计稿）**　[中文方案](docs/chat-retouch-m653.md) · [英文开发任务书](prompts/chat_retouch_m653.md) · [英文修图提示词](prompts/chat_retouch_runtime.md) · [中文指令示例](prompts/retouch_by_chat.md)。无需打开审片页或手动导出标注。

- **参考图调色**　用 `cz.match(photo, reference)` 生成可编辑的调色配方，再交给 `cz.grade()`。见[使用指南与验证结果](docs/sdk-match.md) · [受限运行示例](examples/agent_match.py) · [英文开发提示词](prompts/reference_match.md)

- **Python 调色**　用 `cz.grade()` 编辑。`cz.looks()` 提供[基础配方与局部调色](docs/sdk-grade.md)，`cz.filters()` 提供[五款开源滤镜与本地 .cube 接入指南](docs/open-filters.md)。[对照示例](examples/agent_grade.py) · [英文开发提示词](prompts/open_filters.md)

- **M6.5.2 人工确认后逐点试修**　[操作与验收](docs/selective-m652.md) · [英文任务书](prompts/selective_m652.md) · [本机逐点审片页](local/projects/20261227-M652-review/work/review.html) · [试修入口](examples/select_m652.py)

- **M6.5.1 皮肤疑点复核与强度校准**　[局部试淡、同档对照与实测](docs/skin-m651.md) · [英文任务书](prompts/skin_m651.md) · [受限试修入口](examples/batch_m651.py) · [局部试淡入口](examples/spot_review_m651.py)

- **M6.5 皮肤精修试验**　[单图使用、三档审片与实测](docs/skin-m65.md) · [英文任务书](prompts/skin_m65.md) · [受限试修入口](examples/batch_m65.py)

- **M6.4.3 人物选择与面部保护**　[单图使用、复测与审片](docs/protection-m643.md) · [英文任务书](prompts/protection_m643.md)

- **M6.4.2 多尺度人脸复核**　[复现与留出组结果](docs/stability-m642.md) · [英文任务书](prompts/stability_m642.md)

- **M6.4.1 跨图重试与误拒复核**　[复现与实测](docs/stability-m641.md) · [英文任务书](prompts/stability_m641.md)

- **M6.4 跨图稳定性试验**　[操作与结果](docs/stability-m64.md) · [英文任务书](prompts/stability_m64.md)

- **M6.0 Agent 独立试修**　[本地 Python 接口、低权限运行与重放](docs/agent-runtime-m60.md) · [英文任务书](prompts/agent_runtime_m60.md) · [示例](examples/agent_preview.py)。用项目虚拟环境 `import changzhao as cz`，通过 `cz.tools()` 查询已有能力。

- **独立脚本修图工程**　[双击新建文件夹](new-project.cmd) · [分轮试修、保留成片和清理](docs/retouch-jobs.md)。同一任务共用一个 `local/projects/<日期-工程名>/`。工作台继续使用原有工程和回收站。

- **M5.3 自动优化下颌曲线（实验）**　[工作台与 Agent 用法、筛选依据及回归结果](docs/agent-jaw-m53.md) · [搜索与测量](src/scripts/jaw_optimize.py) · [本地客户端](src/scripts/agent_jaw.py)

- **M5.2 下颌曲线与手绘液化权重（实验）**　[工作台操作、Agent 重放与单图实测](docs/agent-jaw-m52.md) · [曲线与权重](src/scripts/jaw_edit.py) · [编辑器](src/web/review/jaw-editor.js)

- **M5.1 下颌局部分割与边缘验证（实验）**　[三组对照与用法](docs/agent-jaw-m51.md) · [局部分割](src/scripts/jaw_detail.py) · [边缘测量](src/scripts/audit_jaw_edges.py)

- **M5.0d 自动下颌局部预览（实验）**　[操作和实测](docs/agent-jaw-m50d.md) · [Agent 客户端](src/scripts/agent_jaw.py) · [定位和位移检查](src/scripts/jaw_auto.py)

- **M5.0c 保存曝光候选为可编辑图层**　[提交、改值、撤销与迁移](docs/agent-commit-m50c.md) · [提交校验](src/scripts/agent_commit.py)

- **M5.0b Agent 读取手改蒙版与候选对比**　[用法与限制](docs/agent-masks-m50b.md) · [客户端](src/scripts/agent_skin.py) · [架构与 M5.0a](docs/agent-api-m50.md)

- **M4.7 复用打样成片**　[工作台、Agent 与实测耗时](docs/proof-reuse-m47.md) · [暂存与校验](src/scripts/proof_session.py) · [复用回归测试](tests/test_proof_session.py)

- **M4.6 导出前打样**　[母版对比、色域偏差和 Agent 用法](docs/delivery-proof-m46.md) · [打样回归测试](tests/test_delivery_proof.py) · [Edge 色卡验证](tests/check_proof.py)

- **M4.5 广色域精修与高精度调色**　[工作色域、交付和抽样检查](docs/working-color-m45.md) · [Display P3 TIFF 规格](config/export_p3_tiff.json) · [广色域回归测试](tests/test_working_color.py)

- **M4.4 高精度精修与显影版本**　[工作台、位深与使用限制](docs/precision-m44.md) · [16 位 TIFF 导出规格](config/export_16bit_tiff.json) · [精度回归测试](tests/test_precision.py)

- **M4.3 RAW 显影与多格式导出**　[使用、验证与限制](docs/media-io-m43.md) · [原始设计](docs/raw-io-m43.md) · [英文任务书](prompts/raw_io_m43.md)

- **M4.2 单张照片工程包**　[导出、迁移与恢复编辑](docs/photo-package-m42.md) · [英文任务书](prompts/photo_package_m42.md)

- **M4.1 缓存生命周期**　[自动回收与手动清理](docs/cache-lifecycle-m41.md) · [容量配置](config/cache_policy.json) · [英文任务书](prompts/cache_lifecycle_m41.md)

- **M3.9 / M4.0 照片工程与回收站**　[资源归属、磁盘占用与恢复](docs/photo-projects-m40.md) · [英文任务书](prompts/photo_projects_m39_m40.md)

- **本机 Agent 悬浮球**　[支持的 Agent、状态判定与限制](docs/agent-links.md) · [检测脚本](src/scripts/agent_links.py) · [悬浮球界面](src/web/review/agent-links.js)

- **M3.8 下颌连续位移实验**　[原片与工作台对照](docs/jaw-coverage-m38.md) · [实测程序](src/scripts/benchmark_shadow.py) · [英文任务书](prompts/jaw_coverage_m38.md)
- **M3.7 下颌阴影与遮挡**　[使用与失败样本](docs/jaw-shadow-m37.md) · [实测程序](src/scripts/benchmark_shadow.py) · [英文任务书](prompts/jaw_shadow_m37.md)
- **M3.6 连续下颌线实验**　[对照与失败样本](docs/jaw-curve-m36.md) · [实测程序](src/scripts/benchmark_curve.py) · [英文任务书](prompts/jaw_curve_m36.md)

- **M3.5 下颌网格定位实验**　[实测与复现](docs/jaw-line-m35.md) · [可选模型来源](config/face_mesh_478.json) · [英文任务书](prompts/jaw_line_m35.md)

- **M3.4 自然瘦脸与液化实验**　[使用、对比与失败样本](docs/natural-face-m34.md) · [参数表](config/face_slim_v1.json) · [保守示例](config/natural_jaw.json) · [英文任务书](prompts/natural_face_m34.md)

- **M3.3 人像比例分析**　[测量、试调与重跑](docs/portrait-proportions-m33.md) · [分析脚本](src/scripts/portrait_proportions.py) · [英文任务书](prompts/portrait_proportions_m33.md)

- **M3.2 五官、透明轮廓与全尺寸 PNG**　[模板和导出指南](docs/beauty-contour-m32.md) · [后台命令](src/scripts/agent_notebook.py) · [英文任务书](prompts/beauty_contour_m32.md)

- **M3.1 人像液化模板**　[GitHub 调研、模板与参数](docs/beauty-templates-m31.md) · [模板目录](config/beauty/) · [变形脚本](src/scripts/beauty_warp.py) · [英文任务书](prompts/beauty_templates_m31.md)

- **M3.0 Agent 混合人像精修**　[后台编排与工具参数](docs/portrait-pipeline-m30.md) · [示例计划](config/agent_portrait_m30.json) · [英文开发提示词](prompts/portrait_pipeline_m30.md) · [启动工作台](start-review.cmd)

- **M2.9 Agent 后台运行与审阅**　[队列、重跑、对比与 CLI](docs/agent-timeline-m29.md) · [英文开发提示词](prompts/agent_timeline_m29.md) · [启动工作台](start-review.cmd)

- **M2.8 中间标签页与 Agent 候选比较**　[工作 Notebook 与运行指南](docs/agent-notebook-m28.md) · [英文开发提示词](prompts/agent_notebook_m28.md) · [调色示例](config/agent_review_m28.json) · [启动工作台](start-review.cmd)

- **M2.7 Agent 图像感知与审片**　[只读分析、指标与实测](docs/agent-perception-m27.md) · [Agent 运行指南](prompts/perception_runtime_m27.md) · [英文开发提示词](prompts/agent_perception_m27.md)

- **M2.6 Agent 分区调色与亮度蒙版**　[参数与实测](docs/agent-color-m26.md) · [Agent 运行指南](prompts/color_runtime_m26.md) · [英文开发提示词](prompts/agent_color_m26.md) · [五步示例](config/agent_color_m26.json)

- **M2.5 Agent 调色引擎**　[无浏览器调用与验证](docs/agent-color-m25.md) · [Agent 工具说明](prompts/color_runtime_m25.md) · [英文开发提示词](prompts/agent_color_m25.md) · [示例方案](config/agent_color_m25.json)

- **M2.4 局部实时预览**　[前后对比、缓存与性能实测](docs/layer-preview-m24.md) · [启动工作台](start-review.cmd)

- **M2.3 导入性能优化**　[测量方法、缓存范围和验收结果](docs/import-performance-m23.md) · [基准脚本](src/scripts/benchmark_import.py)

- **M2.2 工作台局部精修层**　[添加、排序、调整与重放](docs/layers-m22.md) · [英文开发提示词](prompts/layers_m22.md) · [启动工作台](start-review.cmd)

- **M2.1 人像精修脚本**　[命令、功能覆盖与 GitHub 调研](docs/portrait-tools-m21.md) · [英文开发提示词](prompts/portrait_tools_m21.md) · [示例配方](config/portrait_m21.json)。独立 CLI，尚未接入工作台。

- **M2.0 蒙版与 Agent 工作台**　[当前操作指南、处理记录与 CLI](docs/agent-workspace-m20.md) · [英文开发提示词](prompts/agent_workspace_m20.md) · [启动工作台](start-review.cmd)

- **M1.9 独立修图工程**　[新建、切换、工程预设与 Agent 定位](docs/workspaces-m19.md) · [英文开发提示词](prompts/workspaces_m19.md) · [启动工作台](start-review.cmd)
- **M1.8 工程文件与单图编辑**　[使用说明和 GitHub 选型](docs/workspace-m18.md) · [英文开发提示词](prompts/workspace_m18.md) · [启动工作台](start-review.cmd)
- **M1.7.3.1 已实现 · 交给 Agent**　[选区交接、同图预览与连续修改](docs/local-agent-m1731.md) · [启动工作台](start-review.cmd) · [CLI](src/scripts/local_agent.py)
- **M1.7.3 设计稿 · 蒙版内的自然语言修图**　[操作流程、接口和验收](docs/local-agent-m173.md) · [英文规划提示词](prompts/local_agent_m173.md)
- **M1.7.2 单图智能选区**　[五官、手部、四肢和 SAM 点选](docs/segmentation-m172.md) · [英文提示词](prompts/segmentation_m172.md) · [Agent 客户端](src/scripts/local_agent.py)
- **M1.7.1 人像精细分割**　[使用、GitHub 选型和三图实测](docs/segmentation-m171.md) · [英文提示词](prompts/segmentation_m171.md) · [分割核心](src/scripts/portrait_masks.py)
- **M1.7 单图自动调肤**　[使用说明和实测](docs/single-agent-m17.md) · [英文开发提示词](prompts/single_agent_m17.md) · [Agent 命令行](src/scripts/search_agent.py)
- **单图精修 · 快速预览与参数历史**　[双击启动](start-review.cmd) · [使用、接口和测速](docs/review-m15.md) · [英文提示词](prompts/preview_m162.md)
- **M1.6.1.2 多蒙版合成、局部磨皮和明暗塑形**　[操作指南和 Agent 示例](docs/local-stack-m1612.md) · [英文提示词](prompts/local_stack_m1612.md) · [渲染核心](src/scripts/local_grade.py)
- **M1.6.1.1 命名选区与局部微调**　[画笔、后台存储、Agent 示例与开源方案](docs/local-masks-m1611.md) · [英文提示词](prompts/local_masks_m1611.md) · [Agent 客户端](src/scripts/local_agent.py)
- **M1.6.1 本地 Web 审片台 · 镜序**　双击 [start-review.cmd](start-review.cmd) · [蒙版、调参与接口](docs/review-m15.md) · [蒙版开发提示词](prompts/review_masks_m161.md) · [页面源码](src/web/review/index.html) · [本地服务](src/scripts/review_web.py)
- **M1.4 已实现 · 面部细节与配对校准**　[使用方法与对照](docs/pearl-m14.md) · [英文提示词](prompts/pearl_m14.md) · [命令行](src/scripts/style_m14.py) · [局部算法](src/scripts/pearl_detail.py)
- **M1.3 已实现 · 自动人脸与全身珠光厚涂**　[三图实测与复用方法](docs/pearl-m13.md) · [英文提示词](prompts/pearl_m13.md) · [命令行入口](src/scripts/style_m13.py) · [调色核心](src/scripts/pearl_core.py)
- **M1.2 已实现 · 单图与多图风格提取**　[五图实测、固定套用与限定范围搜索](docs/style-m12.md) · [命令行入口](src/scripts/style_m12.py) · [RGB 曲线与分离色调](src/scripts/style_curves.py)
- **M1.1 已实现 · 分区调色与肤色保护**　[使用指南与五图对照](docs/region-grade-m11.md) · [分区 CLI](src/scripts/style_m11.py) · [拟合与 HSL](src/scripts/region_grade.py)
- **M1 已实现 · 本地风格拟合 CLI**　[运行说明与验证记录](docs/style-learning-v02/README.md) · [Plus 与 DeepSeek 省额度分工](docs/model-routing/README.md) · [命令行入口](src/scripts/style.py)
- **摄影师审美学习 v0.2（设计稿）**　[发图与开发提示词](prompts/style_learning_v02.md) · [技术路线及 GitHub 选型](docs/style-learning-v02/roadmap.md) · [固定参数示例](docs/style-learning-v02/direct.settings.json) · [搜索范围示例](docs/style-learning-v02/style.profile.json)

| 用途 | 入口 |
| --- | --- |
| v0.3 场照精修与低 Token 调用 | [docs/studio.md](docs/studio.md) |
| 按部位选区、液化与调色 | [docs/parts.md](docs/parts.md) |
| 基础命令、环境与模型 | [docs/retouch.md](docs/retouch.md) |
| 本地精修工作台方案（设计稿，尚未实施） | [docs/portrait-agent-v01/portrait-agent-plan.md](docs/portrait-agent-v01/portrait-agent-plan.md) |
| 人像精修提示词 | [prompts/portrait_agent_v01.md](prompts/portrait_agent_v01.md) |
| 供 Agent 调用的 Skill | [skills/changzhao-retouch/SKILL.md](skills/changzhao-retouch/SKILL.md) |

## 常用命令

在 `cv-retouch` 目录运行：

```powershell
$py = '.\local\env\.venv\Scripts\python.exe'
$src = 'local/inputs/DSC_2692.png'
$job = & $py -B -X utf8 src/scripts/retouch_job.py new 'DSC_2692-漫展'
& $py src/scripts/studio.py --input $src --job $job --select face right_hand left_hand
& $py -m unittest discover -s tests -v
```

完整参数、选区、配方重放和新输出目录的约定见上面的指南。原片和历史版本只读，每次处理使用新的输出目录。

## 目录

```text
cv-retouch/
├── src/
│   ├── scripts/        选区、推理、修图和审片脚本
│   └── web/review/     本地审片台前端
├── docs/               人像精修说明、方案与 Notebook 模板
├── prompts/            人像精修提示词
├── config/             默认配方、人像模板和 Agent 示例
├── skills/             Agent Skill
├── tests/              自动化测试
├── local/              本地数据与环境，默认不纳入 Git
│   ├── env/            Python 虚拟环境
│   ├── models/         本地模型与许可证
│   ├── inputs/         原片
│   ├── projects/       独立脚本任务，每个工程分 work 和 final
│   ├── analysis/       选区分析输出
│   ├── processed/      修图输出、项目数据库和历史配方
│   ├── cache/          推理缓存
│   └── checks/         本地检查与实验记录
├── README.md
├── requirements.txt
└── start-review.cmd
```

脚本、测试和服务通过 `src/scripts/project_paths.py` 解析项目根、源码和 `local/` 目录。运行数据只写入 `local/`；备份时保留整个 `local/`，但不要把它提交到 Git。

## 边界

- 只处理静态图像和已有配方，不调用 `wallpaper/wf.cmd`、Blender 阶段或壁纸发布校验，不改变活动发布。
- 人物身份优先：保留原片的脸型、五官、妆面和服装。需要局部生成时，必须保留输入、提示词、蒙版、模型与参数。
- 人像精修的 `local/analysis/`、`local/processed/` 与 `wallpaper/` 中的同名目录是两套数据，不要混用。
- `wallpaper/` 中的 `01_analysis`～`06_wallpaper`、`04_blender`、`scripts`、`workflow` 等仍属于壁纸建模工程，项目入口见 [wallpaper/README.md](../wallpaper/README.md)。
