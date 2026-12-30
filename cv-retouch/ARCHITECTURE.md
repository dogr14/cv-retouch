# 镜序的模块边界

[使用入口](README.md) · [开发约定](CONTRIBUTING.md) · [测试](TESTING.md)

## 一张照片的生命周期

1. [工作台前端](src/web/review/)通过回环 HTTP 访问 [Handler](src/scripts/review_http.py)。请求处理器负责路由、访问检查和响应，按请求从服务器获取工作区。[工作台服务](src/scripts/review_web.py)保留启动入口、服务器生命周期与每个工作区的 Desk，导入文件由 Desk.import_file 处理。项目路径由 [project_paths](src/scripts/project_paths.py) 统一定义。文件名只用于显示，操作以工作区、照片标识和版本为准。
2. [人像服务](src/scripts/portrait_desk.py)接收选人、试修和确认请求。人物不明确时等待选择。后台任务保留原片摘要与发起时的版本，过期响应不能覆盖切图后的状态。
3. [试修构建](src/changzhao/portrait/desk.py)调用[流水线](src/changzhao/portrait/pipeline.py)。固定配方来自 [M6.7 配置](config/portrait_m67_trial.json)，自适应路径由 [adaptive](src/changzhao/portrait/adaptive.py) 决策。模型推理使用 DirectML，像素运算由[受限进程](src/changzhao/_worker.py)执行。流水线还按文件读取 examples 和版本化内核，移动文件会影响重放。
4. [分步渲染](src/changzhao/portrait/desk_worker.py)按增量还原预览，保留保护区。控制端核对候选证据。跳过和沿用原片都不产生可确认的新候选。
5. 人像服务的 PortraitHistory 在工作区 reviews.sqlite 中按照片和基础配方读取 portrait_steps。恢复历史版本保留原记录。仅已确认版本进入批量导出，portrait_deliveries 关联 project_exports。逐张核对导出像素，跨图复用的配方不带局部点位。

## 修改边界

前端通过服务请求修改状态。服务负责版本、并发和文件登记，SDK 负责计算和验证。SDK 初始化仍为旧内核注册 src/scripts，新增调用先走 changzhao 公共接口。避免从算法模块反向导入 HTTP 服务。

Git 保存源码、配置和合成测试。local/projects 保存独立试修任务，local/processed 保存工作台数据，local/models 保存模型，local/checks 保存验收证据。仅在副本中演练恢复。

## 兼容性清单

JPEG 缩略图由 [review_preview](src/scripts/review_preview.py) 生成，原 review_web.proxy 入口保留。新代码用 [skin_chroma](src/changzhao/portrait/skin_chroma.py) 调用颜色计划和通道偏移。examples/batch_m665.py 通过旧模块文件读取源代码，pipeline.assemble 也按文件名拼接 chroma_m665、relief_m663、sculpt_m664 和 finish_m666。旧任务保存处理器摘要及配方版本。迁移其余三个内核前，先逐项核对独立示例、源码拼接与旧任务重放，避免改变摘要。

`review_web.Handler` 与 `review_http.Handler` 指向同一个类。修改请求行为时在 [HTTP 测试](tests/test_review_transport.py)中覆盖默认和指定工作区。处理器通过服务器实例取得 Desk，避免反向导入工作台。

眼下与法令纹减淡通过 [facial_relief](src/changzhao/portrait/facial_relief.py) 调用。保留 relief_m663.py 的文件名与内容，供历史批处理和受限工作进程拼接使用。
