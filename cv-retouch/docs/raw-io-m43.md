# M4.3 RAW 显影与 PS 级导入导出

**原始设计与目标范围。** 已实现部分、实测与待验收项目见 [M4.3 使用指南](media-io-m43.md) 与 [M4.4 高精度精修](precision-m44.md)。 目标是在现有本地审片台和精修管线里直接打开 RAW、先做基础显影再精修，并把导入、导出补齐到接近 Photoshop 的常用工作流：常见格式、16 位解码、ICC 色彩管理、透明与背景、元数据策略、缩放和多种成片格式。继续坚持原片只读、离线运行、本机处理、旧配方可重放和旧导出结果不变。

[英文任务书](../prompts/raw_io_m43.md) · [基础输入输出](retouch.md) · [工作台操作与接口](review-m15.md) · [工程包](photo-package-m42.md) · [当前工作台代码](../src/scripts/review_web.py)

## 1. 目标与边界

**对标的含义**：格式覆盖、色彩管理、元数据、显影流程、导出选项和错误提示向 Photoshop 常用行为看齐；不承诺复刻 Adobe Camera Raw 的私有相机配置、降噪、镜头校正算法或与 Photoshop 逐像素一致。PS 的 RAW 入口本质是 Camera Raw 解码与显影，本方案用本机 LibRaw/rawpy 做同类但可解释、可测试的实现。

**红线**：

- 只改 `cv-retouch/`，不碰 `wallpaper/`。
- 原片和历史版本只读；新导入、显影缓存、导出都写工作区或新输出目录，不覆盖已有文件。
- 既有 JPEG/PNG 导入、配方、处理记录、DOM 功能 ID、交互和后端接口保持兼容；默认导出仍生成 `retouched.png`，旧数据无需迁移。
- 不引入外部服务、云端账号、外部可执行文件或前端外部字体/图标；依赖装在 `local/env/.venv`，锁定版本。
- 先保证人像精修效果和既有测试通过，再扩大格式覆盖。

## 2. 现状与缺口

| 环节 | 当前实现 | 主要缺口 |
| --- | --- | --- |
| 导入格式 | 8 位 RGB/RGBA JPEG、PNG；单张 128 MB、6000 万像素 | 不支持 RAW、TIFF、PSD/PSB、WebP、AVIF；不支持 16 位、灰度、CMYK；动画/多页直接拒绝 |
| 方向与色彩 | EXIF 转正；有 ICC 时用 Pillow 转 sRGB，无 ICC 按 sRGB 处理 | 不保留原片 ICC/位深/DPI 供导出；无 RAW 相机矩阵与白平衡；无显影步骤 |
| 内部像素 | `retouch.load()` 返回 8 位 sRGB `uint8` RGB/RGBA；各脚本直接调用 `metadata()`/`load()` | 大量算法、蒙版、模型和配方假设 8 位 sRGB；16 位直接进管线会被截断 |
| 导出 | `retouch.py`/`studio.py` 输出 `retouched.png`/`portrait.jpg`；审片台只输出 `retouched.png` | 不能选格式、质量、子采样、位深、ICC、缩放、DPI、元数据；丢弃 EXIF/XMP/DPI；无统一导出规格与复核 |
| 资源管理 | `photo_package.py`、`photo_projects.py`、`review_web.py` 的格式/文件白名单只认 `.jpg/.jpeg/.png` 和旧导出文件 | 新格式原片、显影边车、导出文件和下载路由需要同步扩展；工程包需保持可迁移与可校验 |

## 3. 总体结构

```text
原片文件（RAW / JPEG / PNG / TIFF / PSD / WebP / AVIF）
        │  原始字节保持不变，SHA-256 作为照片身份
        ▼
source_io：探测格式/尺寸/方向/ICC/位深/透明/元数据
        │
        ├── 普通栅格 ──→ 解码、ICC 转工作空间、8 位工作帧
        │
        └── RAW ──→ raw_develop（LibRaw/rawpy，16 位线性解码与显影）
                         │  develop.json 边车 + 可重建缓存
                         ▼
                  16 位显影结果 ──→ 转 sRGB 工作帧（M4.3 8 位，M4.4 16 位）
        ▼
现有精修管线：蒙版、选区、基础/细节、局部图层、质量门限、配方冻结
        │  同一帧只渲染一次
        ▼
export_image：ExportSpec → 色彩转换 → 缩放 → 元数据 → 目标格式编码 → 重新打开校验
        │
        ├── 规范归档：retouched.png、profile.json、recipe.json、export.json
        └── 用户所选格式：export.<ext>（或用户指定安全文件名）
        ▼
新导出目录 exports/<run>/ + 数据库登记 + 下载链接 + 工程树
```

核心原则：

1. **原片身份不变**：去重、配方 `source.sha256` 和工程包摘要仍基于原始文件字节。RAW 显影参数以规范化 JSON 摘要 `develop_sha256` 进入 `source`，显影变化会使依赖它的配方自然失效，不会误用旧蒙版或旧导出。
2. **显影是精修前阶段**：先得到稳定的显示参考帧，再进入现有 8 位精修引擎；模型输入、肤色权重和既有算法保持 sRGB 语义，不在首期重写全部算法。
3. **导出是独立阶段**：精修结果先通过原有质量门限并写成规范帧，再按导出规格编码多种格式；各格式共享同一像素来源，避免重复跑全尺寸精修导致差异。
4. **原子发布**：解码、显影、编码都先写临时目录，校验成功后再改名发布；失败不留下半个导出或半个工程。

## 4. 导入与 RAW 显影

### 4.1 格式支持矩阵

| 格式 | M4.3（P0） | 后续（P1/P2） | 说明 |
| --- | --- | --- | --- |
| 相机 RAW（DNG、CR2/CR3、NEF/NRW、ARW/SR2、RAF、ORF、RW2、PEF、SRW、3FR、ERF、KDC、MRW、X3F 等） | 支持 LibRaw 能解析的格式；16 位线性解码；默认或自定义显影 | 镜头校正、更多降噪、相机风格配置、DNG 线性导出 | 扩展名白名单只用于初筛，最终以文件头与 LibRaw 探测为准；无法解析给出明确错误 |
| JPEG `.jpg/.jpeg` | 8 位 RGB/灰度；EXIF 方向；ICC 转换；CMYK 按 ICC 转 sRGB 并提示 | 导入时手动指定配置文件 | 继续拒绝动画；支持保留相机/镜头/曝光/日期元数据 |
| PNG `.png` | 8/16 位 RGB/RGBA/灰度/灰度+Alpha；iCCP/EXIF/XMP/DPI | 交错写出/更完整 XMP | 16 位先高精度解码再转工作帧 |
| TIFF `.tif/.tiff` | 8/16 位 RGB/RGBA/灰度；无压缩/LZW/Deflate/JPEG 等常见压缩；多页默认拒绝并提示 | 多页/图层 TIFF | 读取 ICC、EXIF、XMP、DPI |
| PSD/PSB `.psd/.psb` | 读取合成图（8/16 位 RGB；CMYK 转 sRGB 并提示）；保留原文件 | 读取图层树/蒙版；分层 PSD 导出 | 只读取数据，不执行嵌入内容；默认导入合成图 |
| WebP `.webp` | 8 位 RGB/RGBA，有损/无损；ICC/EXIF/XMP | 动画首帧选项 | Pillow 当前环境已带 WebP |
| AVIF `.avif` | 8 位 RGB/RGBA；ICC/EXIF/XMP | 10 位/HDR | Pillow 当前环境已带 AVIF；不支持时明确报错 |
| HEIC/HEIF、BMP、GIF、JPEG 2000 | 暂不支持 | P1/P2 按需求追加 | 不为了格式数量引入不必要依赖 |

限制与安全检查：

- 单文件上限由 128 MB 调整为 **256 MiB**（RAW/TIFF/PSD 可能需要），解码像素仍限制 **6000 万**；超限在完整解码前拒绝。
- 探测尺寸、位深、页数、图层数、ICC 大小（如 ≤ 4 MiB）后再解码，防止解压炸弹；损坏/截断/加密/动画/不支持的模式返回可读错误，不写半成品。
- 原始字节完整复制到工作区，文件名只用于显示；路径校验、文件名清理和下载头编码沿用现有安全边界，中文文件名用 RFC 5987 方式下载。
- 新增 `source_meta.json` 保存格式、位深、色彩空间、DPI、透明、原始 ICC 摘要、相机/镜头/曝光元数据和方向；不把大块像素或完整私密元数据重复塞进每个配方。

### 4.2 RAW 显影配方

用 `rawpy`（LibRaw）把 RAW 解码为 16 位线性 RGB，再应用显影参数得到显示参考帧。首期只做摄影师最常用的显影控制，保持参数可解释、可重放：

| 控制 | 范围/选项 | 行为 |
| --- | --- | --- |
| 白平衡模式 | `as_shot`、`daylight`、`custom` | 默认沿用相机拍摄白平衡；自定义时用相对色温/色调 |
| 色温、色调 | 各 −100…100，默认 0 | 相对偏移映射到线性 RGB 通道增益，界面明确标注“相对”，不冒充绝对开尔文 |
| 曝光 | −5…+5 EV | 在线性 RGB 中乘以 `2^EV`，保留高光恢复余量 |
| 高光恢复 | 0…100 | 映射到 LibRaw 高光处理策略；不可用时回退并记录警告 |
| 阴影 | −100…100 | 线性/感知权重提升暗部，保护黑位 |
| 对比度 | −100…100 | 以中间调为支点的柔和 S 曲线 |
| 饱和度 | −100…100 | 在线性/显示转换后调整，默认 0 |
| 输出风格 | `standard`（默认）、`linear` | `standard` 做温和显示映射；`linear` 保留线性供后续流程，默认导出仍转 sRGB |
| 去马赛克 | AHD（默认）、可选 DCB/LMMSE | 首期只暴露安全选项，按解码耗时与显影质量实测决定是否开放 |

`develop.json` 示例（放在 RAW 副本旁，字段固定、拒绝未知字段）：

```json
{
  "version": 1,
  "engine": "libraw-0.21.4",
  "source_sha256": "<原始 RAW 字节 SHA-256>",
  "decode": {"demosaic": "AHD", "highlight": "blend", "orientation": "auto"},
  "wb": {"mode": "as_shot", "temp": 0, "tint": 0},
  "tone": {"exposure": 0.0, "highlights": 0, "shadows": 0, "contrast": 0, "saturation": 0},
  "profile": "standard"
}
```

- 规范化 JSON（固定键顺序/分隔符）的 SHA-256 为 `develop_sha256`；`engine` 和参数都参与摘要，解码库升级不会悄悄改变旧配方结果。
- `develop.json` 是工作区副本的边车，不写回用户原始目录。显影缓存位于 `local/cache/developed/<raw_sha>/<develop_sha>.tif`（16 位、sRGB 显示参考），可按缓存策略重建和清理，不进入工程包。
- 首期显影在导入阶段确定；导入后若要改显影，走“重新显影”并明确提示会重建基础层、旧配方和导出保留但不再对应当前像素。多显影版本管理留到后续。

### 4.3 现有代码如何接入 RAW

- 新增 `source_io.py` 统一探测和解码；`retouch.metadata(path)` 与 `retouch.load(path, small)` 变成兼容门面：
  - 普通 JPEG/PNG/TIFF/PSD/WebP/AVIF：`metadata` 返回原有 `{sha256,width,height}`，`load` 返回 8 位 sRGB RGB/RGBA 数组，旧配方和调用方不变。
  - RAW：`metadata` 返回 `{sha256,width,height,develop_sha256}`；`load` 读取同目录 `develop.json`（不存在则用默认显影），必要时解码并写缓存，再返回 8 位 sRGB 工作数组。
  - 新增可选高精度入口 `load(..., high_precision=True)` 供显影/导出使用；首期精修引擎仍只消费 8 位工作帧。
- 这样 `style_m13.py`、`style_m14.py`、`studio.py`、`review_web.py` 和推理缓存基本无需理解 RAW 细节；原片哈希、配方校验、蒙版缓存键自动覆盖显影变化。
- 命令行自定义显影：新增 `develop.py`，可探测 RAW、预览显影、把指定 `develop.json` 渲染为 16 位 TIFF；再把这个 TIFF 交给 `retouch.py`/`studio.py` 作为普通输入。工作台则在导入副本旁维护 `develop.json`，两套路径都能重放。
- 显影预览用半尺寸或长边约 1600 像素的代理，缓存后拖动滑块只重跑代理；提交导入、进入原尺寸复核和导出时才做全尺寸解码与显影。

### 4.4 导入流程与界面

普通格式保持现有“选择文件 → 上传 → 自动处理 → 打开照片”的一步流程。RAW 采用类似 Camera Raw 的暂存确认流程：

1. `POST /api/import` 收到 RAW 后只写入导入暂存区并探测，返回 `draft` 令牌、元数据、默认显影参数和代理预览；不立刻运行基础/细节分析。
2. 前端弹出扁平深色「显影」对话框：左侧代理预览和直方图/剪切提示，右侧显影滑块、相机/镜头/ISO/快门/光圈/焦距信息和「复位」「使用默认设置直接导入」「应用显影并导入」。拖动只请求代理预览，应用按钮在渲染中禁用，取消或超时清理暂存。
3. `POST /api/develop/commit` 校验令牌、参数和原片哈希，做全尺寸解码/显影，写入 `source.raw`、`develop.json`、`source_meta.json`，再复用现有 `Desk.process()` 生成基础层和细节层并发布照片。重复原片直接提示已存在，不覆盖。
4. 暂存区使用随机令牌、TTL 清理和现有锁，接口不接受路径参数；非 RAW 的 `/api/import` 响应保持原样，旧前端/客户端不受影响。

## 5. 导出体系

### 5.1 格式矩阵

M4.3 的精修引擎仍是 8 位 sRGB，因此**首期所有导出都是 8 位有效精度**（即使容器/ICC 支持高位深也不伪造 16 位）；真正的 16 位/10 位导出放在 M4.4 引擎升级后。格式先覆盖 PS 常用成片格式：

| 格式 | M4.3（P0） | 关键选项 | 后续 |
| --- | --- | --- | --- |
| JPEG `.jpg` | 支持 | 质量 1–100、4:4:4/4:2:2/4:2:0、渐进式、优化、ICC、EXIF/XMP/DPI、透明垫底色 | 目标文件大小、更多预设 |
| PNG `.png` | 支持 | 压缩 0–9、RGB/RGBA、ICC、EXIF/XMP、DPI、透明 | 16 位、Adam7 交错 |
| TIFF `.tif/.tiff` | 支持 | 8 位 RGB/RGBA、无压缩/LZW/Deflate、ICC、EXIF/XMP/IPTC、DPI | 16 位、JPEG 压缩、分层 TIFF |
| PSD `.psd` | 支持合成图 | 8 位 RGB、嵌入 ICC、分辨率信息、EXIF/XMP | 16 位、分层 PSD（原片/调整后/蒙版/局部图层）、PSB |
| WebP `.webp` | 支持 | 有损/无损、质量、压缩方法、Alpha、ICC/EXIF/XMP | 动画、更多预设 |
| AVIF `.avif` | 支持 | 有损/无损、质量、速度、子采样、Alpha、ICC/EXIF/XMP | 10 位/HDR |
| GIF/BMP/JPEG 2000/HEIC | 暂不支持 | — | 按实际需求评估 |

- 依赖：Pillow 当前环境已具备 JPEG/PNG/TIFF/WebP/AVIF 和 LittleCMS；PSD 写入使用 `psd-tools` 固定版本（实现前验证当前版本写入合成图/像素图层能力，不足则补最小写入器并用重新打开校验）；16 位路径在 M4.4 评估 `tifffile`/`imagecodecs` 等，不在首期盲目加依赖。
- 所有输出必须重新打开校验：尺寸、通道/模式、位深、是否可解码、ICC 是否存在、透明/垫底结果、文件非空；任何一项失败都撤销本次发布。

### 5.2 ExportSpec 与预设

新增版本化 `ExportSpec`，Web/CLI/Agent 共用，后端严格校验字段、范围、格式选项和文件名；未知字段拒绝，不把任意路径传给编码器。

```json
{
  "version": 1,
  "format": "jpeg",
  "filename": "DSC_2692_export.jpg",
  "color": {"profile": "sRGB", "intent": "relative", "bpc": true},
  "bit_depth": 8,
  "resize": {"mode": "none"},
  "options": {"quality": 92, "subsampling": "4:4:4", "progressive": true, "optimize": true},
  "metadata": {"exif": "camera", "gps": false, "xmp": true, "iptc": false, "dpi": 300},
  "matte": "#ffffff"
}
```

- `resize.mode` 支持 `none`、`long_edge`、`percent`、`width_height`；默认不放大，插值默认 Lanczos，可选双三次；缩放放在精修和色彩转换之后、元数据写入之前。
- 内置预设放在 `config/export_presets.json`，至少包含：高质量 JPEG（sRGB/q92/4:4:4）、网络 JPEG（sRGB/q80/4:2:0，可选长边 2048）、无损 PNG、归档 TIFF（LZW）、PSD 合成图、WebP、AVIF。用户自定义预设留到后续。
- 导出响应保留旧字段 `url`、`profile`、`run`、`folder`，并新增 `outputs`（主文件、规范 PNG、profile、recipe、export.json 的下载地址和本机路径）与 `spec`；旧客户端仍能下载 `retouched.png`。

### 5.3 渲染、编码与发布

1. 继续用现有导出路径（`m14.main`/局部合成/质量门限）从冻结配方全尺寸重算一次，生成规范 `retouched.png`（8 位 sRGB，保留 Alpha）、`profile.json`、`recipe.json`。规范帧是本次所有格式的唯一像素来源。
2. 读取规范帧（无损 PNG）后按 ExportSpec 转换 ICC、缩放、处理透明/垫底、写入元数据并编码目标格式。这样不重复跑精修和推理，也保证 PNG/JPEG/TIFF/PSD/WebP/AVIF 像素一致。
3. 在临时目录写 `export.json`（规格、源配方摘要、规范帧哈希、各输出文件哈希、尺寸、位深、ICC 描述、编码器版本、元数据策略、警告）和输出文件，全部校验后一次改名发布到 `exports/<run>/`，再写 `project_exports` 登记。
4. 新下载路由只接受 `exports/<run>/` 下白名单/登记过的文件名（安全字符正则，含中文文件名时用正确 Content-Disposition），补充 MIME：`.tif/.tiff`、`.webp`、`.avif`、`.psd`、`export.json`。导出目录和旧导出文件只读，不覆盖。
5. 工程树「导出」列出实际文件；`photo_projects.py` 统计和回收站、`preview_cache.py` 清理继续只把导出当保留资源，不误删新格式。

### 5.4 色彩管理与元数据

- **输入**：优先读取嵌入 ICC，用 LittleCMS 按相对比色 + 黑点补偿转换到工作 sRGB；无 ICC 时按 sRGB（灰度按灰度 Gamma 2.2）并给出警告；RAW 用相机矩阵与显影白平衡。原片 ICC/位深/DPI 存入 `source_meta.json`。M4.3 默认自动转换；导入时手动指定/分配配置留到后续。
- **输出**：默认转 sRGB 并嵌入 ICC。支持“转换到指定配置文件”和“保留原片配置文件”（当原片有可用的 RGB ICC 时）；自定义 ICC 仅从配置目录或经校验的上传文件读取，限制大小并用 LittleCMS 解析验证。Display P3/Adobe RGB/ProPhoto 等广色域内置配置在确认许可和生成方式后于后续加入，不在首期随意捆绑来源不明的 ICC 文件。
- **元数据策略**：默认保留相机/镜头/曝光/日期等拍摄 EXIF，去掉 GPS 和序列号；可选保留全部、仅保留 XMP/IPTC 或全部剥离。导出统一把 Orientation 置为 1（像素已转正），**绝不复制原 EXIF 缩略图**（否则预览会显示未修原图），必要时用成片重新生成；写入 Software 标识。DPI 默认沿用原片或 72，可在规格中覆盖。
- **格式能力透明**：每种编码器实际支持哪些元数据在能力表中声明；请求了某格式不支持的项目时，UI 禁用或在结果中明确警告/拒绝，不静默丢弃。CMYK 导出、软打样、显示器配置管理留到后续。
- **透明**：PNG/WebP/AVIF/TIFF/PSD 保留 Alpha；JPEG 不支持 Alpha，按 `matte`（默认白色）合成并提示；PSD 合成图按嵌入背景/透明规则写，分层导出后续处理。

### 5.5 界面、接口与命令行

- **界面**：保留 `#import`、`#picker`、`#export`、`#exportResult` 等现有 ID 和交互。`#picker` 扩展可接受格式；`#export` 打开 VS Code 扁平风格导出对话框（格式、预设、质量/压缩、ICC、缩放、元数据、文件名预览、导出按钮），完成后列出保存路径和各文件下载；`#exportResult` 仍保留“快速下载当前预览图”。照片信息区/提示显示源格式、位深、相机和显影状态。新对话框沿用现有 `dialog()` 和紧凑样式，不引入新视觉风格。
- **接口**：
  - `GET /api/registry` 增加 `io` 能力：导入/导出格式、显影控制范围、导出预设、文件/像素限制、可用 ICC 列表；前端和 Agent 不硬编码能力。
  - 导入：`/api/import` 普通文件保持原响应；RAW 返回 `draft`，配合 `/api/develop/preview`、`/api/develop/commit`、`/api/develop/cancel`。
  - 导出：现有 `/api/pipeline` 的 `action=export` 和 `/api/export` 接受可选 `spec`，省略时保持旧行为；校验仍要求同源、`X-Desk: 1`、照片/版本/配方一致。
- **命令行/Agent**：`retouch.py export`、`studio.py` 支持可选 `--export-spec`，默认行为不变；新增 `develop.py` 处理 RAW 探测/显影；`local_agent.py` 可读取 `registry.io` 并传导出规格，继续禁止 Agent 指定任意输出路径。

## 6. 数据、工程包与兼容

```text
imports/<key>/
  source.raw (或 source.jpg/png/tif/psd/webp/avif)
  develop.json          # 仅 RAW；规范化 JSON
  source_meta.json      # 格式、位深、色彩、DPI、相机/镜头等
  base/ detail/         # 现有基础层与细节层
exports/<run>/
  retouched.png profile.json recipe.json retouch.ipynb
  export.<ext> export.json   # 按需
  ...                   # 其余既有证据文件
```

- **配方兼容**：普通格式 `source` 仍只有 `sha256/width/height`，旧配方、旧测试和旧导出不变；RAW 的 `source` 追加 `develop_sha256`，旧版校验器遇到新配方会明确拒绝而不是误放行。所有新字段只增不改，破坏兼容时提升配方版本并给迁移说明。
- **工程包**：格式升级为 `cvproj/2`（读取继续支持 `cvproj/1`），包含原片字节、`develop.json`、`source_meta.json` 和现有资源；不把可重建的显影缓存塞进包。导入时校验原片与边车摘要，重新生成显影结果并与清单中的 `developed_sha256` 比对，解码环境不一致时明确报错，不静默替换像素。白名单、大小/条目上限、路径校验和回滚沿用现有实现。
- **资源与回收站**：`photo_package.py`、`photo_projects.py`、`review_web.py` 的格式/文件白名单扩展新原片、边车、导出格式和 `export.json`；回收站只移动既有 assets/run-notebooks，原片和边车继续按原规则保留；占用统计包含新导出文件。
- **缓存**：显影缓存和代理预览属于可重建缓存，纳入 `preview_cache` 的容量与清理策略；清理后从原片 + 显影边车重建，不影响配方和导出。

## 7. 分期与验收

**建议实施顺序**：

1. **M4.3a 基础 I/O**：`source_io.py`、格式探测/限制、JPEG/PNG/TIFF/PSD 合成图/WebP/AVIF 导入、ICC/方向/元数据读取、`load` 兼容层、工程包/回收站/下载路由适配。先用现有 JPEG/PNG 回归证明旧行为字节不变。
2. **M4.3b RAW 显影**：`raw_develop.py`/`develop.py`、`develop.json` 与缓存、RAW 暂存导入流程、显影对话框、CLI 与测试 RAW 样本、工程包 v2。
3. **M4.3c 导出体系**：`export_image.py`、ExportSpec 与预设、格式编码与重新打开校验、色彩/元数据、导出对话框、工程树和 Agent/CLI 接口。
4. **M4.4 高精度与广色域**：16 位工作帧与精修引擎、真 16 位 PNG/TIFF/PSD、10 位 AVIF、广色域 ICC、分层 PSD/PSB、显影多版本和更多 Camera Raw 风格控制。

**验收要点**：

- RAW：至少用 3 种相机 RAW + DNG 实测（样本需许可清晰、可放测试夹具或本机验证），核对方向、颜色、显影预览、全尺寸提交、精修、导出、重启重放、工程包迁移和回收站；原片字节 SHA-256 始终不变。
- 导入：P0 每种格式覆盖 8/16 位、RGB/RGBA/灰度、ICC、EXIF 方向、DPI；损坏、截断、超限、动画/多页、非法 ICC 有明确错误且无残留。
- 导出：每种格式重新打开验证尺寸/模式/位深/ICC/元数据/透明；JPEG 垫底、TIFF 压缩、PSD 重新打开、WebP/AVIF 有损无损都要测；请求不支持的元数据项不静默丢失。
- 兼容：默认导出仍生成 `retouched.png`/`profile.json`，旧 JPEG/PNG 配方重放和默认导出逐像素不变；全部现有测试通过；浏览器验证新对话框、中文文件名下载、失败清理和窄屏布局，控制台无错误。
- 性能：记录 RAW 代理预览、全尺寸解码/显影、各格式编码耗时和峰值内存；全尺寸任务串行，不因预览/导出并发拖垮现有审片流程。

**依赖与风险**：`rawpy`/LibRaw 与 `psd-tools` 先验证 Python 3.12 Windows wheel、版本锁定和许可；LibRaw 对少数新机型支持滞后，需要明确提示；PSD 写入能力和 16 位 Pillow 编码限制先做小实验再定库；ICC 广色域配置需核对再分发许可；ACR 风格的相机配置/降噪无法首期完全对齐，应在 UI 和文档中说明“本地显影”与 Camera Raw 的差别。

**默认取舍（可按需要调整）**：首期精修引擎保持 8 位 sRGB，先完成 RAW 16 位显影和格式/色彩/元数据导出，真 16 位导出放 M4.4；PSD 首期先写合成图，后续再写分层；显影在导入时确认，导入后改显影需重建基础层；广色域内置 ICC 放后续。若要求首期就交付真 16 位 TIFF/PSD 或分层 PSD，需要把对应引擎/写入器工作提前，工期和回归范围会明显增加。
