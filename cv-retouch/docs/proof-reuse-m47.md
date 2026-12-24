# M4.7 复用打样成片

工作台会短暂保留 [M4.6 打样](delivery-proof-m46.md)时生成的母版和实际成片。确认导出时重新核对输入与暂存文件，校验通过后将这批文件移入新的工程导出目录。已经看过的 JPEG、TIFF 或分层 PSD 无需再编码一次。

## 工作台

1. 重启工作台，打开照片，点「导出成片」，选择格式、位深、色域和其他成片设置。
2. 点「预览成片」。首次打样仍会按原尺寸精修、检查、编码和回读。成功后，窗口显示「已打样」和可直接导出的截止时间。
3. 拖动滑杆检查母版和成片。切换「打样显示色域」会自动用同一批文件更新预览，保留滑杆位置。点「刷新预览」也会重新检查文件。两种操作都不会延长有效期。
4. 满意后点「导出已打样成片」。完成窗口显示「已复用打样成片」和下载链接。若只想查看效果，直接关闭窗口即可。

| 操作或事件 | 结果 |
|---|---|
| 调整打样显示色域、滑杆或偏差标记 | 不改变成片，可继续复用 |
| 修改输出 ICC、工作色域、格式、尺寸、文件名或其他成片设置 | 工作台清除旧预览。要核对新成片，请重新打样 |
| 保存新的处理版本、把照片移入回收站 | 释放该照片的暂存 |
| 同一工程内又成功暂存一次打样 | 只有最近一次有效，其他标签页和 Agent 也共用这个名额 |
| 到期、关闭窗口或离开页面 | 到期后不能复用。关闭窗口或离开页面时浏览器会请求提前释放 |
| 跳过打样，或到期后直接点「导出」 | 按当前设置重新渲染并导出 |

若收到版本、规格或文件变化的提示，本次复用请求会停止，不会自动改成普通导出。请确认当前照片与版本，必要时重新载入并打样。

## 有效期与文件

- 每个工程最多保留一份，默认从首次打样成功起计 **10 分钟**。服务端检查剩余时间，页面上的截止时间仅供参考。一次成功导出会消耗这份打样，重复提交不会产生第二条记录。
- 校验范围包括照片和处理版本、图层与选区、保护区、导出规格、原片、RAW 显影参数、冻结配方及其依赖、自定义输出 ICC 和暂存目录内的文件。正式导出使用与打样相同的成片字节。数据库登记失败时会尝试把文件移回暂存目录。
- 暂存位于本机工程存储区的 `.proof-*` 临时目录，可能含大尺寸母版、原始图层和拍摄信息。请留足磁盘空间。仅打样不新增编辑版本或导出记录，也不会返回正式成片下载链接。
- 正常退出服务会清理暂存。浏览器未能发出释放请求时，由服务端定时清理。进程被强制终止或文件被占用时，磁盘上可能残留临时文件。重启服务后旧编号失效。
- 预览仍有分辨率和显示设备限制。色域偏差标记的含义及分层文件的隐私提示见 [M4.6](delivery-proof-m46.md)。

## Agent 与本地接口

在 `cv-retouch/` 中执行。先启动工作台，打开目标照片，将 `$id` 设为照片 ID。以下示例使用默认工程和端口。非默认工程请在每次调用时指定相同的 `--project`，改过服务端口时加 `--port`。

```powershell
$py = 'local/env/.venv/Scripts/python.exe'
$cli = 'src/scripts/local_agent.py'
$spec = 'config/export_p3_tiff.json'
$current = & $py -B -X utf8 $cli pipeline --id $id | ConvertFrom-Json
$revision = $current.revision

# 保留打样，读取摘要和剩余秒数
$ticket = & $py -B -X utf8 $cli pipeline --id $id --revision $revision --proof-spec $spec --proof-display sRGB --keep-proof | ConvertFrom-Json
$ticket | Select-Object working_profile, display_profile, gamut, expires_in, delivery_sha256

# 可选，切换显示色域并复查偏差
& $py -B -X utf8 $cli pipeline --id $id --revision $revision --proof-spec $spec --proof-display 'Display P3' --proof-token $ticket.proof_token
```

确认导出后，核对返回的 SHA-256。

```powershell
$result = & $py -B -X utf8 $cli pipeline --id $id --revision $revision --export-spec $spec --proof-token $ticket.proof_token | ConvertFrom-Json
$result.reused_proof -and ($result.delivery_sha256 -eq $ticket.delivery_sha256)
```

若决定放弃，请跳过导出，执行以下命令。

```powershell
& $py -B -X utf8 $cli pipeline --id $id --discard-proof $ticket.proof_token
```

单独使用 `--proof-spec` 仍只返回摘要，计算结束即释放文件。命令行打样不返回图像字节。工作台使用 `POST /api/pipeline`，服务端通过 `GET /api/registry` 的 `io.proof.retain_seconds` 公布有效期。

| 操作 | 请求字段 |
|---|---|
| 新建暂存 | `action=proof`，传入 `id`、`revision`、`spec` 和 `retain=true` |
| 刷新打样 | `action=proof`，传入相同的 `id`、`revision`、`spec`，用 `proof_token` 替换 `retain` |
| 确认导出 | `action=export`，传入 `id`、`revision`、`spec` 和 `proof_token` |
| 放弃 | `action=discard_proof`，仅另传 `id` 和 `proof_token` |

打样请求可用 `display_profile` 选择 `sRGB` 或 `Display P3`，可用 `images=false` 只取摘要。暂存响应中的 `spec` 可直接用于刷新或确认导出，`working_profile` 单独给出实际工作色域。若原规格省略了工作色域，请保持省略，显式指定色域可能改变旧配方的 ICC 转换方式。

## 本地验证

在一张 5504 × 8256 的人像上，Edge 以 Display P3 为工作色域，导出 16 位 sRGB TIFF，使用感知意图，关闭黑点补偿。下表记录两次本机测量，各项耗时分别计时。

| 操作 | 第一次 | 第二次 |
|---|---:|---:|
| 首次打样，显示色域为 Display P3 | 67.52 秒 | 69.02 秒 |
| 切换到 sRGB 显示并更新预览 | 6.01 秒 | 6.14 秒 |
| 校验并确认导出 | 1.77 秒 | 1.70 秒 |

两次打样返回的 SHA-256 均与各自的导出清单一致。第二次还从磁盘重新读取正式 TIFF 并计算 SHA-256，结果与打样一致。耗时随原片、编码规格、磁盘和硬件变化。首次打样仍需完整渲染，刷新和确认导出也需要读取并校验文件。

```powershell
& $py -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
& $py -B -X utf8 tests/check_proof.py
& $py -B -X utf8 tests/check_media_io.py
```

[复用测试](../tests/test_proof_session.py)覆盖单次发布、并发提交、版本与规格检查、旧配方、RAW 显影变更、文件改动、过期清理和数据库失败回滚。[Edge 色卡和命令行检查](../tests/check_proof.py)验证显示切换、清理和命令行复用。[人像完整流程](../tests/check_media_io.py)验证滑杆位置、预览刷新、成片摘要和 RAW 版本。环境依赖见 [M4.4 验证说明](precision-m44.md)。
