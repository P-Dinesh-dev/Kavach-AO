# Stops and removes the live desktops, the lab and redis on the remote Docker host.
# Only this project's containers are touched; images and volumes are left alone.
$ErrorActionPreference = 'Stop'

$ctx = $env:KAVACH_DOCKER_CONTEXT
if (-not $ctx) { $ctx = 'friend' }

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Invoke-Docker {
    & docker --context $ctx @args
    if ($LASTEXITCODE -ne 0) { throw "docker $($args -join ' ') failed with exit code $LASTEXITCODE" }
}

$services = @('desktop1', 'desktop2', 'desktop3', 'lab', 'redis')

Invoke-Docker compose stop @services
Invoke-Docker compose rm -f @services
