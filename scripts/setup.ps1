# One-command local setup (PowerShell twin of scripts/setup.sh): checks the tools, creates .env from .env.example
# (never overwrites an existing .env), installs the Python packages (uv sync) and the dashboard packages
# (pnpm install in apps/web), then prints the next steps.
#
# Usage:  .\scripts\setup.ps1            # check and install
#         .\scripts\setup.ps1 -CheckOnly # only check the prerequisites, change nothing
param([switch]$CheckOnly)

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$MinPy = [version]"3.14"
$problems = 0

function Note($msg) { Write-Host "[setup] $msg" }
function Bad($msg) { Write-Host "[setup] MISSING: $msg"; $script:problems++ }
function Have($name) { return [bool](Get-Command $name -ErrorAction SilentlyContinue) }

Note "checking prerequisites in $Root"

# Python 3.14 or newer (pyproject.toml: requires-python >=3.14). uv can fetch its own Python when it is missing.
$pyOk = $false
foreach ($cand in @("python", "py")) {
    if (Have $cand) {
        $ver = & $cand -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $ver -and ([version]$ver -ge $MinPy)) {
            $pyOk = $true
            Note "python: $ver ($cand)"
            break
        }
    }
}
if (Have "uv") {
    Note "uv: $(uv --version)"
} elseif (-not $pyOk) {
    Bad "Python $MinPy+ or uv (https://docs.astral.sh/uv/getting-started/installation/)"
}

if (Have "node") { Note "node: $(node --version)" } else { Bad "Node.js 20+ (https://nodejs.org)" }
if (Have "pnpm") {
    Note "pnpm: $(pnpm --version)"
} elseif (Have "corepack") {
    Note "pnpm: not installed; run 'corepack enable' once, then rerun this script"
} else {
    Bad "pnpm (npm install -g pnpm, or corepack enable)"
}

if (Have "docker") {
    Note "docker: found (optional, for the full stack)"
} else {
    Note "docker: not found (optional; without it, run the API and dashboard directly, see below)"
}

if ($problems -gt 0) {
    Write-Host "[setup] $problems prerequisite(s) missing. Install them and run this script again."
    exit 1
}
if ($CheckOnly) {
    Note "prerequisites OK (check only, nothing changed)"
    exit 0
}

# .env: copy the template once. An existing .env is never touched.
if (Test-Path ".env") {
    Note ".env exists: kept as it is"
} else {
    Copy-Item ".env.example" ".env"
    Note ".env created from .env.example (blank secrets; fill in the keys you use)"
}

if (Have "uv") {
    Note "uv sync (Python packages)"
    uv sync
    if ($LASTEXITCODE -ne 0) { Write-Host "[setup] uv sync failed"; exit 1 }
} else {
    Note "uv is not installed: install the packages with 'python -m pip install -e .' or install uv and rerun"
}

Note "pnpm install (apps/web)"
Push-Location (Join-Path $Root "apps\web")
pnpm install
$installStatus = $LASTEXITCODE
Pop-Location
if ($installStatus -ne 0) { Write-Host "[setup] pnpm install failed"; exit 1 }

@"

[setup] done. Next steps:

  Run the tests (one command, with coverage):
      .\scripts\test.ps1

  Run the full local stack (lab site, Redis, live desktops, API), needs Docker:
      docker compose --profile full up -d --build
    The API is not published to the host in docker-compose.yml; use the local run below for the dashboard.

  Run the API and the dashboard without Docker:
      uv run python -m apps.api.kavach_api.cli serve --port 8001
      `$env:NEXT_PUBLIC_API_URL = "http://localhost:8001"; pnpm --dir apps/web dev     # then open http://localhost:3000

  Optional lab site (a fictional hacked college site for demos and tests):
      `$env:LAB_PORT = "8088"; uv run python lab/server.py
      # and in .env: ALLOW_LAB_TARGETS=true, then scan http://127.0.0.1:8088/

  Environment variables: see README.md ("Environment variables") and .env.example.
"@ | Write-Host
