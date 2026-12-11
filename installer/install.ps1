#Requires -Version 5.1
<#
.SYNOPSIS
  Install Squad Chatter into XI Forever Offline (Ashita v4).
.DESCRIPTION
  Finds the Forever install, refuses to copy while the game or the bridge is running,
  backs up an existing addon, preserves your sheets and story, and checks Python and Ollama.
#>
param(
    [string]$InstallRoot,
    [string]$AddonsDir,
    [switch]$AssumeYes
)

$ErrorActionPreference = 'Stop'
if (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
    $PSNativeCommandUseErrorActionPreference = $false
}
. (Join-Path $PSScriptRoot 'Common.ps1')

$Always = @(
    'squadchatter.lua',
    'squadchatter_bridge.py',
    'sc_engine.py',
    'ls_engine.py',
    'talekeeper.py',
    'forever_sync.py',
    'packs.py',
    'start_bridge.bat',
    'squadchatter.ico',
    'squadchatter.png'
)

function Get-SourceRoot {
    $root = Split-Path -Parent $PSScriptRoot
    $src = Join-Path $root 'squadchatter'
    if (-not (Test-Path -LiteralPath (Join-Path $src 'squadchatter.lua'))) {
        throw "Could not find the squadchatter folder next to the installer ($src)."
    }
    return $src
}

function Copy-TreeMissing {
    param([string]$From, [string]$To)
    if (-not (Test-Path -LiteralPath $From)) { return }
    Get-ChildItem -LiteralPath $From -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($From.Length).TrimStart('\', '/')
        $target = Join-Path $To $rel
        if (-not (Test-Path -LiteralPath $target)) {
            $dir = Split-Path -Parent $target
            if (-not (Test-Path -LiteralPath $dir)) {
                New-Item -ItemType Directory -Force -Path $dir | Out-Null
            }
            Copy-Item -LiteralPath $_.FullName -Destination $target
        }
    }
}

function Install-Files {
    param([string]$Src, [string]$Dest)
    $existed = Test-Path -LiteralPath (Join-Path $Dest 'config.json')
    if ($existed) {
        $stamp = Get-Stamp
        $backup = Join-Path (Split-Path -Parent $Dest) ("squadchatter-backup-" + $stamp)
        Write-Step ("Backing up the current addon to {0}" -f $backup)
        Copy-Item -LiteralPath $Dest -Destination $backup -Recurse -Force
    } else {
        Write-Step ("Installing a new copy into {0}" -f $Dest)
        New-Item -ItemType Directory -Force -Path $Dest | Out-Null
    }

    foreach ($name in $Always) {
        $from = Join-Path $Src $name
        if (Test-Path -LiteralPath $from) {
            Copy-Item -LiteralPath $from -Destination (Join-Path $Dest $name) -Force
        }
    }
    $dataDest = Join-Path $Dest 'data'
    New-Item -ItemType Directory -Force -Path $dataDest | Out-Null
    Get-ChildItem -LiteralPath (Join-Path $Src 'data') -File | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $dataDest $_.Name) -Force
    }
    Copy-TreeMissing $Src $Dest

    if ($existed) {
        $shipped = Read-JsonFile (Join-Path $Src 'config.json')
        $userPath = Join-Path $Dest 'config.json'
        try {
            $user = Read-JsonFile $userPath
            Merge-Missing $user $shipped
            Write-JsonFile $userPath $user
            Write-Ok 'Merged config.json (your values kept, new keys added).'
        } catch {
            $aside = $userPath + '.new'
            Copy-Item -LiteralPath (Join-Path $Src 'config.json') -Destination $aside -Force
            Write-Warn ("Could not merge config.json ({0}). Left yours in place and wrote the new file as config.json.new." -f $_.Exception.Message)
        }
        Write-Ok 'Kept squad\*.json, story\, and linkshell\members. Updated the addon code and data tables.'
    } else {
        Write-Ok 'Copied the addon.'
    }
}

function Install-Autoload {
    param([string]$Root)
    $scripts = Join-Path (Join-Path $Root 'Ashita') 'scripts'
    New-Item -ItemType Directory -Force -Path $scripts | Out-Null
    $file = Join-Path $scripts 'xiforever.txt'
    $line = '/addon load squadchatter'
    if (Test-Path -LiteralPath $file) {
        $raw = [System.IO.File]::ReadAllText($file)
        if ($raw -match '(?im)^\s*/addon\s+load\s+squadchatter\s*$') {
            Write-Ok 'Ashita\scripts\xiforever.txt already loads squadchatter.'
            return
        }
        $bak = Backup-File $file
        Write-Ok ("Backed up the startup script to {0}" -f $bak)
        if ($raw.Length -gt 0 -and -not $raw.EndsWith("`n")) { $raw += "`r`n" }
        $raw += $line + "`r`n"
        $utf8 = New-Object System.Text.UTF8Encoding $false
        [System.IO.File]::WriteAllText($file, $raw, $utf8)
    } else {
        $utf8 = New-Object System.Text.UTF8Encoding $false
        [System.IO.File]::WriteAllText($file, ($line + "`r`n"), $utf8)
    }
    Write-Ok ("Added '{0}' to {1}" -f $line, $file)
}

function Install-Shortcut {
    param([string]$Dest)
    $desktop = [Environment]::GetFolderPath('Desktop')
    if ([string]::IsNullOrWhiteSpace($desktop)) {
        Write-Warn 'Could not find the desktop folder. Skip the shortcut and use start_bridge.bat.'
        return
    }
    $lnk = Join-Path $desktop 'SquadChatter Bridge.lnk'
    $w = New-Object -ComObject WScript.Shell
    $s = $w.CreateShortcut($lnk)
    $s.TargetPath = Join-Path $Dest 'start_bridge.bat'
    $s.WorkingDirectory = $Dest
    $s.Description = 'Start the Squad Chatter bridge (leave this window open while you play)'
    $ico = Join-Path $Dest 'squadchatter.ico'
    if (Test-Path -LiteralPath $ico) { $s.IconLocation = ($ico + ',0') }
    $s.Save()
    Write-Ok ("Desktop shortcut: {0}" -f $lnk)
    $null = Start-Process -FilePath 'ie4uinit.exe' -ArgumentList '-show' -WindowStyle Hidden -ErrorAction SilentlyContinue
}

function Find-Python {
    $candidates = @(
        @{ Exe = 'py'; Prefix = @('-3') },
        @{ Exe = 'python'; Prefix = @() },
        @{ Exe = 'python3'; Prefix = @() }
    )
    foreach ($c in $candidates) {
        $cmd = Get-Command $c.Exe -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        $args = @($c.Prefix) + @('-c', 'import sys; print("%d.%d" % sys.version_info[:2])')
        $out = & $c.Exe @args 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $out) { continue }
        $parts = ("$out").Trim().Split('.')
        if ($parts.Count -lt 2) { continue }
        $maj = 0; $min = 0
        [void][int]::TryParse($parts[0], [ref]$maj)
        [void][int]::TryParse($parts[1], [ref]$min)
        if ($maj -gt 3 -or ($maj -eq 3 -and $min -ge 8)) {
            return @{ Exe = $c.Exe; Prefix = $c.Prefix; Version = ("$out").Trim() }
        }
    }
    return $null
}

function Ensure-Python {
    param([bool]$Yes)
    $py = Find-Python
    if ($py) {
        Write-Ok ("Python {0} ({1})" -f $py.Version, $py.Exe)
        return
    }
    Write-Warn 'Python 3.8 or newer was not found. The bridge needs it. Scenes still install.'
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if (-not $winget) {
        Write-Warn 'winget is not available. Install Python from https://www.python.org/downloads/ and tick "Add python.exe to PATH".'
        return
    }
    if (-not (Test-Yes 'Install Python 3.12 with winget now?' $Yes)) { return }
    & winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements
    Refresh-Path
    $py = Find-Python
    if ($py) { Write-Ok ("Python {0} is ready." -f $py.Version) }
    else { Write-Warn 'Python installed, but this window does not see it yet. Open a new window, or log off and back on, then run start_bridge.bat.' }
}

function Ensure-Ollama {
    param([bool]$Yes, [string]$Model)
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if (-not $cmd) {
        $local = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
        if (Test-Path -LiteralPath $local) { $cmd = Get-Item -LiteralPath $local }
    }
    if (-not $cmd) {
        Write-Warn 'Ollama was not found. Script mode works without it. AI lines need it.'
        $winget = Get-Command winget -ErrorAction SilentlyContinue
        if (-not $winget) {
            Write-Warn 'winget is not available. Install Ollama from https://ollama.com/download'
            return
        }
        if (-not (Test-Yes 'Install Ollama with winget now?' $Yes)) { return }
        & winget install --id Ollama.Ollama -e --accept-package-agreements --accept-source-agreements
        Refresh-Path
        $cmd = Get-Command ollama -ErrorAction SilentlyContinue
        if (-not $cmd) {
            $local = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
            if (Test-Path -LiteralPath $local) { $cmd = Get-Item -LiteralPath $local }
        }
        if (-not $cmd) {
            Write-Warn 'Ollama installed, but this window does not see it yet. Start Ollama from the Start menu, then run: ollama pull llama3.2:3b'
            return
        }
    }
    $exe = if ($cmd -is [System.IO.FileInfo]) { $cmd.FullName } else { $cmd.Source }
    Write-Ok ("Ollama: {0}" -f $exe)
    $list = & $exe list 2>&1 | Out-String
    if ($list -match [regex]::Escape($Model)) {
        Write-Ok ("Model {0} is already installed." -f $Model)
        return
    }
    Write-Step ("Pulling {0}. This can take a few minutes the first time." -f $Model)
    & $exe pull $Model
    if ($LASTEXITCODE -eq 0) { Write-Ok ("Pulled {0}." -f $Model) }
    else { Write-Warn ("Could not pull {0}. When Ollama is running, run: ollama pull {0}" -f $Model) }
}

function Show-Next {
    param([string]$Dest)
    Write-Host ''
    Write-Step 'What to do next'
    Write-Host '  1. Double-click the desktop shortcut "SquadChatter Bridge" (or start_bridge.bat). Leave that window open.'
    Write-Host '  2. Start XI Forever and log in. The addon loads from Ashita\scripts\xiforever.txt.'
    Write-Host '     If it does not, type:  /addon load squadchatter'
    Write-Host '  3. Summon a squad mate, then try:  /sc say hello everyone'
    Write-Host '  4. /sc status should answer. "No answer from the bridge" means the window is closed.'
    Write-Host ("  Addon folder: {0}" -f $Dest)
    Write-Host ''
}

function Main {
    Write-Step 'Squad Chatter installer'
    Assert-GameClosed
    $src = Get-SourceRoot

    $root = $null
    if ($AddonsDir) {
        if (-not (Test-Path -LiteralPath $AddonsDir)) { throw "Addons folder does not exist: $AddonsDir" }
        $addons = (Resolve-Path -LiteralPath $AddonsDir).Path
        $root = Split-Path -Parent (Split-Path -Parent $addons)
    } else {
        $root = Find-ForeverRoot $InstallRoot
        if (-not $root) {
            if ($AssumeYes) { throw 'XI Forever was not found. Re-run and pass -InstallRoot "C:\path\to\XI Forever Offline".' }
            Write-Warn 'Could not find XI Forever Offline automatically.'
            $picked = Select-ForeverFolder
            if (-not $picked) { throw 'No folder selected. Install cancelled.' }
            if (-not (Test-ForeverRoot $picked)) {
                throw "That folder does not look like XI Forever (no Ashita or server directory): $picked"
            }
            $root = (Resolve-Path -LiteralPath $picked).Path
        }
        Write-Ok ("XI Forever: {0}" -f $root)
        $addons = Find-AddonsDir $root
        if (-not $addons) { throw "Found $root but not an Ashita\addons folder." }
    }
    $dest = Join-Path $addons 'squadchatter'
    Write-Ok ("Addons: {0}" -f $addons)

    Install-Files $src $dest
    if ($root) { Install-Autoload $root }
    Install-Shortcut $dest

    $model = 'llama3.2:3b'
    try {
        $cfg = Read-JsonFile (Join-Path $dest 'config.json')
        if ($cfg.ContainsKey('ollama') -and $cfg['ollama'].ContainsKey('model') -and $cfg['ollama']['model']) {
            $model = [string]$cfg['ollama']['model']
        }
    } catch { }

    Ensure-Python ([bool]$AssumeYes)
    Ensure-Ollama ([bool]$AssumeYes) $model
    Show-Next $dest
}

if ($MyInvocation.InvocationName -ne '.') {
    try {
        Main
        exit 0
    } catch {
        Write-Bad $_.Exception.Message
        exit 1
    }
}
