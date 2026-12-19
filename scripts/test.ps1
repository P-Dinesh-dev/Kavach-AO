# The one test command (PowerShell twin of scripts/test.sh): every offline test with coverage (fails under 60 %,
# see [tool.coverage.report]), then the web type check. Reports: reports/coverage/index.html, reports/coverage.xml.
#
# Usage:  .\scripts\test.ps1                 # everything
#         .\scripts\test.ps1 -NoWeb           # Python only
#         .\scripts\test.ps1 -k rbac          # extra arguments go to pytest (coverage still applies)
param(
    [switch]$NoWeb,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$PytestArgs = @()
)

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
New-Item -ItemType Directory -Force -Path (Join-Path $Root "reports") | Out-Null

# Same interpreter choice as scripts/py.ps1 (the venv launcher is blocked by Avast on this PC).
$appdata = if ($env:APPDATA) { $env:APPDATA } else { Join-Path $env:USERPROFILE "AppData\Roaming" }
$wrapperPy = if ($env:KAVACH_PYTHON) { $env:KAVACH_PYTHON } else { Join-Path $appdata "uv\python\cpython-3.15-windows-x86_64-none\python.exe" }

$pytestCmd = @("-m", "pytest", "--cov", "--cov-report=term", "--cov-report=html:reports/coverage",
    "--cov-report=xml:reports/coverage.xml") + $PytestArgs

$status = 0
if (Test-Path $wrapperPy) {
    Write-Host "[test] Python: scripts\py.ps1 interpreter (this PC)"
    $env:PYTHONPATH = "$Root\scripts\pyboot;$Root" + $(if ($env:PYTHONPATH) { ";$env:PYTHONPATH" } else { "" })
    & $wrapperPy @pytestCmd
} else {
    Write-Host "[test] Python: python from PATH"
    & python @pytestCmd
}
if ($LASTEXITCODE -ne 0) { $status = $LASTEXITCODE }

if (-not $NoWeb) {
    $webDir = Join-Path $Root "apps\web"
    if ((Test-Path (Join-Path $webDir "node_modules")) -and (Get-Command pnpm -ErrorAction SilentlyContinue)) {
        Write-Host "[test] web type check (pnpm exec tsc --noEmit in apps\web)"
        Push-Location $webDir
        & pnpm exec tsc --noEmit
        $webStatus = $LASTEXITCODE
        Pop-Location
        if ($webStatus -ne 0) { $status = $webStatus }
    } else {
        Write-Host "[test] web type check SKIPPED: needs apps\web\node_modules and pnpm (run scripts\setup.ps1)"
    }
}

if ($status -eq 0) {
    Write-Host "[test] PASSED. Coverage report: reports\coverage\index.html"
} else {
    Write-Host "[test] FAILED (exit $status)"
}
exit $status
