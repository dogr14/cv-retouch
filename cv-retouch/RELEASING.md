# 版本演练与回退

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
