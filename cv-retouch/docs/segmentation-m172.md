# M1.7.2 单图智能选区

[英文开发提示词](../prompts/segmentation_m172.md) · [选区算法](../src/scripts/smart_regions.py) · [Agent 客户端](../src/scripts/local_agent.py) · [复现实验](../src/scripts/review_regions.py)

## 怎么用

1. 运行 [start-review.cmd](../start-review.cmd)。已经打开旧版时先关闭旧服务，再按新窗口的 READY 地址打开。进入「蒙版 → 局部选区」。旧照片可以直接使用。若身体皮肤和衣服的分界较粗，可先在「蒙版」里选择「精细重分割」，它会保留旧版并另建一版。
2. 先选部位和合并方式，再点「生成选区」。左右以模特自身为准。「替换」从头选，「加入」按每格较大权重合并，「减去」按新蒙版强度扣除。下方原有彩色分区按钮直接替换选区。
3. 遇到漏选的手指，在下拉框选「点选物体」并选「加入」，点「＋ 选中」后在手指内部点一下。点「－ 排除」在邻近的衣服上点一下，生成后检查。针对额饰误选可单独点选饰品再用「减去」。最多 16 个点，可撤点、清空提示点或切换三个候选。清空点不改变已有蒙版，撤销操作可还原上一次生成前的蒙版。
4. 青色显示选区，红色为保护层。用添加笔和擦除笔修边，填写名称后点「保存选区」。保存会冻结当时的修图参数、保护层和最终灰度权重。提示点只在当前编辑会话内有效。切换已保存选区或照片前应先保存草稿。
5. 调整曝光、冷暖、饱和度、磨皮或明暗塑形，检查「局部预览」后使用「局部导出」。磨皮还受冻结肤质权重约束。需要多个独立调整时按[图层指南](local-stack-m1612.md)合成。普通导出不包含这些局部调整。

## 分区来源

| 区域 | Agent 标识 | 生成方法与注意事项 |
| --- | --- | --- |
| 嘴唇、双眼 | lips、eyes | 用 68 点定位局部裁片，SAM 2.1 返回三个候选，按与关键点轮廓的交并比选择，抑制过度扩张。唇部还使用局部色差和内唇轮廓。双眼包含眼妆的风险较高 |
| 眉毛 | brows | 沿眉部关键点生成近似笔带，适合用作画笔起点 |
| 左手、右手 | left_hand、right_hand | RTMPose 21 点定位单手，SAM 2.1 裁片识别，用掌部色差压低白布误选。交叉手、手套和有色灯光需复核 |
| 手臂、腿部 | arms、legs | 骨架附近与已有身体皮肤取交集。腿部还使用关节落点所在的连通区域。遮挡、出框或低置信时可能无结果 |
| 面部、身体、头发、服装、配饰 | face、body、hair、clothes、accessories | 使用当前版本冻结标签，向内羽化 |
| 自定义物体 | point | SAM 2.1 正负点，检查返回蒙版是否满足提示点及保护层 |

沿用本机 RTMPose、MediaPipe 六类标签和 SAM 2.1 Hiera Tiny。没有引入其他面部解析或全身解析权重。推理由 DirectML 在 RTX 2060 上执行。图像代理长边至多 1280，灰度选区为 1024 × 1024，保留当前照片最近一次编码与解码缓存。全尺寸导出时按原片透明度再次保护。精细发丝、微小高光仍受网格限制。

## Agent 操作

使用服务窗口显示的端口。在 PowerShell 执行以下命令，前两次调用仅查询。带 `--save-as` 时才会保存选区。

```powershell
Set-Location E:\changzhao\cv-retouch
$py = '.\local\env\.venv\Scripts\python.exe'
$port = 8765
& $py -X utf8 -B src/scripts/local_agent.py --port $port
$photo = Read-Host '照片 ID'
$job = @('--port', $port, '--id', $photo)
& $py -X utf8 -B src/scripts/local_agent.py @job --part lips
$lip = & $py -X utf8 -B src/scripts/local_agent.py @job --part lips --save-as lip | ConvertFrom-Json
& $py -X utf8 -B src/scripts/local_agent.py @job --selection $lip.selection --saturation 8
& $py -X utf8 -B src/scripts/local_agent.py @job --part right_hand --from-selection $lip.selection --save-as hand
```

- 默认使用该图初始参数和空保护层。要延续网页调整，先在网页保存一个选区，再传入 `--from-selection 同一照片的完整选区编号`。只继承参数及保护层，重新生成区域形状。单独传 `--mask` 可以指定保护层，两者互斥。
- 点选示例为 `--part point --point 0.70 0.43 --negative 0.62 0.30`，坐标针对 2692 测试图。左上角为原点，横纵分别按图宽、图高归一化。可选 `--candidate 0`、`1`、`2` 对应页面候选 1、2、3。
- 预览确认后，在使用 `--selection` 的局部调整命令末尾追加 `--export`。完整导出目录保留配方、local.png、retouch.ipynb 和成片。生成草稿不会创建 Notebook 或写入偏好。

## 接口与实测

本机 `GET /api/registry` 的 `regions` 字段提供版本、分区与点数限制。`POST /api/regions` 沿用 `X-Desk: 1` 和 JSON 请求头。必填 id、part，可选 mask，点选模式另传 point、negative 和 candidate。返回 info 和 weights，后者是按行排列的 1024² 个 uint8 字节的 Base64。使用[已有保存与预览接口](local-masks-m1611.md)继续。info.pixels 统计非零网格数，候选与关键点的重合程度无法代替人工标注的准确率。

本机使用三张 M1.4 历史样片，在隔离工作台分别请求七类新增区域。共得到 19 份草稿，2709、2718 的腿部不可靠，程序拒绝生成。2692 蹲姿两腿均可选中，浅色鞋面有误选。2709 胸前手指可单独选出，侧脸眼部有偏移。2718 的眼部会带入部分眼妆，手腕和手臂有重叠。首次测试修复了 Windows 子进程中文输出解码问题。最终复测 2692 的嘴唇饱和度加 8，局部调整改变 16,084 个原图像素，导出选区与保存的灰度图逐格一致，Notebook 存在。临时数据库与测试成片随实验清理，保留下列诊断文件。

[分区图](../local/processed/m172-study-04/parts.jpg) · [分区数据](../local/processed/m172-study-04/report.json) · [Agent 验证结果](../local/processed/m172-study-04/agent.json)

复测时选择不存在的新目录。

```powershell
& $py -X utf8 -B src/scripts/review_regions.py --out local/processed/m172-recheck
& $py -X utf8 -B -m unittest discover -s tests
```
