# M5.0b｜让 Agent 使用手改蒙版

## 在工作台交接

1. 打开要处理的照片及对应版本。进入「蒙版 → 局部选区」，可以先生成智能选区，再用画笔修边。给选区命名并保存。若改的是保护层，请保存到当前处理版本。浏览器里尚未保存的笔触不会传给这个客户端。
2. 告诉 Agent 照片和选区名称，以及要限制的范围。比如「用我刚保存的左脸选区限制提亮，发丝保护用我画的那版」。同名选区按完整编号区分，工作台「查看选区编号」可以核对。不要推测最后一次保存的选区就是目标。
3. 若希望精确保留手画的范围，使用 replace。只想在手圈范围内自动找皮肤时用 assist。保护层独立生效。当前版本与选区保存时的保护层不同时，应先看叠图。

## Agent 命令

在 cv-retouch 下执行。使用带新接口的本地工作台服务。旧进程需要在保存工作后重新启动。端口和工程取实际工作台值，示例中的编号为占位符。

```powershell
$py = ".\local\env\.venv\Scripts\python.exe"
$client = "src/scripts/agent_skin.py"
$photo = @("--port","8765","--project","default","--id","<24位照片编号>")
& $py $client @photo --list
$rev = 7  # 以列表中的 revision 为准
$cheek = "<64位局部选区编号>"
& $py $client @photo --selection $cheek --revision $rev
& $py $client @photo --protection --revision $rev
```

列表提供当前版本、保护层编号、图层和当前照片及配方下的已保存选区。单独读取不运行分割模型。mask.png 是 1024 × 1024 单通道无损图，局部选区保留 0–255 权重，保护层为 0 或 255。没有保护层时返回全黑图和空编号。result.json 包含绑定和统计。原始选区不会扣除当前保护层，便于核对画笔原貌。

以下三种候选调用任选一种。第一种完全自动，第二种限制目标并扩展保护，第三种直接使用手改皮肤蒙版。

```powershell
& $py $client @photo --revision $rev --compare 6 12
& $py $client @photo --revision $rev --compare 6 12 --assist face_skin $cheek --assist hair "<发丝选区编号>"
& $py $client @photo --revision $rev --compare 6 12 --replace face_skin $cheek
```

- face_skin 辅助取最小权重。eyes、lips、hair 辅助取最大权重，任何正权重均触发保护。同一部位只能指定一种方式。replace 只跳过该部位的推理。手改范围由操作者指定，可能包含非皮肤区域，需核对叠图。
- 对比使用两个不同的 −50 到 50 整数，单位为 local_grade 的 exposure 刻度。显式对比会保存四张冻结选区及 Notebook 运行证据，不会应用到正式版本。推理失败时可针对缺失部位提供替代选区，不能自动放宽保护。
- 客户端默认在 local/processed/agent-skin 下新建独立目录。frozen.json 记录来源、手动编号及快照。overlay.png 以绿色显示可编辑权重，红色显示合并保护。effective.png 是保护后的目标网格，最终像素还受透明度等约束。A、B 分别保存前后预览、原尺寸裁片、指标和计划。裁片可能中心不同，对照前核对 box。
- 先核对叠图，再比较两版的 protected_changed、outside_changed、new_clipped 和真实细节。通过数值检查仍需视觉审片。若两版都不合适，保留底图。当前不会自主选择或提交成片。失败时已完成的冻结记录和候选可能保留。

选定后指定 A 或 B 目录重算，父目录必须保留 frozen.json。

```powershell
& $py $client @photo --replay "<本次对比目录>\A"
```

重放从首个处理步骤强制重算，比较像素摘要。输入变化时停止，不能把旧候选套到新底图。verified 表示像素相同，不代表审美通过。

## 实现和验证

[服务端](../src/scripts/agent_api.py) 通过本地 /api/agent-masks 提供 inspect 与 freeze，后者在同一数据库事务中保存四个选区。[客户端](../src/scripts/agent_skin.py) 复用现有队列。[测试](../tests/test_agent_api.py) 使用合成输入和临时工作区，覆盖同名选区、软边、保护、过期版本、失败冻结和清缓存重放。没有在私人照片上测量语义分割精度。
