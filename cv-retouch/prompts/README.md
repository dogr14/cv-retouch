# 人像精修提示词

[精修首页](../README.md) · [试修脚本](../examples/README.md) · [全部文档](../docs/README.md)

## 提出修图需求

从[中文对话示例](retouch_by_chat.md)或[英文修图模板](chat_retouch_runtime.md)开始。写明照片、目标人物、希望改善的部位、要保留的细节和交付形式。完整对话流程见 [M6.5.3 设计稿](../docs/chat-retouch-m653.md)。

> 轻微减淡眼下阴影，保留眼妆、卧蚕、痣和细发。脸型与肤色保持原样。先给我看整图对照和眼下原尺寸裁片。

## 工程治理

[第四轮英文任务书](engineering_hardening_4.md) · 工作台异常恢复、DirectML 实测与 M7.0 对照试验。

[第三轮英文任务书](engineering_hardening_3.md) · 工作台存储、SDK 入口、覆盖率与版本管理。

[第二轮英文任务书](engineering_hardening_2.md) · 工作台 HTTP 分层、导入兼容与检查顺序。

[Engineering Hardening 英文任务书](engineering_hardening.md) · [执行顺序与验收安排](../next/README.md)。用于 M6.9 之后的环境复现、自动化检查、模块整理与发布演练。

## 开发精修算法

工作台开发从 [M6.9 英文任务书](portrait_m69.md)开始，结合[操作与验收记录](../docs/portrait-m69.md)核对选人、试修、局部减弱、版本回退和批量交付。

每项试验先写英文开发任务书，再实现处理逻辑和验收测试。下表按要解决的问题排列。

| 试验 | 英文开发提示词 | 对应算法 | 回归测试 |
| --- | --- | --- | --- |
| M6.6 | [自然磨皮与边缘保护](portrait_m66.md) | [structure_m66.py](../examples/structure_m66.py) | [纹理与边缘](../tests/test_structure_m66.py) |
| M6.6.1 | [小脸阴影提亮](portrait_m661.md) | [recovery_m661.py](../examples/recovery_m661.py) | [提亮范围](../tests/test_recovery_m661.py) |
| M6.6.2 | [局部祛瑕与肤色修复](portrait_m662.md) | [spots_m662.py](../examples/spots_m662.py) | [点位与修补](../tests/test_spots_m662.py) |
| M6.6.3 | [眼下与法令纹淡化](portrait_m663.md) | [relief_m663.py](../src/changzhao/portrait/relief_m663.py) | [阴影与保护区](../tests/test_relief_m663.py) |
| M6.6.4 | [面部明暗塑形](portrait_m664.md) | [sculpt_m664.py](../src/changzhao/portrait/sculpt_m664.py) | [光向与力度](../tests/test_sculpt_m664.py) |
| M6.6.5 | [局部肤色均匀化](portrait_m665.md) | [chroma_m665.py](../src/changzhao/portrait/chroma_m665.py) | [偏色与亮度](../tests/test_chroma_m665.py) |
| M6.6.6 | [光影与脸颈协调](portrait_m666.md) | [finish_m666.py](../src/changzhao/portrait/finish_m666.py) | [纹理与颈部采样](../tests/test_finish_m666.py) |

## 查找其他任务书

- **人物定位**　[多尺度人脸复核](stability_m642.md) · [人物选择与保护](protection_m643.md) · [局部选区](segmentation_m172.md)
- **肤质与轮廓**　[肤质试验](skin_m65.md) · [疑点复核](skin_m651.md) · [选点试修](selective_m652.md) · [下颌曲线](jaw_curve_m36.md)
- **调色与交付**　[参考图配色](reference_match.md) · [滤镜](open_filters.md) · [RAW 显影](raw_io_m43.md) · [照片工程包](photo_package_m42.md)
- **工作台与 Agent**　[局部图层](layers_m22.md) · [独立脚本运行](agent_runtime_m60.md) · [对话试修开发方案](chat_retouch_m653.md)
