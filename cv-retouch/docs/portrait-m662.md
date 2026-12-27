# M6.6.2 局部祛瑕与肤色修复（试验）

[英文开发提示词](../prompts/portrait_m662.md) · [检测与修补](../examples/spots_m662.py) · [受限处理](../examples/worker_m662.py) · [运行入口](../examples/batch_m662.py) · [独立验收](../examples/audit_m662.py)

## 看图与选点

基准固定为 [M6.6.1](portrait-m661.md) 的均衡档。三档只改变当前疑点的修补强度。每张对照从左到右为 1 倍上下文、4 倍基准、4 倍轻柔、4 倍均衡、4 倍加强。青圈只用于第一格定位。

- [photo80 眼下暗点](../local/projects/20261227-M662-review-02/work/proofs/025-skin25-p1.png) 的变化很小，均衡档只改变 10 个像素。
- [DSC_2692 脸颊](../local/projects/20261227-M662-review-02/work/proofs/026-skin26-p1.png) 的候选与毛孔纹理接近，建议保留。
- [蓝发边缘](../local/projects/20261227-M662-review-02/work/proofs/037-skin37-p1.png) 的暗部可能来自发丝阴影，建议保留。
- [全部 12 处对照](../local/projects/20261227-M662-review-02/work/proofs/) · [逐点记录](../local/projects/20261227-M662-review-02/work/preview-audit.json)

文件名如 029-skin29-p2.png，前半段 029-skin29 对应轮次，p2 是该轮次的 2 号点。编号只用于生成它的审片工程。旧标注不适用于本版。

## 使用方法

在 cv-retouch 目录运行。第一条命令只生成新预览工程。输入为已通过像素验收和同档对照的 M6.6.1 工程。可先按上一版的 --input 命令处理新照片。末行给出新工程的 work/preview-audit.json，旁边的 proofs 文件夹存放对照图。

~~~powershell
$py = 'local/env/.venv/Scripts/python.exe'
& $py -I -B -X utf8 examples/batch_m662.py local/projects/20261227-M661-skin
~~~

只有明确指定审片工程、轮次、编号和强度才会尝试输出全尺寸 PNG。以下命令使用本机的**合成测试色块**，保留 2 号点。可选 light、balanced 或 strong。实际使用时替换工程和对应的编号。

~~~powershell
& $py -I -B -X utf8 examples/batch_m662.py local/projects/20261227-M662-review-03 --round 001-skin1 --ids 1 3 --level balanced
~~~

执行前复核原片、人物、允许区、基准图、预览坐标和像素。只合并已选变化，不反复磨皮。输出写在独立 M662-select 工程的 work/001-apply/result/portrait.png。该文件为试修候选，不写入 final 或偏好。原片与上游工程需保留在原位置。

## 算法与限制

- 复核未自动修补的旧疑点，跳过已处理位置。按眼距搜索多尺度局部偏红区域，排除支撑不足、过暗、过艳、强高光和延伸到周边的线状结构。旧疑点只有在通过颜色复核后才允许修色。
- 使用半径 1.42 至 2 倍的环带稳健拟合每通道光照平面。估算中心亮度及红、黄方向的色差，平滑修正量并向边缘衰减。中性疑点只提亮，彩色疑点允许减红或校正局部偏色。算法无法可靠区分妆点、痣和普通皮肤纹理。
- 轻柔、均衡、加强使用同一修补量的 42%、73%、100%。额外通道变化限制在 −4 至 +8 级，中性点只允许 0 至 +7 级。累积相对原片最多 14 级，不能新增截断或修改透明区。每处预览独立核对范围、强度顺序和源像素。

## 2026-12-27 验证

重新核验 22 组可处理的人像记录，另 26 组沿用上游跳过结果。5 组保留 12 个旧疑点。没有新增疑点，真实样本均走中性点提亮路径。未经人工选点，真实照片仅输出局部对照。上一版的全尺寸基准未改动。

| 局部强度 | 预览数 | 单处变化像素 | 相对均衡基准最多提亮 |
|---|---:|---:|---:|
| 轻柔 | 12 | 5–187 | 3 级 |
| 均衡 | 12 | 8–228 | 5 级 |
| 加强 | 12 | 9–253 | 6 级 |

36 份预览全部通过，累计相对原片最大变化 12 级。首次按完整 PNG 文件比对时，发现嵌入的 ICC 配置创建时间不同。重跑后逐项检查首组重放的解码像素、颜色模式、尺寸、JSON 和除创建时间外的 ICC 内容，均一致。

[合成测试](../tests/check_m662_fixture.py) 使用方向性照明下的偏红、偏褐与中性斑点，4 种旋转方向各 3 档，共生成 12 张全尺寸测试输出。每次只选偏红和偏褐点，未选中点、透明度和区域外像素保持不变。[专项测试](../tests/test_spots_m662.py) 还覆盖高光、深色标记、线条、强色妆点、毛孔模拟、摘要变更、冲突与非法编号。颜色修复目前只有受控样本证据，仍需带真实局部色差的照片复核。

[全量回归日志](../local/projects/20261227-M662-review-02/work/regression.log) 记录 474 项测试通过。[合成流程日志](../local/projects/20261227-M662-review-02/work/synthetic.log) · [合成对照](../local/projects/20261227-M662-review-03/work/proofs/)

~~~powershell
& $py -B -X utf8 -m unittest discover -s tests -v
& $py -I -B -X utf8 tests/check_m662_fixture.py
~~~
