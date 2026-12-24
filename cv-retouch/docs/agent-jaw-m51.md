# M5.1｜下颌局部分割与边缘验证

要在手绘选区内试一段下颌，优先用 **zoom6**。它用本机已有六类模型重新分析对齐后的头部，不需要另装模型。未指定参数的旧命令继续使用 [M5.0d](agent-jaw-m50d.md) 的 frozen 模式。所有模式只生成局部预览，不提交图层。

## 使用

在 cv-retouch 下运行更新后的工作台。如果工作台仍是旧进程，先保存修改再重启。选择有可靠正面定位的精细版。从 [Agent 蒙版列表](agent-masks-m50b.md) 核对工作区、照片 ID、版本和选区编号。下面以版本 7 和人物自身右侧为例。

```powershell
$py = ".\local\env\.venv\Scripts\python.exe"
$photo = @("--project","default","--port","8765","--id","<24位照片编号>","--revision","7")
& $py src/scripts/agent_jaw.py @photo --side right --width -2 --parser zoom6
& $py src/scripts/agent_jaw.py @photo --side right --width -2 --parser zoom6 --selection "<已保存的64位选区编号>"
```

第一条命令自动选区。第二条把自动范围限制在手绘权重内，适合圈出一段可见的脸颈交界。要让某一片像素保持不变，请在工作台保护层中标出并保存。选区需保留交界两边的皮肤。过窄、保护过多或轮廓证据不足时返回 unchanged。不要强行扩大到整张脸。

客户端输出到 local/processed/agent-jaw 下的新目录。review 时查看 before.png、after.png 和 selection.png。局部分割模式另有 guard.png，白色表示原尺寸细线和高光额外锁定的网格，不包括全部保护。report.json 记录输入版本、选区、模型摘要、推理设备和位移。GPU、模型或输入校验失败时停止，不自动切换模型。当前实测设备为 RTX 2060，使用 DirectML。

## 两种独立测量

旧实验中的 7 张原片有 1 张侧脸提前退出。其余 6 张分别尝试左右两侧，另在 3 张有标注的照片上试已保存的右侧手绘选区。宽度均为 −2。下表中的点数来自每段人工参考线的 33 点，参考线没有用于生成选区。

|模式|自动待审|辅助待审|DSC_2692 右侧纹理内移|DSC_2721 右侧纹理内移|
|---|---:|---:|---:|---:|
|[frozen](../local/checks/m51-frozen-02/summary.json)|1/12|1/3|未输出|10/33|
|[zoom6](../local/checks/m51-zoom6-02/summary.json)|2/12|2/3|17/33|25/33|
|[face19](../local/checks/m51-face19-02/summary.json)|2/12|2/3|17/33|21/33|

[纹理测量](../src/scripts/benchmark_shadow.py) 沿固定法线比较 RGB 小块。内移至少 0.25 像素计入。zoom6 两段最长连续内移分别是 17 和 21 点，中位数分别为 0.25 和 1.75 像素。25 个移动点并非全部连续。

[明暗交界测量](../src/scripts/audit_jaw_edges.py) 在相同参考线上用原图两端亮度的中点作为固定阈值，比较处理前后的唯一上升交点。剔除低对比度、多解、靠边、过大和不稳定的读数。下表列出[复核结果](../local/checks/m51-edges-01.json)，分子是内移至少 0.5 像素的点数，分母是实际可测点数。缺失点不当作成功。结果是亮度边界的代理指标，不能证明解剖位置或审美质量。

|输入|frozen|zoom6|face19|
|---|---:|---:|---:|
|DSC_2692 原片|未输出|13/29|16/32|
|DSC_2721 原片|10/33|22/33|20/33|
|DSC_2692 工作台底图|未输出|10/33|10/33|

工作台测试使用临时工作区，在既有精细版配置下重新合成底图，经本地接口分别读取自动与手绘选区。[zoom6](../local/checks/m51-live-zoom6-01/result.json) 与 [face19](../local/checks/m51-live-face19-01/result.json) 的两种选区均只有 11/33 个纹理点内移，[旧模式](../local/checks/m51-live-frozen-01/result.json) 拒绝处理。原片与工作台底图的效果仍有差异。

两张照片的手标保护区均为零变化。DSC_2692 检查发丝、手指和绳带，DSC_2721 检查耳环、项链和嘴唇。其他位置未做逐像素人工标注。所有样本都参与了开发，不能外推到新照片。此次未验证侧脸、多人、复杂散发和大幅液化的可靠性。下列对比依次为原图、预览和放大 5 倍的差分。

- [DSC_2692 自动](../local/checks/m51-zoom6-02/DSC_2692-automatic/comparison.png) · [手绘辅助](../local/checks/m51-zoom6-02/DSC_2692-assisted/comparison.png) · [精修底图](../local/checks/m51-live-zoom6-01/automatic/comparison.png)
- [DSC_2721 旧模式](../local/checks/m51-frozen-02/DSC_2721-automatic/comparison.png) · [zoom6](../local/checks/m51-zoom6-02/DSC_2721-automatic/comparison.png) · [face19](../local/checks/m51-face19-02/DSC_2721-automatic/comparison.png)

## 实现与模型边界

1. [局部解析](../src/scripts/jaw_detail.py) 用 68 点估算头部方向，按原图像素裁取 2.1 倍脸宽的正方形并对齐到 512 网格。zoom6 复用 256 输入的 selfie.onnx。face19 提取 19 类模型的脸、颈和发丝分数。再按像素中心映射回 1024 编辑网格。候选始终限制在原有面部或身体皮肤之内，低置信度区域不参与。临时类别图只服务于本次下颌定位，不写回原分割。
2. 原尺寸下用形态学顶帽、黑帽和低色度高光检测细线，保留连通长度足够的区域再投到网格，扩大约脸宽 1.6%。局部模式另保留 1.2% 的头发外扩缓冲。旧模式维持 14%。更小的缓冲可能漏掉低对比度发丝，不能把测试中的零变化当成全面保证。
3. [阴影判断](../src/scripts/jaw_shadow.py) 使用脸宽 2.9% 和 2.3% 的两种法线半径，各自检查语义、可见性和连续性。短半径不启用阴影延伸。旧版冻结上下文不含额外采样数据，沿用原计算。模型、保护与轮廓检查共同改变了结果，不能把差异单独归因于模型。

**face19 仅供本地非商业研究**。使用 [yakhyo/face-parsing](https://github.com/yakhyo/face-parsing#license) 的 BiSeNet ResNet18 v2。上游说明训练数据限非商业研究。权重按[配置](../config/face_parse_19.json)核对 SHA-256，放在本机 local/models，不随项目分发，不在运行时下载。没有此文件时仍可使用 frozen 和 zoom6。

## 复现

需保留 M3.6 只读输入，工作台复测还需 DSC_2692 的精细版目录。下面用随机新目录保留所有历史实验。若已具备研究模型且符合使用范围，可在循环列表中加入 face19。

```powershell
$dir = "local/checks/m51-" + [guid]::NewGuid().ToString("N")
$folders = @()
foreach ($model in "frozen","zoom6") {
    & $py -B -X utf8 src/scripts/benchmark_auto_jaw.py --parser $model --out "$dir/$model"
    & $py -B -X utf8 tests/check_jaw_detail_live.py --parser $model --out "$dir/live-$model"
    $folders += @("$dir/$model","$dir/live-$model")
}
& $py -B -X utf8 src/scripts/audit_jaw_edges.py @folders --out "$dir/edges.json"
& $py -B -X utf8 -m unittest discover -s tests -p "test_*.py"
```
