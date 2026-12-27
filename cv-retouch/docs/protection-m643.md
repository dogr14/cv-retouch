# M6.4.3 人物选择与面部保护

[英文任务书](../prompts/protection_m643.md) · [单图试修](../examples/single_m643.py) · [批量复测](../examples/batch_m643.py) · [本机审片页](../local/projects/20261226-M643-protection-03/work/labels.html)

### 单图使用

在 cv-retouch 目录使用已安装本地 SDK 的 Windows 环境、RTX 2060 和现有模型。YuNet 安装见 [M6.4.2](stability-m642.md)，478 点权重信息见 [配置](../config/face_mesh_478.json)。使用原始输入或受限进程不可写的原片副本。启动器会拒绝对受限进程可写的输入。以下命令每次新建试修工程，使用 changzhao.run 执行并重放。实际输出目录见末行。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$src = 'local/projects/20261226-M64-stability/inputs/photo10.jpg'
& $py -I -B -X utf8 examples/single_m643.py $src
# 查看 subjects.png 后按原图方向编号，一次传一个编号。
& $py -I -B -X utf8 examples/single_m643.py $src --subject 2
```

自动选择不确定时保留编号图。编号是当前输入当前检测版本的框编号。跨图、重新裁切、模型升级后都需重新查看。若需沿用之前的编号和脚本，使用审片页中的指定试修命令。该命令核对脚本、输入与检测框，结果放在新工程，使用 [验收程序](../examples/audit_m643.py)汇总。不会写入 final 或偏好。

### 检查内容

- [YuNet](../examples/yunet_m643.py) 通过项目 DirectML 会话运行，整图与重叠分块均按四个方向检测，排除被分块边界截断的框。[主体选择](../examples/subjects_m643.py)合并重复框，在原始预览方向按横坐标编号。多框中仅有一个得分达到 0.80 时，要求它至少两次命中且得分达到 0.85 才自动选取。所有选中框最短边至少 32 预览像素。弱框仍参与其他人物保护，重叠误检可能挡住真实皮肤。
- [试修脚本](../examples/protection_m643.py)先检测、再在原尺寸裁片上做 RTMPose 和双尺度语义分割。[478 点模块](../examples/mesh_m643.py)复用 jaw_mesh.mesh，核对模型摘要、GPU、存在性、双眼、鼻尖、嘴部中心和下巴。对眉、眼、虹膜、鼻、唇和脸部轮廓建立独立禁改区。虹膜位置是估计值，无法据此判断美瞳品牌或遮挡后的真实结构。
- [细节保护](../examples/detail_m643.py)利用局部明暗、连通细线、色差和高光。它可能同时保护纹理、阴影及部分普通皮肤。颜色和形状相近的彩绘、发丝或饰品仍需人工辨别。非目标检测框向外扩 18%。最终处理区从基础皮肤中扣除所有保护区及孤立碎片，再羽化。权重大于 0.35 的面积不足眼距平方的 20% 时停止。
- subjects.png 为编号图。guards.npz 保存直立局部坐标下的 xy478、points68、weights 和逐类布尔保护层。report.json 中 roi_xyxy 是原图半开裁片坐标。用 np.rot90(crop, quarter_turn) 转为蒙版方向。allowed.png 为原始方向、原尺寸白色允许区。guards.png 中蓝色标注五官保护、橙色为细节保护、绿色为有非零权重的皮肤，其余像素也不会改动。inspection.png 为原像素裁片、保护预览、试修结果与 16 倍绝对差异。完整候选仍按原方向保存。
- 技术验收核对输入、任务摘要、解码后像素、透明度、截断、保护区、非目标框、原图坐标与重放。通道差上限 14。审片页允许按组筛选，标注可见度、遮挡、处理判断和审美。导出后可再导入，未导出的内容关闭页面即丢失。

### 复测记录

2026-12-26，自动组 44 张与 M6.4.2 的输入摘要一致。原留出组已经用于本次开发观察，不能再作为未见样本。开发中的试跑不计入下表。

| 组别 | 上版候选 | 本版候选 | 未检出 | 待选人 | 姿态 | 网格 | 可用面积 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 基准 32 张 | 18 | 14 | 2 | 7 | 3 | 2 | 4 |
| 原留出 12 张 | 5 | 6 | 0 | 3 | 1 | 0 | 2 |

16 张继续生成候选，4 张新增（2、27、31、82），7 张转为跳过。其中 14 和 78 号的线条受到保护后可用面积不足，20 号有重叠弱框，2710 和 2729 的剩余面积不足，2721 出现多个检测框，45 号姿态复核不通过。另有 17 张两版均跳过。

[对照程序](../examples/compare_m643.py)仅统计两版共有的 16 张候选，在新版直立裁片内对同一组眉、眼、虹膜、鼻、唇和细节保护层取并集。旧版 12 张在这些区域合计有 235445 个变动像素，新版为 0。该统计按像素累加，受大图影响，且使用本版生成的保护层，不能当作人工标注的误修率。

双人试修与自动统计分开。10 号选 2、30 号选 1 各有一张候选，另一编号都因姿态跳过。自动 44 轮、指定 4 轮及 5 次重放共 53 轮。原图方向、人脸编号和保护区域均核对，22 张候选最大通道差 9。全量 unittest 397 项通过，Edge 页面验证了 48 张审片卡、链接、筛选、导入导出和 390 像素宽度。单图命令另测 82 号并重放，与批处理像素摘要一致。

### 复现本次验收

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$base = 'local/projects/20261226-M642-multiscale'
$run = & $py -I -B -X utf8 examples/batch_m643.py $base
if ($LASTEXITCODE) { throw '自动试修失败' }
$job = $run[-1]
$extra = foreach ($round in '003-photo10','020-photo30') {
  foreach ($number in 1,2) {
    $choice = & $py -I -B -X utf8 examples/select_m643.py $job $round $number
    if ($LASTEXITCODE) { throw '指定试修失败' }
    $choice[-1]
  }
}
& $py -I -B -X utf8 examples/audit_m643.py $job $base @extra
if ($LASTEXITCODE) { throw '验收未通过' }
& $py -I -B -X utf8 examples/compare_m643.py $job $base
if ($LASTEXITCODE) { throw '跨版本检查失败' }
& $py -I -B -X utf8 examples/labels_m643.py $job
& $py -B -X utf8 -m unittest discover -s tests -v
$env:NODE_PATH = (Resolve-Path local/checks/m24-browser/node_modules).Path
node tests/check_m643.cjs "$job/work/labels.html"
```
