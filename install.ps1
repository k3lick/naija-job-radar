# naija-job-radar installer — Windows PowerShell.
# Starts the server on 127.0.0.1:8080 in the background.
# Usage: .\install.ps1            (start)
#        .\install.ps1 -Stop      (stop)
#        .\install.ps1 -Foreground
param(
  [switch]$Stop,
  [switch]$Foreground,
  [int]$Port = 8080
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$PidFile = ".naija-job-radar.pid"
$LogFile = ".naija-job-radar.log"

if ($Stop) {
  if (Test-Path $PidFile) {
    $pidValue = Get-Content $PidFile
    try { Stop-Process -Id $pidValue -ErrorAction Stop; Write-Host "Stopped naija-job-radar (PID $pidValue)." }
    catch { Write-Host "No running server found for PID $pidValue." }
    Remove-Item $PidFile -Force
  } else {
    Write-Host "No PID file — server is not running."
  }
  exit 0
}

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) { $python = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $python) {
  Write-Host "Error: Python 3 not found on PATH. Install it from https://www.python.org/downloads/ and re-run."
  exit 1
}

if (-not (Test-Path ".env")) {
  Copy-Item ".env.example" ".env"
  Write-Host "Created .env from .env.example (no keys needed to browse jobs)."
}

if ($Foreground) {
  Write-Host "Starting naija-job-radar in foreground on http://127.0.0.1:$Port"
  & $python.Source server.py
  exit $LASTEXITCODE
}

if (Test-Path $PidFile) {
  $oldPid = Get-Content $PidFile
  try { Stop-Process -Id $oldPid -ErrorAction Stop; Start-Sleep -Seconds 1 } catch {}
  Remove-Item $PidFile -Force
}

$proc = Start-Process -FilePath $python.Source -ArgumentList "server.py" `
  -WorkingDirectory $PSScriptRoot -WindowStyle Hidden `
  -RedirectStandardOutput $LogFile -RedirectStandardError "$LogFile.err" -PassThru
$proc.Id | Out-File -Encoding ascii $PidFile

for ($i = 0; $i -lt 10; $i++) {
  try {
    $r = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/healthz" -TimeoutSec 2
    if ($r.status -eq "ok") {
      Write-Host "Server is up. Open http://127.0.0.1:$Port in your browser."
      Write-Host "Then click 'Refresh listings' (or run: python fetch.py) to pull jobs."
      exit 0
    }
  } catch { Start-Sleep -Seconds 1 }
}
Write-Host "Server did not answer the health check. See $LogFile / $LogFile.err"
exit 1
