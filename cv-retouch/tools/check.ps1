param([string]$Python = "python")
$ErrorActionPreference = "Stop"

function Invoke-Checked([string]$phase, [string]$program, [string[]]$arguments) {
    Write-Host "[$phase] $program"
    & $program @arguments
    if ($LASTEXITCODE -ne 0) { throw "[$phase] $program failed ($LASTEXITCODE)" }
}

Push-Location (Join-Path $PSScriptRoot "..")
try {
    $py = ".\local\env\checks\Scripts\python.exe"
    if (!(Test-Path $py)) {
        Invoke-Checked "Create environment" $Python @("-m", "venv", "local/env/checks")
    }
    Invoke-Checked "Interpreter" $py @("-c", "import sys; assert sys.version_info[:2] == (3, 12) and sys.maxsize > 2**32")
    Invoke-Checked "Locked dependencies" $py @("-m", "pip", "install", "-r", "requirements-win.lock")
    Invoke-Checked "Editable SDK" $py @("-m", "pip", "install", "--no-build-isolation", "--no-deps", "-e", ".[dev]")
    Invoke-Checked "Dependency consistency" $py @("-m", "pip", "check")
    Invoke-Checked "Browser dependencies" "npm.cmd" @("ci", "--ignore-scripts", "--no-audit", "--no-fund")
    Invoke-Checked "SDK import" $py @("-I", "-B", "-c", "import changzhao as cz; print(cz.tools())")
    Invoke-Checked "Static analysis" $py @("-m", "ruff", "check", "src", "tools", "tests")
    Invoke-Checked "Verification" $py @("-I", "-B", "-X", "utf8", "tools/verify.py")
} finally {
    Pop-Location
}
