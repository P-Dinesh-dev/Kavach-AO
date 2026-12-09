# Forwards the remote Docker host's Kavach ports to this PC. Keep this window open while the backend runs.
#   3001-3003  Playwright ws endpoints (desktop1..3)
#   6081-6083  noVNC (desktop1..3)
#   8088       lab replica
#   6379       redis
#   8090       Go high-speed fetcher (kavach-fastfetch)
# Usage: .\scripts\tunnel.ps1 [-SshHost mokshith-pc]
param(
    [string]$SshHost = ''
)

$ErrorActionPreference = 'Stop'
if (-not $SshHost) { $SshHost = $env:KAVACH_SSH_HOST }
if (-not $SshHost) { $SshHost = 'mokshith-pc' }

$ports = @(3001, 3002, 3003, 6081, 6082, 6083, 8088, 6379, 8090)
$forwards = @()
foreach ($p in $ports) {
    $forwards += '-L'
    $forwards += "$($p):127.0.0.1:$p"
}

$sshArgs = @('-N', '-o', 'ExitOnForwardFailure=yes', '-o', 'ServerAliveInterval=30', '-o', 'ServerAliveCountMax=3') + $forwards + @($SshHost)

Write-Host "Tunnelling $($ports -join ', ') via $SshHost (Ctrl+C to stop)"
& ssh @sshArgs
exit $LASTEXITCODE
