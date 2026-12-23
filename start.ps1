<#
.SYNOPSIS
  Starts the read-only WhatsApp bridge in its own window and copies new messages.

.EXAMPLE
  .\start.ps1 -Link      # first time: shows the QR code to scan
.EXAMPLE
  .\start.ps1            # later: get new messages
#>
param([switch]$Link)
$ErrorActionPreference = "Stop"

$uv = (Get-Command uv -ErrorAction SilentlyContinue | Select-Object -First 1).Source
if (-not $uv) { $uv = Join-Path $HOME ".local\bin\uv.exe" }

if (Get-Process whatsapp-bridge -ErrorAction SilentlyContinue) {
    if ($Link) { throw "The bridge is already running. Stop it with Ctrl+C in its window first." }
    Write-Host "The bridge is already running."
} else {
    $bridge = "-NoExit -ExecutionPolicy Bypass -File `"$PSScriptRoot\bridge\run-bridge.ps1`""
    if ($Link) { $bridge += " -FullHistoryPair" }
    Start-Process powershell -ArgumentList $bridge
    if ($Link) {
        Write-Host ""
        Write-Host "A second window opens with a QR code. On your phone:"
        Write-Host "  WhatsApp > Settings > Linked devices > Link a device, and scan it."
        Write-Host "Never send a photo of the code to anyone. Keep WhatsApp open on the phone."
        Write-Host "If the code runs out, close that window, stop this with Ctrl+C, and run it again."
        Read-Host "Press Enter here when the messages in that window stop scrolling (up to half an hour)" | Out-Null
    } else {
        Write-Host "Waiting for new messages ..."
        Start-Sleep -Seconds 30
    }
}
& $uv --quiet --directory $PSScriptRoot run --no-dev whatsapp-agent run
if ($LASTEXITCODE -ne 0) { throw "The chats could not be copied. Is the phone linked?" }
& $uv --quiet --directory $PSScriptRoot run --no-dev whatsapp-agent doctor
if ($LASTEXITCODE -ne 0) { throw "A check failed. Do not use it until doctor shows no FAIL." }
Write-Host ""
Write-Host "Ready. Tell your AI: Clean up my WhatsApp."
Write-Host "Close the bridge window when you do not need new messages."
