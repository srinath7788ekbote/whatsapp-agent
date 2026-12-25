<#
.SYNOPSIS
  Builds dist\whatsapp-agent-setup.zip, the package that install.ps1 downloads. Needs Go and gcc on PATH.

.DESCRIPTION
  Takes only listed files, so tests, notes and personal data stay out, and stops if a word from
  -Forbidden (your name, number, places) is found in any file.
#>
param(
    [string]$BridgeSource = (Join-Path $PSScriptRoot "..\bridge\source"),
    [string[]]$Forbidden = @($env:USERNAME)
)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$dist = Join-Path $root "dist"
$out = Join-Path $dist "whatsapp-agent-setup"
if (Test-Path -LiteralPath $out) { Remove-Item -LiteralPath $out -Recurse -Force }
New-Item -ItemType Directory -Force -Path "$out\src\whatsapp_agent", "$out\bridge\source" | Out-Null

Copy-Item "$root\src\whatsapp_agent\*" "$out\src\whatsapp_agent" -Include *.py, *.md, *.txt
Copy-Item "$root\pyproject.toml", "$root\uv.lock", "$root\README.md", "$root\LICENSE", "$root\install.ps1", "$root\start.ps1", "$root\AGENTS.md" $out
Copy-Item "$root\AGENTS.md" "$out\CLAUDE.md"
Copy-Item "$root\bridge\run-bridge.ps1", "$root\bridge\send-message.ps1", "$root\bridge\readonly-hardening.patch" "$out\bridge"
Copy-Item "$BridgeSource\*" "$out\bridge\source" -Include *.go, go.mod, go.sum
Copy-Item "$root\bridge\LICENSE" "$out\bridge\LICENSE"

$env:CGO_ENABLED = "1"
Push-Location $BridgeSource
try { go build -trimpath -ldflags "-s -w" -o "$out\bridge\whatsapp-bridge.exe" . } finally { Pop-Location }
if ($LASTEXITCODE -ne 0) { throw "go build failed" }

$latin = [Text.Encoding]::GetEncoding(28591)
foreach ($file in Get-ChildItem $out -Recurse -File) {
    $text = $latin.GetString([IO.File]::ReadAllBytes($file.FullName))
    foreach ($word in $Forbidden) {
        if ($text.IndexOf($word, [StringComparison]::OrdinalIgnoreCase) -ge 0) { throw "'$word' found in $($file.FullName)" }
    }
}
$zip = "$out.zip"
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
Compress-Archive -Path "$out\*" -DestinationPath $zip
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash
Set-Content -LiteralPath "$zip.sha256" -Value "$hash  whatsapp-agent-setup.zip" -Encoding ascii
Write-Output $zip
Write-Output "SHA256 $hash"
