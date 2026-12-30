param([string]$Python = "python")
$ErrorActionPreference = "Stop"

function Invoke-Checked([string]$program, [string[]]$arguments) {
    & $program @arguments
    if ($LASTEXITCODE -ne 0) { throw "$program failed ($LASTEXITCODE)" }
}

Push-Location (Join-Path $PSScriptRoot "..")
try {
    $py = ".\local\env\checks\Scripts\python.exe"
    if (!(Test-Path $py)) {
        Invoke-Checked $Python @("-m", "venv", "local/env/checks")
    }
    Invoke-Checked $py @("-c", "import sys; assert sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32")
    Invoke-Checked $py @("-m", "pip", "install", "-r", "requirements-win.lock")
    Invoke-Checked $py @("-m", "pip", "install", "--no-build-isolation", "--no-deps", "-e", ".[dev]")
    Invoke-Checked $py @("-m", "pip", "check")
    Invoke-Checked "npm.cmd" @("ci", "--ignore-scripts", "--no-audit", "--no-fund")
    Invoke-Checked $py @("-I", "-B", "-c", "import changzhao as cz; print(cz.tools())")
    Invoke-Checked $py @("-m", "ruff", "check", "src", "tools", "tests")
    Invoke-Checked $py @("-I", "-B", "-X", "utf8", "tools/verify.py")
} finally {
    Pop-Location
}
