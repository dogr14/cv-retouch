# CV Retouch · 场照人像精修

在 Windows 上本地完成选区、磨皮、光影调整、调色和出片。用「镜序」工作台手动修图，也可以用 Python 生成多档候选，对照原片逐张审阅。

[开始使用](cv-retouch/README.md) · [工作台指南](cv-retouch/docs/review-m15.md) · [试修脚本](cv-retouch/examples/README.md) · [英文提示词](cv-retouch/prompts/README.md) · [全部文档](cv-retouch/docs/README.md)

## 从一张照片开始

| 想做什么 | 从这里开始 |
| --- | --- |
| 使用同一配方试修一批场照 | [M6.7 统一试修、分步对照与重放](cv-retouch/docs/portrait-m67.md) |
| 手动修一张场照 | [导入与建工程](cv-retouch/docs/workspaces-m19.md) → [选区](cv-retouch/docs/segmentation-m172.md) → [局部图层](cv-retouch/docs/layers-m22.md) |
| 改善肤质与面部光影 | [自然磨皮](cv-retouch/docs/portrait-m66.md) · [局部祛瑕](cv-retouch/docs/portrait-m662.md) · [眼下淡化](cv-retouch/docs/portrait-m663.md) · [明暗塑形](cv-retouch/docs/portrait-m664.md) · [局部肤色](cv-retouch/docs/portrait-m665.md) |
| 跟随参考图调色 | [参考图匹配](cv-retouch/docs/sdk-match.md) → [调整配方](cv-retouch/docs/sdk-grade.md) |
| 检查和导出成片 | [RAW 显影](cv-retouch/docs/media-io-m43.md) · [16 位与广色域](cv-retouch/docs/working-color-m45.md) · [导出前打样](cv-retouch/docs/delivery-proof-m46.md) |

首次使用请先按[安装说明](cv-retouch/README.md#首次配置)准备 Python 3.12、依赖和所需模型。环境就绪后，在仓库根目录用 PowerShell 启动工作台。

~~~powershell
.\cv-retouch\start-review.cmd
~~~

控制台显示 `READY` 后会打开本机审片页。保留窗口，结束时按 `Ctrl+C`。

## 最近的算法试验

**M6.6.5 局部肤色均匀化** 对照同一张脸附近的肤色，减轻小范围偏红、偏黄。22 条可处理记录中，均衡档调整了 12 条，每个通道最多改动 2 级，其余 10 条沿用上版结果。正常观看时变化很轻。[查看适用范围](cv-retouch/docs/portrait-m665.md) · [查看算法](cv-retouch/src/changzhao/portrait/chroma_m665.py)

**M6.6.4 面部明暗塑形** 根据原片光向轻提受光面，压低脸颊外侧的阴影。它通过独立脚本生成候选，工作台的默认处理保持不变。

在 44 张照片的 48 条选人记录中，22 条生成了三档候选，26 条沿用上游跳过结果。保护区内新增变化为 0 像素。该批次未覆盖露额提亮，鼻梁和鼻尖保持锁定。[查看实测数据和限制](cv-retouch/docs/portrait-m664.md) · [查看算法](cv-retouch/src/changzhao/portrait/sculpt_m664.py)

## 仓库结构

| 工程 | 内容 | 开发入口 |
| --- | --- | --- |
| [cv-retouch/](cv-retouch/) | 静态照片精修与审片 | [图像处理](cv-retouch/src/scripts/retouch_core.py) · [本地服务](cv-retouch/src/scripts/review_web.py) · [界面](cv-retouch/src/web/review/desk.js) |
| [wallpaper/](wallpaper/) | 独立的 Blender 动态壁纸工程「雪椿」 | [V0.6 制作记录](wallpaper/docs/two-act-loop-v06.md) · [工作流](wallpaper/docs/workflow.md) · [Web 壁纸包](wallpaper/06_wallpaper/README.md) |

两个工程分别管理环境、产物和版本。精修的模型、原片、试修记录和偏好保存在 `cv-retouch/local/`，需要单独备份。文档中的本机对照图和日志依赖对应的本地工程。协作前请阅读[工作区约定](AGENTS.md)。
