# Builds and starts the live desktops, the lab and redis on the remote Docker host.
# Uses the `friend` docker context unless KAVACH_DOCKER_CONTEXT says otherwise. Does not start the api (profile "full").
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

Invoke-Docker compose build desktop1 desktop2 desktop3 lab
Invoke-Docker compose up -d @services
Invoke-Docker compose ps @services
