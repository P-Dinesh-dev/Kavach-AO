# PowerShell twin of scripts/py.  Usage: .\scripts\py.ps1 -m pytest -q
$root = Split-Path -Parent $PSScriptRoot
$appdata = if ($env:APPDATA) { $env:APPDATA } else { Join-Path $env:USERPROFILE "AppData\Roaming" }
$py = if ($env:KAVACH_PYTHON) { $env:KAVACH_PYTHON } else { Join-Path $appdata "uv\python\cpython-3.15-windows-x86_64-none\python.exe" }
$env:PYTHONPATH = "$root\scripts\pyboot;$root" + $(if ($env:PYTHONPATH) { ";$env:PYTHONPATH" } else { "" })
& $py @args
exit $LASTEXITCODE
