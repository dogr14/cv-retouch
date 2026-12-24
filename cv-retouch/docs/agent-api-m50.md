# M5.0 设计与实现｜让 Agent 独立完成一次可复核的精修

[M5.3](agent-jaw-m53.md) 增加下颌曲线自动试调、固定位置测量、候选对比和撤销。可通过 `agent_jaw.py --optimize` 或工作台使用，继续只生成预览。

[M5.2](agent-jaw-m52.md) 已接入工作台的五点下颌曲线、保存的灰度笔触与 Agent 双向交接。可重放局部预览，尚不提交液化层。

[M5.1](agent-jaw-m51.md) 增加可选的局部重分割、原尺寸细线保护与离线明暗交界测量。保持预览模式。

[M5.0d](agent-jaw-m50d.md) 已实现单侧下颌只读实验，支持保存的手绘选区辅助，尚未开放成片提交。

[M5.0b 客户端](agent-masks-m50b.md) 已接入保存的局部选区和保护层、显式冻结、双候选预览与重放。[M5.0c](agent-commit-m50c.md) 支持将一档曝光候选提交为图层。下文 M5.0a 的限制仅适用于纯函数。

## M5.0a 当前可用入口

在 cv-retouch 下执行以下只读命令查看操作描述。

```powershell
.\local\env\.venv\Scripts\python.exe src/scripts/agent_api.py --describe
```

[agent_api.py](../src/scripts/agent_api.py) 的 propose_masks(desk, photo, revision) 在工作台进程中调用，函数自行获取 desk.lock，调用方不要重复持锁。默认调用现有自动分区。返回四张未保存的 1024 × 1024 权重图。可选 assist={"face_skin": selection_id} 用已保存选区限制皮肤范围，assist={"hair": selection_id} 给头发增加保护，眼唇保护同理。显式 replace 可替换单个分区，适合自动定位失败后的人工修正。同一分区不能同时指定两种方式。来源标记 automatic、assisted、manual 只描述本次调用。

compile_skin_exposure(base_id, masks, exposure) 接收已解析的四个引用，每个包含 base_id、selection 和 source。它只编译计划，引用归属仍由工作台加载时核验。临时权重图不能直接作为引用。冻结、自动绑定和执行闭环留到 M5.0b。当前没有更换模型或验证真人分割精度。[测试](../tests/test_agent_api.py) 使用临时工作区及合成输入。

后续将纯自动与人工辅助分组报告。默认先自动定位，允许用户主动圈定目标、增加保护或修正局部，自动失败不得强制用户接管。以下为原设计目标。

依据[英文任务书](../prompts/agent_api_m50.md)。本文只做设计。下文的 Python 调用、返回值、编号和测量值均为示意，未在照片上运行。M5.0 的首个交付目标是让 Agent 在不打开浏览器的情况下，比较两版局部提亮，解释选择并复现结果。自动瘦脸单独验收。

## 1. 从现有的一次提亮请求开始

以 [M3.0 示例](../config/agent_portrait_m30.json) 的局部步骤为入口，将参数换成整数 exposure。以下是源码追踪。

|阶段|现有路径与状态|
|---|---|
|发现和提交|[agent_notebook.py](../src/scripts/agent_notebook.py) 的 main 用 --describe 输出 portrait_pipeline.describe()。--plan 读取 JSON，带照片 ID、revision 和工作区提交到 /api/runs。|
|绑定和排队|[review_web.py](../src/scripts/review_web.py) 把 submit 交给 [Timeline.submit](../src/scripts/agent_timeline.py)。prepare 调用 nb.dispatch，按 flow.current(revision) 读取底图，绑定 project、id、recipe、revision、runtime。工作本和状态进入 SQLite runs，待运行项进入内存队列。|
|执行|后台线程逐格调用 dispatch。compile_cell 解析受限输入，[portrait_pipeline.run](../src/scripts/portrait_pipeline.py) 校验计划，创建或恢复 Session。advance 检查 layer_stamp 与步骤前缀。region 将局部权重与顶层范围取交集。|
|像素|local 步骤经 [local_grade.validate](../src/scripts/local_grade.py) 检查。exposure 为 −50 到 50 的整数，代码中的亮度倍率为 2 ** (exposure / 220)，不能把它当 EV 传入。|
|审阅与重放|Timeline 保存运行证据和可复用的原尺寸检查点。[documents.js](../src/web/review/documents.js) 的 runPath、openRun 读取历史。下载已有结果与重算是两种操作。重算需要兼容的绑定和输入，动态选区应先冻结。|

**已实现**　[局部层](layers-m22.md)、[指标与裁片](agent-perception-m27.md)、[工作本](agent-notebook-m28.md)、[队列](agent-timeline-m29.md)、[人像计划](portrait-pipeline-m30.md)、[缓存](cache-lifecycle-m41.md)和[单图迁移](photo-package-m42.md)可复用。感知模块能否直接读取任意候选的原尺寸像素尚待验证。

**实验中**　[下颌连续曲线](jaw-curve-m36.md)、[遮挡判断](jaw-shadow-m37.md)和[连续位移](jaw-coverage-m38.md)依赖局部证据。通用多脸稳定跟踪、可靠的发丝分层及遮挡后背景恢复均未证实。

**重复与缺口**　参数说明、计划校验和算子值域分布在 describe、validate 与 local_grade.RANGES。CLI 和网页也分别拼装运行路径。现有运行记录没有给 Agent 一个统一的候选对象。尤其不能把 Notebook 预览成功直接解释为可撤销的工作台提交。

## 2. 决策与边界

选择在现有工作台服务上增加本地 Python 客户端。首版需运行本地服务，无需图形界面。完全离线执行留待依赖清点后决定。另一方案是持久化完整对象图，优点是可表达分支、共享节点与复杂依赖，代价是重做历史迁移、撤销、垃圾回收和打包。当前线性步骤与两个候选足以验证需求。只有实测前缀缓存无法满足多分支编辑时再评估对象图。

```text
Agent → Python 客户端 / CLI ─┐
工作台 Web ──────────────────┼→ 本地服务 → 版本绑定、操作注册表
将来的 MCP 工具 ─────────────┘                ↓
                                   草稿编译 → portrait/1
                                              ↓
                         工作台历史 ← 提交   Timeline → Session
                                         ↑       ↓
                                        审阅 ← 图像、蒙版、指标
```

|借鉴的设计|保留的实现|新增契约|
|---|---|---|
|对象读取|flow.view、已有选区和照片目录|不可变快照和显式引用，无全局活动照片|
|属性发现|describe、validate、RANGES|版本化操作描述和当前照片可用性|
|修改器|portrait/1 的有序 steps|稳定步骤 ID、启停、排序和分支|
|依赖计算|Session.advance、Timeline.native|按绑定和前缀解释命中与失效|
|视口反馈|[portrait_perception.analyze、crops](../src/scripts/portrait_perception.py)、运行预览|同一候选的原尺寸裁片、叠图和指标|

## 3. 拟议接口

### 对象身份和坐标

客户端显式选择 project、photo、variant、revision。服务端把 variant 解析为现有 recipe，核对 runtime、原片摘要、layer_stamp 和依赖快照。返回不可变 base_id。示例中的 B7 等是短别名，不能替代现有照片或选区 ID。

- face_ref 绑定 base_id、检测器版本和本次检测实例。关键点、轮廓和蒙版再带类型、内容摘要、坐标空间和变换版本。冻结结果只读。跨照片、跨版本或重新推理后禁止按数组下标复用。
- 多脸时按已指定的目标引用选择。没有唯一目标就返回 ambiguous_target 和带编号的预览，保持原图。不得默认修改最大脸或全部人脸。
- 原片以方向校正后的左上像素中心为 (0,0)，x 向右、y 向下。裁片用半开区间，记录原尺寸和裁片到原图的映射。算法网格记录分辨率、缩放、填充与插值。显示预览不作为计算坐标。
- 变形保存输出到输入的反向采样场。跟随皮肤的蒙版按同场重采样，固定保护区留在画布坐标。点和曲线需可靠正向映射或重新定位，否则返回 stale_geometry。现有原片坐标计划先将几何操作放最后，拒绝依赖未更新几何的后续步骤。

### 机器可读的能力发现

示例为只暴露 exposure 的受限操作。全局目录描述支持范围，绑定照片后的查询再计算 available 和原因。范围从现有实现读取，跨字段判断仍交给核心校验器。客户端可预检，服务端必须复核。

```json
{
  "schema": "operation/1",
  "id": "skin.exposure",
  "version": 1,
  "target": "portrait/1.local",
  "parameters": {
    "exposure": {"type":"integer","unit":"local_grade_step","min":-50,"max":50,"default":0},
    "scope": {"type":"frozen_mask_ref","required":true,"space":"base"},
    "protect": {"type":"frozen_mask_ref[]","required":true,"minItems":3}
  },
  "requires": ["face_skin","eyes","lips","hair","current_base"],
  "availability": {"base_id":"B7","available":true,"reasons":[]},
  "effects": ["enqueue_run","write_run_evidence","populate_preview_cache"],
  "writes_revision": false,
  "outputs": ["preview","mask_overlay","native_crop","metrics"],
  "error_example": {"code":"missing_mask","field":"protect","missing":["hair"],"retryable":false,"base_id":"B7","draft_id":"D1","generation":1}
}
```

要求三个不同语义的保护引用，不能用三份相同蒙版充数。缺失、空目标或越界均停止。注册表生成 CLI 描述、Python 参数提示、Web 表单和将来的 MCP 输入定义。未知主版本拒绝执行。旧 --describe 保持原形，新目录显式请求 operation/1。外部只接收声明式计划，不提供任意 Python 执行端点。

### 草稿、证据和提交

1. open 读取快照。draft 从快照新建，fork 共享只读输入。每次参数修改、移动、禁用或删除递增 generation，禁用项保留参数但不编译。撤销草稿编辑生成新代次。没有启用步骤时直接返回底图。
2. preview 固定本代计划并提交一次。重复请求使用请求 ID 去重。状态为 queued、running、ready、failed、cancelled 或 stale。历史结果可查看，迟到的旧结果不能覆盖新一代。
3. 每个图像、叠图、指标和错误继承同一信封。至少包含 base_id、draft_id、generation、run_id、plan_hash、空间、类别和内容摘要。运行前错误的 run_id 可空。compare 要求同底图、同裁片和同参考，输出同时引用两份信封。不同输入不能混计。
4. discard 释放草稿和临时引用，保留已记录证据。保存候选仅记录可重放计划与运行引用。首版不写正式版本。不要用已有调色 apply 路径猜测性提交人像步骤。
5. 后续 commit 只接受已审阅的代次和预期底图。在工作台写锁内复核 revision、layer_stamp、证据和计划摘要，采用现有历史事务追加新状态。并发编辑返回 stale_base，不自动套到新底图。若现有状态无法无损表达该步骤，返回 unsupported_commit。事务失败保持原状态，重复提交返回同一结果。撤销和重做走已有历史机制。

### 失效与迁移

示例为冻结选区 → 降噪 → 提亮 → 锐化。把提亮从 6 改为 12 时，复用相同输入的降噪检查点，重算提亮、锐化及其指标。键包含底图、引擎版本、冻结资产摘要、规范化有效前缀及限制。移动步骤从第一个不同前缀起失效。底图或保护层变化则重新绑定。任何检查点缺失或校验失败均从最近可信前缀重建，不能用缩略图替代。

遵循 M4.1 的预算与归属。原片、冻结蒙版、计划、模型版本、历史输出及验证摘要属于复现证据。原尺寸内存检查点与可再生预览可回收。旧配方保持原解释器和默认值。首版沿用 [photo_package.py](../src/scripts/photo_package.py) 支持的工作本和冻结资产，未保存草稿不承诺迁移。新增持久状态前先升级包格式和读写测试，不能无损导出时明确拒绝。导入后重新解析本地 ID 并核对内容，禁止执行包内代码。环境不匹配时允许查看证据，标明无法严格重放。

## 4. 场景 A｜用户只说“脸提亮一点，别动眼睛、嘴唇和头发”

以下调用均为拟议客户端伪代码。示例假定本次检测只有一张脸，能冻结四张有效蒙版。Agent 先看全图、带编号的目标和保护叠图，检查发际线、睫毛及唇缘，不能只检查模型是否返回文件。

```python
base = client.open(project=project_id, photo=photo_id, variant=recipe, revision=7)
face = base.detect().unique_face()
m = face.freeze(["face_skin", "eyes", "lips", "hair"])
review(base.overlay(m))
a = base.draft()
step = a.add("skin.exposure", exposure=6, scope=m.face_skin,
             protect=[m.eyes, m.lips, m.hair])
b = a.fork()
b.update(step, exposure=12)
pa, pb = a.preview().wait(), b.preview().wait()
review(base.compare(pa, pb, crops=["cheek", "lip_edge", "hairline"]))
# 仅在以下示例判断成立时执行
b.discard()
saved = a.save_candidate()
check = saved.replay(frozen=True)
```

编译器把四个引用解析为当前底图的真实选区 ID。通过现有选区校验后，生成下面的 portrait/1 计划。尖括号是占位符。若现有服务无法无损冻结或解析某个蒙版，先返回 missing_mask，绝不扩大至全图。

```json
{
  "pipeline":"portrait/1",
  "scope":{"selection":"<skin_id>"},
  "protect":["<eyes_id>","<lips_id>","<hair_id>"],
  "limits":{"max_new_clipped":0},
  "steps":[{"op":"local","exposure":6,"prevent_clipping":true}]
}
```

下面是压缩展示的示例响应。每条记录的公共字段按第 3 节补全。protected_changed 是新增的原尺寸逐像素比较，不能用缩略图估算。

```json
{
  "base_id":"B7",
  "candidates":[
    {"draft_id":"D1","generation":1,"run_id":"R1","new_clipped":0,"protected_changed":0,"texture_ratio":0.99,"prevented_clipped_channels":0},
    {"draft_id":"D2","generation":2,"run_id":"R2","new_clipped":0,"protected_changed":0,"texture_ratio":0.98,"prevented_clipped_channels":47}
  ],
  "decision":"keep_D1",
  "replay":{"run_id":"R3","matches_pixels_of":"R1","equal":true}
}
```

假设两版都达到轻微提亮目标，第二版额头高光出现大片平坦区域。选第一版，并保留对照理由。防截断干预次数仅提示检查高光。纹理参考太弱时返回 null，不能填成通过。保护区像素变化、局部光晕或两版都不合适则返回 unchanged。最多两次候选渲染，复现检查单独计数。复现比较相同环境、色彩空间和尺寸的解码像素摘要，不能仅比较文件名。

## 5. 场景 B｜用户只说“下颌稍微收一点，还是要像我”

**当前限制**　M3.6 的 9 段手工选区只有 1 段通过，M3.7 增至 2 段。M3.8 的 DSC_2692 原片连续位移改善，但精修底图 v4 与 v5 输出相同。样本单位是选区，这些数字不能推算全自动成功率。现有 [face_slim.py](../src/scripts/face_slim.py) 会检查反向采样、压缩和剪切，无法据此确认移到的就是真实下颌。首版应报告自动定位不可用，保留原有实验入口。

**拟议研究路径**　用网格给出解剖位置，在当前底图的原尺寸局部沿法线搜索可见的面颈交界。分别标记遮挡、阴影、缺失和可信区间。发丝、手指、衣领与背景直线形成固定保护区。平滑权重只决定可信范围内的移动幅度。若收缩会露出原本不可见的背景，且无可信像素来源，停止。不得要求用户画选区或预录动作。

```python
jaw = base.inspect_boundary(face, part="jaw", automatic=True)
review(jaw.overlay(["anatomy", "visible", "occluded", "protected"]))
if jaw.eligible:
    d = base.draft()
    d.add("jaw.inset", boundary=jaw.freeze(), inward_px=3)
    p = d.preview().wait()
    review(p.compare_boundary(jaw, include=["profiles", "flow", "difference"]))
else:
    return_unchanged(jaw.reason)
```

示意输出，数值不代表现有性能或通用阈值。

```json
[
  {"base_id":"B7","draft_id":"D3","generation":1,"run_id":"R4","status":"review","requested_px":3,"median_inward_px":2.7,"tracked":29,"samples":33,"protected_changed":0,"unobserved_fill_px":0},
  {"base_id":"B8","draft_id":null,"generation":0,"run_id":null,"status":"unchanged","reason":"occluded_by_hand","rendered":false}
]
```

- 清晰轮廓时，先固定采样位置和法线，再独立测量输出图像中边界位置与局部纹理对应关系。报告中位数、方向错误、连续覆盖、未测点和最大偏差。不能用生成位移场本身当作验证。若只有纹理变化、轮廓不动，记为未达到目标。
- 同时查看全图、两侧对照、下巴过渡、发丝及手指原尺寸裁片、差分图、背景直线和五官相对位置。检查保护区逐像素一致和邻近区拉伸。只有证据充分且位移偏大时允许减半重试一次。遮挡、无法匹配、目标不明或新露背景无来源时直接保留原图。
- 研发验收由评审者盲看身份、自然度和边缘瑕疵。测试按人物隔离，分层覆盖正侧脸、暗部、不同肤色、遮挡、原片与已修底图。同一人的版本放同一组。先在开发集冻结容差和评审规则，再看留出集。记录总数 N、实际输出 E、独立验收通过 P、主动放弃 A、运行错误 F，核对 N=E+A+F。分别报告覆盖 E/N、端到端通过 P/N、输出通过 P/E、放弃 A/N 和错误 F/N。分母为零标为无数据。验收阈值待标注校准，之前保持实验状态。

## 6. 实施顺序与退出条件

以下路径相对 cv-retouch。新增文件名是建议。所有写入测试使用一次性工作区与合成输入，旧测试先记录基线。

|阶段|模块及验证|通过条件与回退|
|---|---|---|
|M5.0a 发现与编译|新增 src/scripts/agent_api.py 与 tests/test_agent_api.py，调用 portrait_pipeline、local_grade。测试整数上下界、布尔值、未知版本、空保护、跨底图引用和旧计划。|合法计划通过现有 validate，错误在排队前返回，旧 --describe 输出不变。移除新增入口即可回退。|
|M5.0b 提亮闭环|agent_notebook、agent_timeline、portrait_perception、review_web。使用合成色块和固定蒙版，覆盖两档候选、检测失败、保护像素、迟到结果、取消、缓存驱逐和冻结重放。|同底图同输入重算像素一致，失败无正式写入，CLI 可独立完成 A 的固定蒙版部分。自动蒙版另测。关闭客户端入口，历史仍可读。|
|M5.0c 草稿与迁移|工作台历史适配器、documents.js、photo_package、tests/test_photo_package.py。测并发写入、撤销重做、旧包读取、新包往返和导入后重放。|同一底图竞争提交仅一方成功，失败无半成品。重启后证据可读。未通过则禁用提交及新包写入，保留兼容读取。|
|M5.0d 自动轮廓实验|jaw_mesh、jaw_shadow、face_slim、tests/test_jaw_mesh.py、tests/test_jaw_shadow.py。先验证合成位移和遮挡，再执行独立留出集评估。|发布分层指标及失败样本分析，通过预设视觉门槛后才开放自动模式。失败时关闭新操作，保留旧版本重放。|

确认 A 可用后再增加只转发注册操作的 MCP 适配器。暂缓独立文件格式、完整节点编辑器、通用脚本服务器、跨照片身份追踪及自动补画背景。

**第一项可独立实施的任务**　只实现 describe_operation 和 compile_skin_exposure 两个纯函数。输入为模拟绑定、已解析的四个冻结引用及一个整数，输出操作描述或现有计划。测试 −51、−50、0、50、51、true、重复保护、缺失头发和过期底图。与现有校验器交叉检查，无需启动服务或加载人像模型。
