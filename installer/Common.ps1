# Shared helpers for the Squad Chatter installer and uninstaller.
# Windows PowerShell 5.1. ASCII only, so the scripts parse on 5.1 and on pwsh.

function Write-StepMessage {
    param(
        [Parameter(Mandatory = $true)][string]$Message,
        [ValidateSet('Step', 'Good', 'Warn', 'Bad')][string]$Kind = 'Good'
    )
    switch ($Kind) {
        'Step' { Write-Host ""; Write-Host "== $Message" -ForegroundColor Cyan }
        'Good' { Write-Host "   $Message" -ForegroundColor Green }
        'Warn' { Write-Host "   $Message" -ForegroundColor Yellow }
        'Bad'  { Write-Host "   $Message" -ForegroundColor Red }
    }
}

function Test-ForeverRoot {
    param([string]$Path)
    if ([string]::IsNullOrWhiteSpace($Path)) { return $false }
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    $ashita = Join-Path $Path 'Ashita'
    return (Test-Path -LiteralPath $ashita)
}

function Find-AddonsDirectory {
    param([Parameter(Mandatory = $true)][string]$Root)
    $direct = Join-Path $Root 'Ashita\addons'
    if (Test-Path -LiteralPath $direct) { return $direct }
    $ashita = Join-Path $Root 'Ashita'
    if (-not (Test-Path -LiteralPath $ashita)) { return $null }
    $found = @(Get-ChildItem -LiteralPath $ashita -Directory -Recurse -Filter 'addons' -ErrorAction SilentlyContinue)
    foreach ($dir in $found) {
        $fps = Join-Path $dir.FullName 'fps'
        if (Test-Path -LiteralPath $fps) { return $dir.FullName }
    }
    if ($found.Count -gt 0) { return $found[0].FullName }
    return $null
}

function Find-ForeverInstall {
    # Used only when the default install path is missing. Two folder levels, not a full-disk crawl.
    $found = New-Object System.Collections.Generic.List[string]
    $skip = @{
        'Windows' = $true
        '$Recycle.Bin' = $true
        'System Volume Information' = $true
        'Program Files' = $true
        'Program Files (x86)' = $true
        'ProgramData' = $true
        'Recovery' = $true
        'PerfLogs' = $true
    }
    $fixed = @(
        'XIForeverOffline\XI Forever Offline',
        'XI Forever Offline',
        'Games\XI Forever Offline',
        'Games\XIForeverOffline\XI Forever Offline'
    )
    $drives = @(Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Root -match '^[A-Za-z]:\\$' })
    foreach ($drive in $drives) {
        foreach ($rel in $fixed) {
            $candidate = Join-Path $drive.Root $rel
            if ((Test-ForeverRoot $candidate) -and (-not $found.Contains($candidate))) {
                $found.Add($candidate)
            }
        }
        $top = @(Get-ChildItem -LiteralPath $drive.Root -Directory -ErrorAction SilentlyContinue)
        foreach ($dir in $top) {
            if ($skip.ContainsKey($dir.Name)) { continue }
            if ((Test-ForeverRoot $dir.FullName) -and (-not $found.Contains($dir.FullName))) {
                $found.Add($dir.FullName)
            }
            $nested = Join-Path $dir.FullName 'XI Forever Offline'
            if ((Test-ForeverRoot $nested) -and (-not $found.Contains($nested))) {
                $found.Add($nested)
            }
            $children = @(Get-ChildItem -LiteralPath $dir.FullName -Directory -ErrorAction SilentlyContinue)
            foreach ($child in $children) {
                if ((Test-ForeverRoot $child.FullName) -and (-not $found.Contains($child.FullName))) {
                    $found.Add($child.FullName)
                }
                $deeper = Join-Path $child.FullName 'XI Forever Offline'
                if ((Test-ForeverRoot $deeper) -and (-not $found.Contains($deeper))) {
                    $found.Add($deeper)
                }
            }
        }
    }
    if ($env:USERPROFILE) {
        $homeCandidate = Join-Path $env:USERPROFILE 'XIForeverOffline\XI Forever Offline'
        if ((Test-ForeverRoot $homeCandidate) -and (-not $found.Contains($homeCandidate))) {
            $found.Add($homeCandidate)
        }
    }
    return @($found)
}

function Select-ForeverFolder {
    Write-StepMessage 'I could not find XI Forever by searching. Pick the folder yourself.' 'Warn'
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $dialog = New-Object System.Windows.Forms.FolderBrowserDialog
        $dialog.Description = 'Select your XI Forever Offline folder (the one that contains Ashita).'
        $dialog.ShowNewFolderButton = $false
        $result = $dialog.ShowDialog()
        if ($result -eq [System.Windows.Forms.DialogResult]::OK -and $dialog.SelectedPath) {
            return $dialog.SelectedPath
        }
    } catch {
        Write-StepMessage ("The folder picker did not open: " + $_.Exception.Message) 'Warn'
    }
    $typed = Read-Host 'Paste the full path of your XI Forever Offline folder'
    return $typed.Trim().Trim('"')
}

function Resolve-ForeverRoot {
    param([string]$RequestedRoot)
    $default = 'C:\XIForeverOffline\XI Forever Offline'
    if (-not [string]::IsNullOrWhiteSpace($RequestedRoot)) {
        if (Test-ForeverRoot $RequestedRoot) { return $RequestedRoot }
        Write-StepMessage "That folder does not look like XI Forever (no Ashita folder): $RequestedRoot" 'Bad'
        return $null
    }
    if (Test-ForeverRoot $default) {
        Write-StepMessage "Using the usual install: $default" 'Good'
        return $default
    }
    Write-StepMessage 'The usual folder is not there. Searching common drives (this stays shallow).' 'Step'
    $candidates = @(Find-ForeverInstall)
    if ($candidates.Count -eq 1) {
        Write-StepMessage ("Found " + $candidates[0]) 'Good'
        return $candidates[0]
    }
    if ($candidates.Count -gt 1) {
        Write-StepMessage 'Found more than one possible XI Forever folder.' 'Step'
        $index = 1
        foreach ($candidate in $candidates) {
            Write-Host ("   {0}. {1}" -f $index, $candidate)
            $index++
        }
        $answer = Read-Host 'Type a number, or press Enter to browse for the folder'
        if ($answer -match '^\d+$') {
            $picked = [int]$answer
            if ($picked -ge 1 -and $picked -le $candidates.Count) {
                return $candidates[$picked - 1]
            }
        }
    }
    $chosen = Select-ForeverFolder
    if ([string]::IsNullOrWhiteSpace($chosen) -or -not (Test-ForeverRoot $chosen)) {
        Write-StepMessage "That is not an XI Forever folder (it needs an Ashita folder): $chosen" 'Bad'
        return $null
    }
    return $chosen
}

function Get-BlockingProcess {
    $hits = New-Object System.Collections.Generic.List[string]
    foreach ($proc in @(Get-Process -ErrorAction SilentlyContinue)) {
        if ($proc.ProcessName -match '^(pol|xiloader|xi_loader|Ashita|ffxi.*)$') {
            if (-not $hits.Contains($proc.ProcessName)) { $hits.Add($proc.ProcessName) }
        }
    }
    try {
        foreach ($proc in @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop)) {
            $command = [string]$proc.CommandLine
            if ($command -match 'squadchatter_bridge\.py') {
                $label = 'python running squadchatter_bridge.py'
                if (-not $hits.Contains($label)) { $hits.Add($label) }
            }
        }
    } catch {
        Write-StepMessage 'Could not read process command lines. Game processes were still checked.' 'Warn'
    }
    return @($hits)
}

function Save-AddonBackup {
    param([Parameter(Mandatory = $true)][string]$AddonDir)
    $parent = Split-Path -Parent $AddonDir
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $dest = Join-Path $parent ("squadchatter-backup-" + $stamp)
    $n = 0
    while (Test-Path -LiteralPath $dest) {
        $n++
        $dest = Join-Path $parent ("squadchatter-backup-" + $stamp + "-" + $n)
    }
    Copy-Item -LiteralPath $AddonDir -Destination $dest -Recurse -Force
    return $dest
}

function Test-KeepUserFile {
    param([Parameter(Mandatory = $true)][string]$Relative)
    $rel = $Relative.Replace('\', '/').ToLowerInvariant()
    if ($rel -eq 'config.json') { return $true }
    if ($rel.StartsWith('story/')) { return $true }
    if ($rel.StartsWith('squad/overlay/')) { return $true }
    if ($rel.StartsWith('linkshell/members/')) { return $true }
    if ($rel.StartsWith('linkshell/archive/')) { return $true }
    if ($rel.StartsWith('packs/altonis/guests/')) { return $true }
    if ($rel.StartsWith('packs/altonis/') -and $rel.EndsWith('.txt')) { return $true }
    if ($rel -eq 'bridge/outbox.jsonl' -or $rel -eq 'bridge/inbox.txt' -or $rel -eq 'bridge/track.txt') { return $true }
    # squad\*.json at the top of squad, and squad\guests\*.json. Not nested anywhere else.
    if ($rel -match '^squad/[^/]+\.json$') { return $true }
    if ($rel -match '^squad/guests/[^/]+\.json$') { return $true }
    return $false
}

function Copy-SquadChatterTree {
    param(
        [Parameter(Mandatory = $true)][string]$Source,
        [Parameter(Mandatory = $true)][string]$Destination,
        [Parameter(Mandatory = $true)][bool]$Upgrade
    )
    $srcRoot = (Resolve-Path -LiteralPath $Source).Path.TrimEnd('\', '/')
    if (-not (Test-Path -LiteralPath $Destination)) {
        New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    }
    $files = @(Get-ChildItem -LiteralPath $srcRoot -Recurse -File -Force)
    $copied = 0
    $kept = 0
    foreach ($file in $files) {
        $full = $file.FullName
        if (-not $full.StartsWith($srcRoot)) { continue }
        $rel = $full.Substring($srcRoot.Length).TrimStart('\', '/')
        $relNorm = $rel.Replace('\', '/')
        if ($relNorm -match '(^|/)__pycache__(/|$)' -or $relNorm.ToLowerInvariant().EndsWith('.pyc')) { continue }
        $target = Join-Path $Destination $rel
        if ($Upgrade -and (Test-Path -LiteralPath $target) -and (Test-KeepUserFile $relNorm)) {
            $kept++
            continue
        }
        $parent = Split-Path -Parent $target
        if (-not (Test-Path -LiteralPath $parent)) {
            New-Item -ItemType Directory -Path $parent -Force | Out-Null
        }
        Copy-Item -LiteralPath $file.FullName -Destination $target -Force
        $copied++
    }
    return [pscustomobject]@{ Copied = $copied; Kept = $kept }
}

function Read-JsonFile {
    param([Parameter(Mandatory = $true)][string]$Path)
    $raw = [System.IO.File]::ReadAllText($Path)
    return ($raw | ConvertFrom-Json)
}

function Write-JsonNoBom {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)]$Value
    )
    $json = ConvertTo-Json -InputObject $Value -Depth 40
    $utf8 = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText($Path, $json + "`r`n", $utf8)
}

function Join-JsonOverlay {
    param($Base, $Overlay)
    # Overlay (the player's file) wins. Missing keys are filled from Base (the new defaults).
    if ($null -eq $Overlay) { return $Base }
    $baseIsObj = $Base -is [System.Management.Automation.PSCustomObject]
    $overIsObj = $Overlay -is [System.Management.Automation.PSCustomObject]
    if ((-not $baseIsObj) -or (-not $overIsObj)) { return $Overlay }
    $result = New-Object System.Management.Automation.PSObject
    $names = New-Object System.Collections.Generic.List[string]
    foreach ($prop in $Base.PSObject.Properties) {
        if (-not $names.Contains($prop.Name)) { $names.Add($prop.Name) }
    }
    foreach ($prop in $Overlay.PSObject.Properties) {
        if (-not $names.Contains($prop.Name)) { $names.Add($prop.Name) }
    }
    foreach ($name in $names) {
        $baseProp = $Base.PSObject.Properties[$name]
        $overProp = $Overlay.PSObject.Properties[$name]
        if ($null -eq $overProp) {
            $value = $baseProp.Value
        } elseif ($null -eq $baseProp) {
            $value = $overProp.Value
        } else {
            $value = Join-JsonOverlay -Base $baseProp.Value -Overlay $overProp.Value
        }
        Add-Member -InputObject $result -NotePropertyName $name -NotePropertyValue $value
    }
    return $result
}

function Update-MergedConfig {
    param(
        [Parameter(Mandatory = $true)][string]$SourceConfig,
        [Parameter(Mandatory = $true)][string]$DestConfig
    )
    if (-not (Test-Path -LiteralPath $DestConfig)) {
        Copy-Item -LiteralPath $SourceConfig -Destination $DestConfig -Force
        return 'copied'
    }
    $base = Read-JsonFile -Path $SourceConfig
    $user = Read-JsonFile -Path $DestConfig
    $merged = Join-JsonOverlay -Base $base -Overlay $user
    Write-JsonNoBom -Path $DestConfig -Value $merged
    return 'merged'
}

function Update-AshitaStartup {
    param([Parameter(Mandatory = $true)][string]$ScriptsDir)
    if (-not (Test-Path -LiteralPath $ScriptsDir)) {
        New-Item -ItemType Directory -Path $ScriptsDir -Force | Out-Null
    }
    $path = Join-Path $ScriptsDir 'xiforever.txt'
    $pattern = '^\s*/addon\s+load\s+squadchatter\s*$'
    $utf8 = New-Object System.Text.UTF8Encoding $false
    if (Test-Path -LiteralPath $path) {
        $text = [System.IO.File]::ReadAllText($path)
        if ($text -match ('(?m)' + $pattern)) { return 'already' }
        $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
        Copy-Item -LiteralPath $path -Destination ($path + '.bak-' + $stamp) -Force
        if ((-not $text.EndsWith("`n")) -and (-not $text.EndsWith("`r"))) {
            $text = $text + "`r`n"
        }
        $text = $text + "/addon load squadchatter`r`n"
        [System.IO.File]::WriteAllText($path, $text, $utf8)
        return 'added'
    }
    [System.IO.File]::WriteAllText($path, "/addon load squadchatter`r`n", $utf8)
    return 'created'
}

function Remove-AshitaStartupLine {
    param([Parameter(Mandatory = $true)][string]$ScriptsDir)
    $path = Join-Path $ScriptsDir 'xiforever.txt'
    if (-not (Test-Path -LiteralPath $path)) { return 'missing' }
    $raw = [System.IO.File]::ReadAllText($path)
    $lines = $raw -split "`r`n|`n|`r"
    $kept = New-Object System.Collections.Generic.List[string]
    $removed = $false
    foreach ($line in $lines) {
        if ($line -match '^\s*/addon\s+load\s+squadchatter\s*$') {
            $removed = $true
            continue
        }
        $kept.Add($line)
    }
    if (-not $removed) { return 'absent' }
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    Copy-Item -LiteralPath $path -Destination ($path + '.bak-' + $stamp) -Force
    $text = (($kept.ToArray()) -join "`r`n").TrimEnd() + "`r`n"
    $utf8 = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText($path, $text, $utf8)
    return 'removed'
}

function New-BridgeShortcut {
    param([Parameter(Mandatory = $true)][string]$AddonDir)
    $bat = Join-Path $AddonDir 'start_bridge.bat'
    $icon = Join-Path $AddonDir 'squadchatter.ico'
    $desktop = [Environment]::GetFolderPath('Desktop')
    if ([string]::IsNullOrWhiteSpace($desktop)) {
        throw 'Could not find the desktop folder.'
    }
    $linkPath = Join-Path $desktop 'SquadChatter Bridge.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut($linkPath)
    $link.TargetPath = $bat
    $link.WorkingDirectory = $AddonDir
    $link.WindowStyle = 1
    $link.Description = 'Start the Squad Chatter bridge. Leave this window open while you play.'
    if (Test-Path -LiteralPath $icon) {
        $link.IconLocation = ($icon + ',0')
    }
    $link.Save()
    return $linkPath
}

function Remove-BridgeShortcut {
    $desktop = [Environment]::GetFolderPath('Desktop')
    if ([string]::IsNullOrWhiteSpace($desktop)) { return $false }
    $linkPath = Join-Path $desktop 'SquadChatter Bridge.lnk'
    if (Test-Path -LiteralPath $linkPath) {
        Remove-Item -LiteralPath $linkPath -Force
        return $true
    }
    return $false
}

function Update-SessionPath {
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    if ($null -eq $machine) { $machine = '' }
    if ($null -eq $user) { $user = '' }
    $env:Path = $machine + ';' + $user
}

function Get-PythonLaunch {
    $candidates = @(
        @{ Exe = 'py'; Prefix = @('-3') },
        @{ Exe = 'python'; Prefix = @() },
        @{ Exe = 'python3'; Prefix = @() }
    )
    foreach ($candidate in $candidates) {
        $cmd = Get-Command $candidate.Exe -ErrorAction SilentlyContinue
        if ($null -eq $cmd) { continue }
        $argList = @()
        $argList += $candidate.Prefix
        $argList += '--version'
        try {
            $out = & $candidate.Exe @argList 2>&1 | Out-String
        } catch {
            continue
        }
        if ($out -match 'Python (\d+)\.(\d+)') {
            $major = [int]$Matches[1]
            $minor = [int]$Matches[2]
            if ($major -gt 3 -or ($major -eq 3 -and $minor -ge 8)) {
                return @{ Exe = $candidate.Exe; Prefix = $candidate.Prefix; Version = $out.Trim() }
            }
        }
    }
    return $null
}

function Install-WingetPackage {
    param(
        [Parameter(Mandatory = $true)][string]$Id,
        [Parameter(Mandatory = $true)][string]$Label
    )
    $winget = Get-Command winget -ErrorAction SilentlyContinue
    if ($null -eq $winget) {
        Write-StepMessage "winget is not on this PC, so I cannot install $Label for you." 'Warn'
        return $false
    }
    $answer = Read-Host "Install $Label now with winget? [Y/n]"
    if ($answer -match '^(n|no)$') {
        Write-StepMessage "Skipped $Label." 'Warn'
        return $false
    }
    & winget install --id $Id -e --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) {
        Write-StepMessage "winget did not finish installing $Label (exit $LASTEXITCODE)." 'Warn'
        return $false
    }
    Update-SessionPath
    return $true
}

function Get-OllamaExe {
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($null -ne $cmd) { return $cmd.Source }
    if ($env:LOCALAPPDATA) {
        $local = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
        if (Test-Path -LiteralPath $local) { return $local }
    }
    return $null
}
