<#
.SYNOPSIS
  Sends one approved text to one saved contact, then puts the read-only bridge back.

.DESCRIPTION
  Without -Yes it only shows the name and the text. With -Yes it stops the running bridge, starts it once with
  -SendApproved, and starts the read-only bridge again with its scheduled task, if there is one.
  Use -Yes only when the owner said yes to this person and this exact text.

.EXAMPLE
  .\bridge\send-message.ps1 -Chat 1a2b3c4d -Text "hi"
.EXAMPLE
  .\bridge\send-message.ps1 -Chat 1a2b3c4d -Text "hi" -Yes
#>
param(
    [Parameter(Mandatory)][ValidatePattern("^[0-9a-f]{8}$")][string]$Chat,
    [Parameter(Mandatory)][string]$Text,
    [switch]$Yes,
    [string]$Task = "whatsapp-agent bridge"
)
$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$OutputEncoding = New-Object Text.UTF8Encoding $false
[Console]::OutputEncoding = $OutputEncoding
$root = Split-Path $PSScriptRoot
$approval = Join-Path $env:LOCALAPPDATA "whatsapp-agent\send-approved.json"

$cli = @("--directory", $root, "run", "--no-sync", "whatsapp-agent", "cleanup", "send", "--chat", $Chat)
if ($Yes) { $cli += "--yes" }
$Text | uv @cli   # through the pipe, so quotes and emoji stay as they are
if ($LASTEXITCODE -ne 0) { throw "Not sent." }
if (-not $Yes) { return }

$done = $false
try {
    Get-Process whatsapp-bridge -ErrorAction SilentlyContinue | Stop-Process -Force
    Start-Sleep 2
    & (Join-Path $PSScriptRoot "run-bridge.ps1") -SendApproved | ForEach-Object {
        if ($_ -match "SEND (DONE|FAILED).*") { $Matches[0]; $done = $_ -match "SEND DONE" }
    }
} finally {
    if (Test-Path -LiteralPath $approval) { Remove-Item -LiteralPath $approval -Force }
    if (Get-ScheduledTask $Task -ErrorAction SilentlyContinue) { Start-ScheduledTask $Task }
    else { Write-Warning "Start the read-only bridge again with run-bridge.ps1." }
}
if (-not $done) { throw "No confirmation. Check the phone before you try again." }
