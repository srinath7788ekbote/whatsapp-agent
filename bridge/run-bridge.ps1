<#
.SYNOPSIS
  Runs the hardened, read-only WhatsApp bridge with safe settings.

.DESCRIPTION
  The bridge keeps its state (session credentials, messages) in store\ under the
  folder it runs from. By default that is %LOCALAPPDATA%\whatsapp-agent\bridge,
  which is where whatsapp-agent looks for it, outside OneDrive.
  Stop the bridge with Ctrl+C after a sync.

.EXAMPLE
  .\bridge\run-bridge.ps1
.EXAMPLE
  .\bridge\run-bridge.ps1 -FullHistoryPair     # first pairing only
.EXAMPLE
  .\bridge\run-bridge.ps1 -AllowDelete         # only while deleting approved chats
#>
param(
    # Default: whatsapp-bridge.exe next to this script.
    [string]$BridgeExe = "",
    [string]$RuntimeDir = (Join-Path $env:LOCALAPPDATA "whatsapp-agent\bridge"),
    [string]$DeviceName = "WhatsApp agent (read-only)",
    [switch]$FullHistoryPair,
    [switch]$AllowDelete,
    # Chats the owner named, comma separated, that may be a saved contact or a group. This run only.
    [string]$DeleteExceptions = ""
)
$ErrorActionPreference = "Stop"

if (-not $BridgeExe) {
    $BridgeExe = Join-Path $PSScriptRoot "whatsapp-bridge.exe"
}

if (-not (Test-Path -LiteralPath $BridgeExe -PathType Leaf)) {
    throw "Bridge binary not found: $BridgeExe. Run install.ps1, or build it (README, For developers)."
}
if ($RuntimeDir -match "OneDrive") { throw "RuntimeDir is inside OneDrive. Pick a folder outside it." }
New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null

# Belt and braces: the patched build already defaults these off.
$env:WEBHOOK_ENABLED = "false"
$env:WHATSAPP_AUTO_DOWNLOAD_MEDIA = "false"
$env:FORWARD_SELF = "false"
# Opens the one delete route. Always set, so a value left in the shell cannot open it.
$env:WHATSAPP_ALLOW_DELETE = if ($AllowDelete) { "true" } else { "false" }
$env:WHATSAPP_DELETE_EXCEPTIONS = if ($AllowDelete) { $DeleteExceptions } else { "" }
# Label shown under WhatsApp > Linked devices. Applies at pairing only.
$env:WHATSAPP_DEVICE_NAME = $DeviceName

$bridgeArgs = @()
if ($FullHistoryPair) { $bridgeArgs += "--full-history-pair" }

Write-Host "Runtime dir: $RuntimeDir (store\ holds session credentials and messages)"
Write-Host "Webhooks off, media download off. Ctrl+C to stop."
if ($AllowDelete) { Write-Warning "Chat deletion is ON. Restart without -AllowDelete when done." }
Push-Location -LiteralPath $RuntimeDir
try { & $BridgeExe @bridgeArgs } finally { Pop-Location }
