# 用 Plus 和 DeepSeek 做精修，少占模型额度

[回到项目](../../README.md) · [M1 本地命令](../style-learning-v02/README.md)

**默认做法**　新风格只在定方向和最后审片时考虑用 Astra。套用已有预设、本地拟合、重复试参、导出和记录都可以零云端调用。先手工使用已有聊天账号。M1 没有自动调用任何云 API，也不要求购买新服务。

## 一张照片怎么分工

| 阶段 | 先在本机做 | 什么时候用模型 | 最少发送 |
|---|---|---|---|
| 01 brief | 给参考图编号，写喜欢与排除项 | 文字整理用 DeepSeek 或 GPT-6.2 Sol Instant。多个参考互相冲突时再用 GPT-6.3 Astra | 目标一句话，必要时一张已授权参考拼图 |
| 02 masks | M1 用 analyze --semantic 查区域计数，Studio 选区看 analysis.jpg | 自己先看，错选难定位时请可看图的 Astra 帮忙 | 一张问题区域叠图，勿传蒙版位图全集 |
| 03 tone | fit 自动计算整批参数，apply 渲染 | 要自定义候选时用 DeepSeek Flash 或 Sol Instant 出 JSON | 选中的轴、固定值、目标、最多两组候选 |
| 04 skin | M1 跳过。需磨皮时单独用 Studio 的 frequency | 看不准纹理损失时，留到第六步一起请 Astra 判断 | 同缩放的眼线和脸颊裁片 |
| 05 balance | M1 跳过。Studio 手部局部调整另走本图配方 | 让 DeepSeek 检查参数冲突，不让它猜看不到的肤色 | 只发授权部位与数值差异 |
| 06 review | 打开 compare.jpg，自己筛掉明显失败项 | 难选时 Astra 一次看原图、参考和入围版本。最终喜好由摄影师决定 | 一张拼图，必要时补一张 1:1 局部 |
| 07 finish | 本地重放，保存配方和 Notebook | 不用模型。换会话需要总结时用轻量模型 | 只发已选 ID、保留项、下一步 |

熟悉场景可完全手动。新风格建议一轮文字整理加一轮视觉审片，按组挑代表图。不要把每个拟合候选交给聊天模型。M1 的一次受控拟合评估了 184 组参数，全部由本机完成。

## 可复制的短提示词

**DeepSeek / Sol，生成显式候选**

> 目标是 ____。中心值 ____，本次允许的 axes 为 ____。只输出 {"candidates":[{...},{...}]}。每组一到两个绝对值，以 min 为起点对齐 step，禁止越界、重复、使用未列出的键或修改几何。只给 JSON，不要解释。证据不足返回 {"candidates":[]}。

把返回值另存为本地 JSON，传给 apply --trials。程序会校验。只复制参数，不粘贴包含路径或照片的完整会话。不要直接执行模型返回的脚本。

**Astra，最后审片**

> 图片依次为原片、参考、A、B。只比较 ____。指出过曝、偏色或纹理损失的位置。输出首选或保留原片、两条可见证据、下一轮最多一个调整方向。不能判断时说明缺的裁片。限 150 字。

**下次会话只传这一行**

> 风格 ____，当前图 ID ____，已选 ____，锁定 ____，问题 ____，下一步 ____。只处理这一步，先不要读取整本 Notebook。

## 开发时怎么分配

简单脚本说明、生成测试样例、错误信息归类给 DeepSeek Flash 或 Sol。复杂纯文字代码审查可以选 DeepSeek Pro。跨文件追踪、算法取舍、视觉回归定位留给 Astra。交接只附失败测试名、报错最后几行和相关函数，先在本机复现再提问。

## 额度与隐私

- Plus 和 OpenAI API 分开计费。看 ChatGPT 的设置 → 用量，以当前界面显示的可选模型、使用窗口和重置时间为准。不要把 Plus 额度直接换算为固定 token 数。
- DeepSeek 网页与 API 的入口分开。若日后自建服务，按官方文档配置单独的密钥和费用上限。查询时 API 的 deepseek-flash 支持视觉输入，deepseek-v4-pro 不支持视觉输入。聊天端以界面为准。
- 默认不上传人像。即使是缩略图或局部裁片也可能辨认出人物。未获上传许可时只发匿名指标，视觉复核在本机完成。不发送密钥、原图路径、EXIF 或带隐私信息的日志。

官方说明：[ChatGPT Plus](https://help.openai.com/en/articles/6950777-what-is-chatgpt-plus) · [模型选择](https://help.openai.com/en/articles/20001354-choosing-a-model-in-chatgpt) · [DeepSeek 模型与价格](https://api-docs.deepseek.com/quick_start/pricing/) · [API 入口](https://api-docs.deepseek.com/)。
