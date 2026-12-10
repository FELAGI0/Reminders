# Deploy the bot to a VPS over SSH.
#
# Only committed files travel to the server (git archive), so .env and other
# local secrets can't be swept in by accident. The .env is copied separately
# and kept with 600 permissions.
#
#   .\scripts\deploy.ps1
#   .\scripts\deploy.ps1 -RemoteHost 1.2.3.4 -RemoteDir /opt/reminders

param(
    [string]$RemoteHost = "31.77.222.106",
    [string]$RemoteUser = "root",
    [string]$RemoteDir = "/opt/reminders",
    [string]$KeyPath = "$env:USERPROFILE\.ssh\id_ed25519"
)

$ErrorActionPreference = "Stop"
$repoRoot = Split-Path -Parent $PSScriptRoot
$target = "$RemoteUser@$RemoteHost"
$archive = Join-Path $env:TEMP "reminders-deploy.tar.gz"
$sshOptions = @("-i", $KeyPath, "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=accept-new")

function Invoke-Remote {
    param([string]$Command)
    & ssh @sshOptions $target $Command
    if ($LASTEXITCODE -ne 0) { throw "ssh failed: $Command" }
}

if (-not (Test-Path (Join-Path $repoRoot ".env"))) {
    throw "missing .env next to the repo: fill in BOT_TOKEN first"
}
if (-not (Test-Path $KeyPath)) {
    throw "missing ssh key: $KeyPath"
}

$dirty = & git -C $repoRoot status --porcelain
if ($dirty) {
    Write-Host "warning: working tree is dirty, deploying the last commit only" -ForegroundColor Yellow
}

Write-Host "packing committed files..."
& git -C $repoRoot archive --format=tar.gz -o $archive HEAD
if ($LASTEXITCODE -ne 0) { throw "git archive failed" }

$listing = & tar -tzf $archive
if ($listing -match '(^|/)\.env$') {
    throw "archive contains .env, refusing to deploy"
}

Write-Host "uploading to $target : $RemoteDir"
& scp @sshOptions $archive "${target}:/tmp/reminders-deploy.tar.gz"
if ($LASTEXITCODE -ne 0) { throw "scp archive failed" }
& scp @sshOptions (Join-Path $repoRoot ".env") "${target}:/tmp/reminders.env"
if ($LASTEXITCODE -ne 0) { throw "scp .env failed" }

Write-Host "extracting and restarting..."
Invoke-Remote "mkdir -p $RemoteDir && tar -xzf /tmp/reminders-deploy.tar.gz -C $RemoteDir && install -m 600 /tmp/reminders.env $RemoteDir/.env && rm -f /tmp/reminders-deploy.tar.gz /tmp/reminders.env"

Invoke-Remote "APP_DIR=$RemoteDir bash $RemoteDir/scripts/remote-deploy.sh"

Remove-Item $archive -Force
Write-Host "done: $target $RemoteDir" -ForegroundColor Green
