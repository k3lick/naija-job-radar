# Stop the naija-job-radar server started by install.ps1.
$ErrorActionPreference = "SilentlyContinue"
Set-Location $PSScriptRoot
$PidFile = ".naija-job-radar.pid"
if (Test-Path $PidFile) {
  $pidValue = Get-Content $PidFile
  Stop-Process -Id $pidValue
  Remove-Item $PidFile -Force
  Write-Host "Stopped naija-job-radar (PID $pidValue)."
} else {
  Write-Host "No PID file — server is not running."
}
