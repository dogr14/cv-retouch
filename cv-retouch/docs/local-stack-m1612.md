# M1.6.1.2 · 多蒙版合成与局部肤质

[英文开发提示词](../prompts/local_stack_m1612.md) · [创建选区](local-masks-m1611.md) · [Agent 客户端](../src/scripts/local_agent.py)

## 第一次合成

1. 运行 start-review.cmd，选好照片、当前参数和保护层。在「蒙版 → 局部选区」保存第一个选区，例如脸颊。将「皮肤磨皮」调至 30，点「加入图层」。
2. 从下拉框选「新建空白选区」，画出另一个选区，例如手臂，命名并保存。将「明暗塑形」调至 15，点「加入图层」。以上是试调值，需看图确认。
3. 列表从上到下执行。用 ↑、↓ 交换顺序，× 从合成中移除一层，已保存的选区仍在。点图层名称调出参数，修改后点「更新图层」。每个选区版本在界面中对应一行，最多 8 层。
4. 「局部预览」只看当前滑块对应的一个选区。「合成预览」按住按钮可查看调整前，默认使用已加入列表的参数，裁片包含所有选区。尚未点更新的滑块值不会进入合成。确认后点「合成导出」。顶部导出只处理常规修图。
5. 「下载图层参数 JSON」将顺序和各层参数交给 Agent。浏览器在同一端口按照片保存列表草稿。SQLite 保存选区版本。换机器或数据库后仅靠参数 JSON 无法取回选区，重放成片请保留整套导出目录。

所有选区必须属于同一张照片、同一冻结配方、同一组十项参数和同一保护层。若提示基准不同，请回到目标版本，依次重新保存选区再加入列表。选区切换不改变已保存基准。保护区和非完全不透明像素不接受局部修改。

## 调整逻辑

- smooth 范围 0–100。以原生分辨率亮度差进行边缘衰减，最终强度还受局部蒙版和皮肤权重约束。服装等零皮肤权重区域不会磨皮。
- sculpt 范围 −100 至 100。按两个尺度的局部亮度均值之差调节明暗对比，正值增强、负值柔化。作用于选区内所有允许修改的像素，适合对衣褶和饰品调节层次。需要整体提亮或压暗时请改曝光。
- 曝光、冷暖、饱和度沿用原规则。smooth 和 sculpt 可省略，默认零。重叠区以上一层结果作为输入，顺序影响最终像素。每层 changed 是该步的改动数，顶层 changed 是最终结果相对合成前的不同像素数。

## Agent 调用

在项目目录中使用界面下载的 JSON 数组。端口使用启动窗口 READY 的实际值。先预览，确认参数后再执行带 --export 的命令。

~~~powershell
Set-Location E:\changzhao\cv-retouch
$python = '.\local\env\.venv\Scripts\python.exe'
$port = 8765
& $python -B src/scripts/local_agent.py --port $port
$photo = Read-Host "照片 ID"
$file = Read-Host "下载的图层 JSON 完整路径"
$job = @('--port', $port, '--id', $photo, '--layers', $file)
& $python -B src/scripts/local_agent.py @job
~~~

导出命令为 `& $python -B src/scripts/local_agent.py @job --export`。单层仍可用 --selection 配合 --smooth、--sculpt、--exposure、--warmth、--saturation。--layers 读取数组，与单层选项分开使用。

HTTP POST /api/local/preview 和 /api/local/export 均支持以下请求体，携带 X-Desk 请求头，值为 1。旧单选区请求体仍有效。下例中的 ID 请替换为本机实际值。下载的 JSON 对应下方 layers 数组。

~~~json
{
  "id": "PHOTO_ID",
  "layers": [
    {"selection":"CHEEK_ID","adjust":{"exposure":0,"warmth":0,"saturation":0,"smooth":30}},
    {"selection":"ARM_ID","adjust":{"exposure":0,"warmth":0,"saturation":0,"sculpt":15}}
  ]
}
~~~

多层导出在新目录保存 local-01.png 等实际蒙版、含顺序和校验值的 recipe.json、报告、Notebook、事件记录和通过质量检查的 PNG。单选区旧配方仍使用 local.png。重放沿用 style_m14.py replay 命令。预览无投票副作用，导出仍需通过肤色和高光剪切检查。

## 实测

DSC_2692 的隔离测试使用两个重叠选区。第一层磨皮 55，第二层曝光 +0.02 EV、明暗塑形 30。单次全尺寸处理及预览裁片生成约 6.3 秒。最终改动 143159 像素，保护侧与原片逐像素相同，导出与离线重放逐像素相同。该测试验证功能正确性，未对审美质量打分。
