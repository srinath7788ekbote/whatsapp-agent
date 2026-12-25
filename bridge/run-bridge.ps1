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
.EXAMPLE
  .\bridge\run-bridge.ps1 -ListAction add -ListName "Orders" -ListChat "<chat id>"   # trial: one chat, one list
#>
param(
    # Default: whatsapp-bridge.exe next to this script.
    [string]$BridgeExe = "",
    [string]$RuntimeDir = (Join-Path $env:LOCALAPPDATA "whatsapp-agent\bridge"),
    [string]$DeviceName = "WhatsApp agent (read-only)",
    [switch]$FullHistoryPair,
    [switch]$AllowDelete,
    # Chats the owner named, comma separated, that may be a saved contact or a group. This run only.
    [string]$DeleteExceptions = "",
    # Trial, once, right after connecting. create: make a list with one chat in it. add, remove: one chat.
    # delete: the list only, its chats stay. show: only looks.
    # fill: every chat in the plan that `whatsapp-agent cleanup lists` wrote. Only after a yes to that plan.
    [ValidateSet("", "create", "add", "remove", "delete", "fill", "show")][string]$ListAction = "",
    [string]$ListName = "",
    [string]$ListChat = "",
    [string]$ListPlan = (Join-Path $env:LOCALAPPDATA "whatsapp-agent\chat-lists-plan.json"),
    # Keep the lists up to date with the plan that `whatsapp-agent cleanup lists-watch` writes.
    [switch]$ListAuto,
    # Send the one message that `whatsapp-agent cleanup send --yes` approved, then stop. Use send-message.ps1.
    [switch]$SendApproved
)
$ErrorActionPreference = "Stop"

if ($ListAuto -and ($ListAction -or $AllowDelete)) { throw "Use -ListAuto without -ListAction and -AllowDelete." }

if ($SendApproved -and ($ListAction -or $ListAuto -or $AllowDelete -or $FullHistoryPair)) { throw "Use -SendApproved alone." }
if ($ListAction -and $AllowDelete) { throw "Use -ListAction and -AllowDelete in separate runs." }
if ($ListAction -in "create", "add", "remove" -and -not ($ListName -and $ListChat)) { throw "-ListAction $ListAction needs -ListName and -ListChat." }
if ($ListAction -eq "delete" -and -not $ListName) { throw "-ListAction delete needs -ListName." }
if ($ListAction -eq "fill" -and -not (Test-Path -LiteralPath $ListPlan -PathType Leaf)) { throw "Plan not found: $ListPlan" }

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
# Always set, for the same reason. Empty means no list change.
$env:WHATSAPP_LIST_ACTION = $ListAction
$env:WHATSAPP_LIST_NAME = $ListName
$env:WHATSAPP_LIST_CHAT = $ListChat
$env:WHATSAPP_LIST_PLAN = if ($ListAction -eq "fill") { $ListPlan } elseif ($ListAuto) { Join-Path $env:LOCALAPPDATA "whatsapp-agent\chat-lists-auto.json" } else { "" }
$env:WHATSAPP_LIST_AUTO = if ($ListAuto) { "true" } else { "false" }
# Always set, for the same reason. Empty means that nothing is sent.
$env:WHATSAPP_SEND_FILE = if ($SendApproved) { Join-Path $env:LOCALAPPDATA "whatsapp-agent\send-approved.json" } else { "" }
# Label shown under WhatsApp > Linked devices. Applies at pairing only.
$env:WHATSAPP_DEVICE_NAME = $DeviceName

$bridgeArgs = @()
if ($FullHistoryPair) { $bridgeArgs += "--full-history-pair" }

Write-Host "Runtime dir: $RuntimeDir (store\ holds session credentials and messages)"
Write-Host "Webhooks off, media download off. Ctrl+C to stop."
if ($AllowDelete) { Write-Warning "Chat deletion is ON. Restart without -AllowDelete when done." }
if ($SendApproved) { Write-Warning "Sends one approved message, then stops." }
if ($ListAction) { Write-Warning "One list change: $ListAction, list '$ListName'. Look for LIST CHANGE or LIST FILL below." }
Push-Location -LiteralPath $RuntimeDir
try { & $BridgeExe @bridgeArgs } finally { Pop-Location }
