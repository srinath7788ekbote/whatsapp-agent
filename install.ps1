<#
.SYNOPSIS
  Installs or updates whatsapp-agent for the current Windows user.

.DESCRIPTION
  One line, from any PowerShell window:

    irm https://raw.githubusercontent.com/srinath7788ekbote/whatsapp-agent/main/install.ps1 | iex

  It shows the rules and the risks first and installs only after a yes. It needs no administrator
  rights. Run from the unzipped setup package, it installs that package and downloads no other.

  An AI or a script cannot answer the question. There it shows the rules and stops. After the user
  has agreed, set $env:WHATSAPP_AGENT_ACCEPT = 'yes' and run it again.
#>
param([switch]$Accept)

function Install-WhatsAppAgent {
    param([switch]$Accept, [string]$PackageDir)
    $ErrorActionPreference = "Stop"
    $ProgressPreference = "SilentlyContinue"
    $repo = "srinath7788ekbote/whatsapp-agent"
    $target = if ($env:WHATSAPP_AGENT_DIR) { $env:WHATSAPP_AGENT_DIR } else { Join-Path $HOME "whatsapp-agent" }
    $target = [IO.Path]::GetFullPath($target).TrimEnd("\")
    $accepted = $Accept -or $env:WHATSAPP_AGENT_ACCEPT -eq "yes"
    $canAsk = -not [Console]::IsInputRedirected -and
        -not ([Environment]::GetCommandLineArgs() -match "^-noni")

    if ($env:OS -ne "Windows_NT" -or -not [Environment]::Is64BitOperatingSystem) {
        throw "whatsapp-agent needs 64-bit Windows 10 or 11."
    }
    if ("$target $env:LOCALAPPDATA" -match "OneDrive") {
        throw "The install or data folder is inside OneDrive, which would upload it. Set `$env:WHATSAPP_AGENT_DIR to another folder."
    }

    $temp = Join-Path ([IO.Path]::GetTempPath()) ("whatsapp-agent-" + [guid]::NewGuid().ToString("N"))
    try {
        if (-not $PackageDir) {
            Write-Host "Downloading the latest release of $repo ..."
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
            New-Item -ItemType Directory -Path $temp | Out-Null
            $zip = Join-Path $temp "whatsapp-agent-setup.zip"
            $url = "https://github.com/$repo/releases/latest/download/whatsapp-agent-setup.zip"
            Invoke-WebRequest $url -OutFile $zip -UseBasicParsing
            Invoke-WebRequest "$url.sha256" -OutFile "$zip.sha256" -UseBasicParsing
            $want = (Get-Content "$zip.sha256" -Raw).Trim().Split(" ")[0]
            if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $want) { throw "The download is damaged. Try again." }
            $PackageDir = Join-Path $temp "package"
            Expand-Archive -LiteralPath $zip -DestinationPath $PackageDir
        }

        Get-Content -LiteralPath (Join-Path $PackageDir "src\whatsapp_agent\cleanup_banner.txt") | Write-Output
        Write-Output ""
        Write-Output "This installs the program in $target, and uv (a Python installer from astral.sh) if it is missing."

        if (-not $accepted) {
            if (-not $canAsk) {
                Write-Output ""
                Write-Output "NOTHING IS INSTALLED YET. Show the text above to the user and wait for a clear yes."
                Write-Output "Then set `$env:WHATSAPP_AGENT_ACCEPT = 'yes' and run the same command again."
                return
            }
            if ((Read-Host "Do you accept the rules and the risk? Type yes to install") -notmatch "^\s*y(es)?\s*$") {
                Write-Output "Nothing was installed."
                return
            }
        }

        if (Test-Path -LiteralPath (Join-Path $target ".git")) {
            throw "$target is a git clone. Use git there, or set `$env:WHATSAPP_AGENT_DIR to another folder."
        }
        if ((Test-Path -LiteralPath $target) -and (Get-ChildItem -LiteralPath $target -Force) -and
            -not (Test-Path -LiteralPath (Join-Path $target "src\whatsapp_agent"))) {
            throw "$target exists and holds something else. Set `$env:WHATSAPP_AGENT_DIR to another folder."
        }
        $running = Get-Process whatsapp-bridge -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -and $_.Path.StartsWith("$target\", [StringComparison]::OrdinalIgnoreCase) }
        if ($running) { throw "whatsapp-agent is running. Stop it with Ctrl+C in its window, then install again." }

        $uv = (Get-Command uv -ErrorAction SilentlyContinue | Select-Object -First 1).Source
        $uvHome = Join-Path $HOME ".local\bin\uv.exe"
        if (-not $uv -and (Test-Path -LiteralPath $uvHome)) { $uv = $uvHome }
        if (-not $uv) {
            Write-Output "Installing uv ..."
            powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex" | Out-Host
            if (-not (Test-Path -LiteralPath $uvHome)) { throw "uv could not be installed. See https://docs.astral.sh/uv/ and try again." }
            $uv = $uvHome
        }

        Write-Output "Installing to $target ..."
        New-Item -ItemType Directory -Force -Path $target | Out-Null
        Get-ChildItem -LiteralPath $PackageDir | Copy-Item -Destination $target -Recurse -Force
        # Windows marks downloaded files as blocked. This covers only the files of this package.
        Get-ChildItem -LiteralPath $target -Recurse -File -Include *.ps1, *.exe | Unblock-File

        # Windows PowerShell can turn a program's progress text into errors under "Stop".
        $ErrorActionPreference = "Continue"
        & $uv --quiet --directory $target sync --no-dev | Out-Host
        if ($LASTEXITCODE -ne 0) { throw "uv could not download the packages. Check the internet connection." }
        if (-not (Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA "whatsapp-agent\config.toml"))) {
            & $uv --quiet --directory $target run --no-dev whatsapp-agent init-config | Out-Host
            if ($LASTEXITCODE -ne 0) { throw "The settings file could not be written." }
        }
        $ErrorActionPreference = "Stop"

        Write-Output ""
        Write-Output "INSTALLED."
        if ($canAsk -and $env:WHATSAPP_AGENT_ACCEPT -ne "yes") {
            if ((Read-Host "Connect it to Claude on this computer? This adds it to Claude's settings [Y/n]") -notmatch "^\s*n") {
                & $uv --quiet --directory $target run --no-dev whatsapp-agent connect | Out-Host
            }
            if ((Read-Host "Link your phone now? You need it in your hand to scan a QR code [Y/n]") -notmatch "^\s*n") {
                powershell -NoProfile -ExecutionPolicy Bypass -File "$target\start.ps1" -Link
                return
            }
        }
        $start = "powershell -ExecutionPolicy Bypass -File `"$target\start.ps1`""
        Write-Output "What is left, if you have not done it before:"
        Write-Output "  1. Connect Claude:   & `"$uv`" --directory `"$target`" run --no-dev whatsapp-agent connect"
        Write-Output "  2. Link your phone:  $start -Link"
        Write-Output "  3. Tell your AI:     Clean up my WhatsApp."
        Write-Output "Later, to get new messages:  $start"
    } finally {
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Recurse -Force }
    }
}

$package = ""
if ($PSScriptRoot -and (Test-Path -LiteralPath (Join-Path $PSScriptRoot "bridge\whatsapp-bridge.exe"))) {
    $package = $PSScriptRoot
}
Install-WhatsAppAgent -Accept:([bool]$Accept) -PackageDir $package
