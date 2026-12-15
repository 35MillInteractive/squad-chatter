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
    'app_status.py',
    'SquadChatter.exe',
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
    $comment = '# SquadChatter (local squad dialogue bridge)'
    $line = '/addon load squadchatter'
    $utf8 = New-Object System.Text.UTF8Encoding $false
    if (-not (Test-Path -LiteralPath $file)) {
        [System.IO.File]::WriteAllText($file, ($comment + "`r`n" + $line + "`r`n"), $utf8)
        Write-Ok ("Added '{0}' to {1}" -f $line, $file)
        return
    }
    $raw = [System.IO.File]::ReadAllText($file)
    $hasLoad = $raw -match '(?im)^\s*/addon\s+load\s+squadchatter\s*$'
    $hasComment = $raw -match '(?im)^\s*#\s*SquadChatter\s+\(local squad dialogue bridge\)\s*$'
    if ($hasLoad -and $hasComment) {
        Write-Ok 'Ashita\scripts\xiforever.txt already loads squadchatter.'
        return
    }
    $bak = Backup-File $file
    Write-Ok ("Backed up the startup script to {0}" -f $bak)
    $nl = if ($raw -match "`r`n") { "`r`n" } else { "`n" }
    if (-not $hasLoad) {
        if ($raw.Length -gt 0 -and -not $raw.EndsWith("`n")) { $raw += $nl }
        if (-not $hasComment) { $raw += $comment + $nl }
        $raw += $line + $nl
    } else {
        # Put the comment on the line above the load command. Split on CR LF so a trailing CR is not left on the load line.
        $parts = [regex]::Split($raw, "\r\n|\n")
        $list = New-Object System.Collections.Generic.List[string]
        $done = $false
        foreach ($part in $parts) {
            if (-not $done -and $part -match '^\s*/addon\s+load\s+squadchatter\s*$') {
                [void]$list.Add($comment)
                $done = $true
            }
            [void]$list.Add($part)
        }
        $raw = [string]::Join($nl, $list.ToArray())
    }
    [System.IO.File]::WriteAllText($file, $raw, $utf8)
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
    # 4.1: the shortcut opens Squad Chatter (the app that runs the bridge) when it is there; start_bridge.bat otherwise.
    $app = Join-Path $Dest 'SquadChatter.exe'
    if (Test-Path -LiteralPath $app) {
        $s.TargetPath = $app
        $s.Description = 'Open Squad Chatter: it starts the bridge and shows what your squad says'
    } else {
        $s.TargetPath = Join-Path $Dest 'start_bridge.bat'
        $s.Description = 'Start the Squad Chatter bridge (leave this window open while you play)'
    }
    $s.WorkingDirectory = $Dest
    $ico = Join-Path $Dest 'squadchatter.ico'
    if (Test-Path -LiteralPath $ico) { $s.IconLocation = ($ico + ',0') }
    $s.Save()
    Write-Ok ("Desktop shortcut: {0}" -f $lnk)
    $null = Start-Process -FilePath 'ie4uinit.exe' -ArgumentList '-show' -WindowStyle Hidden -ErrorAction SilentlyContinue
}

function Invoke-Native {
    # Run a program with each argument as its own argv element. Do not put quotes inside an argument:
    # Windows PowerShell 5.1 strips them when it builds the native command line, which turned
    # `py -3 -c "import sys; print(...)"` into a Python SyntaxError and aborted the installer.
    param([string]$Exe, [string[]]$ArgumentList)
    $prev = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $code = 1
    $text = ''
    try {
        $lines = @(& $Exe @ArgumentList 2>&1 | ForEach-Object { "$_" })
        $code = $LASTEXITCODE
        if ($null -eq $code) { $code = 0 }
        $text = ($lines -join "`n").Trim()
    } catch {
        $text = $_.Exception.Message
        $code = 1
    } finally {
        $ErrorActionPreference = $prev
    }
    return @{ Code = [int]$code; Text = $text }
}

function Find-Python {
    # `--version` prints "Python 3.14.7". No -c script, so no embedded quotes.
    $candidates = @(
        @{ Name = 'py'; Prefix = @('-3') },
        @{ Name = 'python'; Prefix = @() },
        @{ Name = 'python3'; Prefix = @() }
    )
    foreach ($c in $candidates) {
        $found = Get-Command $c.Name -ErrorAction SilentlyContinue
        if (-not $found) { continue }
        $exe = [string]$found.Source
        if ([string]::IsNullOrWhiteSpace($exe)) { $exe = $c.Name }
        $result = Invoke-Native -Exe $exe -ArgumentList (@($c.Prefix) + @('--version'))
        if ($result.Text -match 'Python\s+(\d+)\.(\d+)(?:\.(\d+))?') {
            $maj = [int]$Matches[1]
            $min = [int]$Matches[2]
            if ($maj -gt 3 -or ($maj -eq 3 -and $min -ge 8)) {
                $ver = if ($Matches[3]) { '{0}.{1}.{2}' -f $maj, $min, $Matches[3] } else { '{0}.{1}' -f $maj, $min }
                return @{ Exe = $exe; Prefix = $c.Prefix; Version = $ver }
            }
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
    $wg = [string]$winget.Source
    if ([string]::IsNullOrWhiteSpace($wg)) { $wg = 'winget' }
    $installed = Invoke-Native -Exe $wg -ArgumentList @('install', '--id', 'Python.Python.3.12', '-e', '--accept-package-agreements', '--accept-source-agreements')
    if ($installed.Code -ne 0) {
        Write-Warn ("winget did not install Python (exit {0}). Install it from https://www.python.org/downloads/ and tick Add python.exe to PATH." -f $installed.Code)
    }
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
        $wg = [string]$winget.Source
        if ([string]::IsNullOrWhiteSpace($wg)) { $wg = 'winget' }
        $installed = Invoke-Native -Exe $wg -ArgumentList @('install', '--id', 'Ollama.Ollama', '-e', '--accept-package-agreements', '--accept-source-agreements')
        if ($installed.Code -ne 0) {
            Write-Warn ("winget did not install Ollama (exit {0}). Install it from https://ollama.com/download" -f $installed.Code)
        }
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
    $exe = if ($cmd -is [System.IO.FileInfo]) { $cmd.FullName } else { [string]$cmd.Source }
    if ([string]::IsNullOrWhiteSpace($exe)) { $exe = 'ollama' }
    Write-Ok ("Ollama: {0}" -f $exe)
    $list = Invoke-Native -Exe $exe -ArgumentList @('list')
    if ($list.Text -match [regex]::Escape($Model)) {
        Write-Ok ("Model {0} is already installed." -f $Model)
        return
    }
    Write-Step ("Pulling {0}. This can take a few minutes the first time." -f $Model)
    $pulled = Invoke-Native -Exe $exe -ArgumentList @('pull', $Model)
    if ($pulled.Code -eq 0) { Write-Ok ("Pulled {0}." -f $Model) }
    else { Write-Warn ("Could not pull {0}. When Ollama is running, run: ollama pull {0}" -f $Model) }
}

function Show-Next {
    param([string]$Dest)
    Write-Host ''
    Write-Step 'What to do next'
    Write-Host '  1. Double-click the desktop shortcut "SquadChatter Bridge" (it opens Squad Chatter) and press Start the bridge.'
    Write-Host '     Leave Squad Chatter open while you play. (start_bridge.bat still works if you prefer a console window.)'
    Write-Host '  2. Start XI Forever and log in. The addon loads from Ashita\scripts\xiforever.txt.'
    Write-Host '     If it does not, type:  /addon load squadchatter'
    Write-Host '  3. Summon a squad mate and say hello in party chat. If Forever squad chat is on, Forever answers.'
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

    try { Ensure-Python ([bool]$AssumeYes) } catch { Write-Warn ("Python check failed: {0}" -f $_.Exception.Message) }
    try { Ensure-Ollama ([bool]$AssumeYes) $model } catch { Write-Warn ("Ollama check failed: {0}" -f $_.Exception.Message) }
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
