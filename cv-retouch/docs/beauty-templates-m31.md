# M3.1　脸型、眼睛和身体比例模板

重启[本地工作台](../start-review.cmd)，打开照片，展开左侧「液化模板」。点击模板只会打开只读工作本。点「全部运行」查看分析、局部效果和全流程对比，也可以只运行第 3 格。运行记录由[后台队列](agent-timeline-m29.md)保存，原片和已确认版本均保持不变。

## GitHub 调研

| 项目 | 核对结果 |
| --- | --- |
| [Krita](https://github.com/KDE/krita) | 想手动修饰局部时可直接使用桌面软件的[液化工具](https://docs.krita.org/en/reference_manual/tools/transform.html#liquify)。支持在选区内操作。 |
| [GPUPixel](https://github.com/pixpark/gpupixel/blob/main/src/filter/face_reshape_filter.cc) | C++ 中包含瘦脸、眼睛放大的着色器。仓库采用 [Apache-2.0](https://github.com/pixpark/gpupixel/blob/main/LICENSE)。适合参考局部变形的作用半径。 |
| [ComfyUI-FaceBeauty](https://github.com/liyebin520555/ComfyUI-FaceBeauty/blob/main/face_beauty.py) | Python 里可以找到 slim_face、enlarge_eyes、smile_morph。代码采用 [MIT](https://github.com/liyebin520555/ComfyUI-FaceBeauty/blob/main/LICENSE)。[原项目](https://github.com/liyebin520555/ComfyUI-FaceBeauty)使用 MediaPipe 478 点，本工程继续使用已有的 68 点。 |
| [Body Size Simulator](https://github.com/suna-saal/Body-Size-Simulator-Prototype/blob/main/src/body_size_simulator/transform.py) | 从肩、髋估计腰部控制点，结合人体分割和薄板样条变形。代码采用 [MIT](https://github.com/suna-saal/Body-Size-Simulator-Prototype/blob/main/LICENSE)。 |
| [BeautyFace](https://github.com/viviwu/BeautyFace#readme) | Swift 项目的[颈肩估计](https://github.com/viviwu/BeautyFace/blob/master/Packages/BFAlgorithms/Sources/BFAlgorithms/Body/NeckShoulderEstimator.swift)用于平滑脸到肩的位移。没有找到独立的颈长模板或明确的仓库级开源许可。 |
| [FlowBasedBodyReshaping](https://github.com/JianqiangRen/FlowBasedBodyReshaping#license) | CVPR 2022 人体变形研究实现，README 标明仅限学术和非商业用途，未引入代码或模型。 |
| [UyaliBeautySDK](https://github.com/daiyangyang945/UyaliBeautySDK#license) | 功能列表包含颈长、肩线和身形。移动端交付包含预编译 SDK，免费与商业功能分开。未找到可直接复用的开源颈长算法。 |

本次只查阅上游仓库、许可和部分源文件。下列模板使用本项目独立实现的[局部变形脚本](../src/scripts/beauty_warp.py)，没有复制上游代码、安装外部 SDK 或下载模型。

## 9 份可直接运行的计划

数值是局部变形的有符号百分比参数。负值缩小、收窄或缩短，正值放大、加宽或拉长。边缘衰减、保护蒙版和人物透视都会影响最终变化。照片上的实际尺寸应对照检查，不代表真实人体测量值。

| 模板 | 默认参数 | 主要检查位置 |
| --- | --- | --- |
| [轻收下颌](../config/beauty/01_jaw.json) | jaw_width −3 | 下颌两侧、耳饰、发丝 |
| [柔和 V 脸](../config/beauty/02_soft_v.json) | cheek_width −1.5、jaw_width −3.5、chin_length +1 | 脸颊到下巴的弧线 |
| [双眼微放大](../config/beauty/03_eyes.json) | eye_size +4 | 两眼独立定位，检查睫毛、外眼角和眼线 |
| [缩短下巴](../config/beauty/04_chin.json) | chin_length −2 | 下唇间距和下颌线 |
| [拉长颈部](../config/beauty/05_neck_length.json) | neck_length +4 | 固定下巴，肩线附近向下推移，检查项链与领口 |
| [收窄颈部](../config/beauty/06_neck_width.json) | neck_width −3 | 下巴与肩线之间的颈侧 |
| [收窄肩线](../config/beauty/07_shoulders.json) | shoulder_width −2 | 左右肩点、肩甲和袖口 |
| [轻收腰线](../config/beauty/08_waist.json) | waist_width −4 | 肩髋轴约 61% 处，检查腰带、手和衣纹 |
| [收窄上臂](../config/beauty/09_upper_arms.json) | upper_arm_width −3 | 左右肩肘间的上臂，检查交叠区域 |

## Agent 调用

在 cv-retouch 目录执行，替换实际照片编号、工程和端口。服务处于运行状态时，无需打开浏览器。

```powershell
$python = "local/env/.venv/Scripts/python.exe"
$photo = @("--project", "default", "--port", "8765", "--id", "<24位照片编号>")
$view = & $python src/scripts/local_agent.py color open @photo | ConvertFrom-Json
& $python src/scripts/agent_notebook.py @photo --revision $view.revision --plan config/beauty/05_neck_length.json
```

将需要一起生效的参数放进一个 beauty 步骤，程序合成位移后只采样一次。例如同时微调下颌并缩小双眼。

```json
{
  "pipeline": "portrait/1",
  "scope": {"whole": true},
  "protect": ["background", "accessories", "clothes"],
  "steps": [
    {"op": "beauty", "adjust": {"jaw_width": -2, "eye_size": -3}}
  ]
}
```

- 运行 agent_notebook.py --describe 可查 beauty.adjust 的范围。0 表示不调整。已有[精修流程](portrait-pipeline-m30.md)可继续叠加分频、修补和调色。多次几何步骤仍沿用原片点位，建议把相邻几何调整合并。
- 脸部使用已冻结的 68 点，身形使用现有 GPU 姿态模型，颈部需要两者。颈长以肩线法向上的下巴到肩线距离为基准。肩、肘、髋点置信度不足或画面裁切会使相关模板停止。涉及实时姿态估计时不复用历史变形结果。
- 适合单人、正面或轻微侧身照片。遮挡、交叉手臂、硬质道具和宽松服饰都可能影响判断。可在 protect 追加保存的选区编号保护手指或饰件。位置缺失时使用已保存选区配合原有 liquify 工具手动指定点位。
- 上面 9 个模板保持透明通道原样，背景和保护区固定，轮廓边缘会衰减，身形变化主要体现在内部线条和衣纹。需要移动透明 PNG 外缘或保存全尺寸成片时，请看 [M3.2 透明轮廓与导出](beauty-contour-m32.md)。

## 验证

在独立临时工程，用 DSC_2709.png 逐个运行 9 份模板的变形格。每份都产生了像素变化，保护区、选区外及 Alpha 改动均为 0。单张实拍测试用于确认流程和边界，不能代替不同姿态、衣饰和遮挡下的人工审阅。[几何回归测试](../tests/test_beauty_warp.py)另行检查方向、眼心、肩颈锚点、透明度和缺失关键点。
