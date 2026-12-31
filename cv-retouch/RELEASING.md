# 版本演练与回退

## 版本来源与更新顺序

[版本文件](src/changzhao/_version.py)中的 `__version__` 是 SDK 版本的唯一来源。pyproject.toml 构建时读取同一属性。源码注册和可编辑安装都能读取 `changzhao.__version__`。M6.9 是产品里程碑，算法、工程文件和配方按自己的兼容版本读取。

1. 按改动选择主版本、次版本或补丁版本，分别对应破坏兼容、增加兼容功能和兼容修复。开发构建使用 `.devN` 递增，候选使用 `rcN`，正式版去掉后缀。仅在明确准备相应版本时调整编号。
2. 更新[版本变化](CHANGELOG.md)，记录用户影响、升级或回退要求和不兼容项。涉及历史数据时使用旧工程副本验证读取、预览与重放。
3. 在干净副本执行下方演练。可编辑安装后 `tools/check_version.py` 检查源码目录和发行元数据。若版本不同，核对安装目录并重新安装当前源码。仅用 install-sdk.py 注册的环境没有发行元数据，直接检查运行时版本。
4. 对照候选提交、版本、锁文件与验收结果。回退时使用上一版完整源码和依赖重新安装，避免只改版本字符串。

## 源码包演练

交付单元为 cv-retouch 完整源码包（指向上层仓库及壁纸工程的导航仅在完整仓库内可用），包含 SDK、脚本、前端、示例内核和配置。必须保留目录关系。以下命令从仓库根目录运行，使用新的空目录。

~~~powershell
$rev = git rev-parse HEAD
$dest = Join-Path $env:TEMP ([guid]::NewGuid().ToString())
New-Item -ItemType Directory $dest
git archive --format=zip -o "$dest/candidate.zip" $rev cv-retouch
Expand-Archive "$dest/candidate.zip" "$dest/candidate"
Set-Location "$dest/candidate/cv-retouch"
Get-FileHash requirements-win.lock,package-lock.json
.\tools\check.ps1
~~~

记录提交、锁文件摘要、系统版本、本地检查与远端运行链接。按[测试指南](TESTING.md)复核本机样本。核对[版本变化](CHANGELOG.md)和旧配方。任一必要项未验证、出现无解释回归、原片或偏好变化时暂停发布。

回退时将上个已验证提交按同样方式解包至另一个空目录，按该版 README 重建环境。复制未被候选版本打开的测试工程，验证旧版能读取、恢复、预览。保持用户目录原样。仅在独立分支按依赖逆序撤销故障提交，重跑检查。涉及数据格式变化先验证兼容性，禁止用旧数据覆盖当前工程。
