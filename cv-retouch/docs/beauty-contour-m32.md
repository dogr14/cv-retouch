# M3.2　五官调整、透明轮廓与全尺寸导出

重启[本地工作台](../start-review.cmd)，打开照片，展开「液化模板」。现在共 18 套。点「全部运行」查看原图、分析、局部和最终对比。后端执行全部变形，前端显示只读工作本。Agent 也可以直接读写 JSON 计划。

## 选择模板

[前 9 套](beauty-templates-m31.md)包括脸型、眼睛、下巴和身体比例，继续保持 Alpha。以下 5 套也保持 Alpha，适合普通照片和透明 PNG。正负值代表两个方向，百分比相对于各自的局部基准。

| 模板 | 参数与默认值 | 范围 | 观察位置 |
| --- | --- | --- | --- |
| [微收眼距](../config/beauty/14_eye_spacing.json) | eye_spacing −1.5 | ±4 | 以两眼中心距离为基准，两眼各移动一半。检查鼻梁和眼妆 |
| [轻提外眼角](../config/beauty/15_eye_corners.json) | outer_canthus_lift +2 | ±6 | 以每只眼睛的宽度为基准。正值向上，保持眼中心和内眼角 |
| [收窄鼻翼](../config/beauty/16_nose.json) | nose_width −3 | ±6 | 按鼻翼两端连线缩放，注意侧脸、鼻孔和人中 |
| [微丰双唇](../config/beauty/17_lips.json) | lip_height +4 | ±8 | 上下唇整体纵向缩放，张嘴时牙齿也可能受影响 |
| [微收嘴角间距](../config/beauty/18_mouth.json) | mouth_width −2 | ±5 | 以嘴角连线为横轴，检查唇线和嘴角 |

以下 4 套专用于已抠出、带透明背景的单人 RGBA 图片。默认保护配饰、面部皮肤和头发。人物边缘附近需要保留可移动的透明空间，套用原模板中的 background 保护可能使外缘无法移动。

| 模板 | 参数与默认值 | 定位与限制 |
| --- | --- | --- |
| [透明轮廓 · 收肩](../config/beauty/10_contour_shoulders.json) | shoulder_width −2 | 靠两侧肩点定位，检查袖口和肩饰 |
| [透明轮廓 · 收腰](../config/beauty/11_contour_waist.json) | waist_width −4 | 沿肩髋轴的 53% 至 69% 取横截面，至少一侧需找到连续外缘。宽袖或手臂遮挡时可能拒绝 |
| [透明轮廓 · 瘦上臂](../config/beauty/12_contour_arms.json) | upper_arm_width −3 | 沿肩肘轴采样实际外缘，只处理定位成功的一侧或两侧。衣袖也会跟着变形 |
| [透明轮廓 · 长颈](../config/beauty/13_contour_neck.json) | neck_length +4 | 固定下巴，在肩线附近向下推移。改变视觉颈长，检查领口、发梢和项链 |

## Agent 组合方式

相邻的五官调整放进同一个 beauty 步骤。身体外轮廓放在最后一步并单独设置 silhouette。若需要保护手持物，可在 protect 里追加已保存的选区编号。

```json
{
  "pipeline": "portrait/1",
  "scope": {"whole": true},
  "protect": ["accessories", "hair"],
  "steps": [
    {"op":"beauty", "protect":["background","clothes"],
     "adjust":{"eye_size":3,"outer_canthus_lift":1,"nose_width":-2}},
    {"op":"beauty", "silhouette":true, "protect":["face_skin"],
     "adjust":{"upper_arm_width":-3}}
  ]
}
```

身体模板使用已有 GPU 姿态检测，颈部同时使用人脸关键点。脚本根据可用点位固定前臂和手部，收腰时也会尽量避开上臂。遮挡和宽松衣物可能使定位失准。检查局部图之后再导出。

### 手动指定透明边缘

腰线被遮住时，先确认想移动的是哪段可见衣料边缘。[DSC_2709 衣袖示例](../config/contour_push_DSC_2709.json)按该原片量取两个起点，沿水平方向各内移约 33 像素。坐标仅适用于这一张图。其他照片请从预览或 Alpha 边界重新量取，避免移动错误的部位。

在 liquify 最后一步传入 silhouette 为 true 和 moves。start、end 均为左上角起算的归一化坐标，radius 相对短边，位移上限为半径的 15%。每个起点附近必须存在 Alpha 128 的分界。这一路径不推理手臂位置，需用 protect 指定要固定的区域。多个推移按同一张底图计算并合成为一次采样。

### 导出

启动本地服务后在 cv-retouch 目录执行。把照片编号、工程和端口替换为实际值。要只看效果，省略 --export-png。工作台顶部原有的导出按钮仍使用已确认图层。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$photo = @('--project','default','--port','8765','--id','<24位照片编号>')
$view = & $py src/scripts/local_agent.py color open @photo | ConvertFrom-Json
& $py src/scripts/agent_notebook.py @photo --revision $view.revision --plan config/beauty/12_contour_arms.json --cell review --export-png
```

- --export-png 适用于包含最终 review 的 portrait/1 运行。--cell review 会从底图执行所需的全部步骤。省略 --cell review 可同时保存前面各格的审阅输出。也可以把 --plan 换成 --book 和已下载的同工程、同照片、同版本工作本路径。
- 命令返回运行编号、工作本路径和本地 PNG 下载地址。使用 --detach 时用 --status 查询最终 png 字段。每次生成独立的工程导出目录，包含 retouched.png、recipe.json、profile.json 和 retouch.ipynb。默认工程保存在 local/processed/review-local/exports/运行编号/，独立工程保存在对应工程目录下。可刷新工作台，在「导出成片」查看。
- 导出会重新运行最终检查，并校验写入 PNG 回读的像素摘要。配方依赖当前工程中的底图、已保存的选区和模型。原片、历史版本和未确认的编辑保持不变。

## 边界与验证

普通步骤要求 Alpha 不变。外轮廓步骤按预乘透明度采样，保留最终全透明像素原有的隐藏 RGB。仅允许在局部变形区、完全选中且未保护的像素上改变透明度。移动必须达到最少的可见边界像素数。外轮廓不支持 prevent_clipping，不会生成或补齐真实背景。

metrics.contour.gained 和 lost 分别统计从透明侧跨到主体侧、从主体侧跨到透明侧的像素数，阈值为 Alpha 128。alpha_outside、outside_changed 和 protected_changed 均须为 0。颜色统计只比较前后均不透明的像素。面积变化不代表人体尺寸或审美质量。

在独立临时工程中，DSC_2709 的 5 套五官模板、收肩、长颈、上臂及指定点衣袖推移均通过检查。DSC_2709 和 DSC_2692 的上臂分别有 11,377 和 3,766 个像素移到透明侧。DSC_2709 的 5504 × 8256 RGBA PNG 导出已核对下载内容、像素摘要、配方及工程记录。现有 7 张照片的腰部均受遮挡或裁切，自动收腰仅在合成轮廓上验证收窄与扩宽。透明背景的实际边缘质量仍取决于输入抠图。

[变形脚本](../src/scripts/beauty_warp.py) · [人像管线](../src/scripts/portrait_pipeline.py) · [几何测试](../tests/test_beauty_warp.py) · [导出测试](../tests/test_portrait_pipeline.py) · [英文任务书](../prompts/beauty_contour_m32.md)
