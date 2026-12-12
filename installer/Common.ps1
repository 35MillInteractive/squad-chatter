# Shared helpers for the Squad Chatter installer and uninstaller.
# Windows PowerShell 5.1 and PowerShell 7. Dot-source only. No main.

Set-StrictMode -Version 2.0

function Write-Step([string]$Message) { Write-Host $Message -ForegroundColor Cyan }
function Write-Ok([string]$Message)   { Write-Host $Message -ForegroundColor Green }
function Write-Warn([string]$Message) { Write-Host $Message -ForegroundColor Yellow }
function Write-Bad([string]$Message)  { Write-Host $Message -ForegroundColor Red }

function Test-ForeverRoot([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path)) { return $false }
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    $ashita = Join-Path $Path 'Ashita'
    $server = Join-Path $Path 'server'
    return (Test-Path -LiteralPath $ashita) -or (Test-Path -LiteralPath $server)
}

function Find-AddonsDir {
    param([string]$Root)
    if ([string]::IsNullOrWhiteSpace($Root)) { return $null }
    $direct = Join-Path (Join-Path $Root 'Ashita') 'addons'
    if (Test-Path -LiteralPath $direct) {
        return (Resolve-Path -LiteralPath $direct).Path
    }
    $ashita = Join-Path $Root 'Ashita'
    if (Test-Path -LiteralPath $ashita) {
        New-Item -ItemType Directory -Force -Path $direct | Out-Null
        return (Resolve-Path -LiteralPath $direct).Path
    }
    return $null
}

function Find-KnownForeverPath {
    param([string]$DriveRoot)
    $rels = @(
        'XIForeverOffline\XI Forever Offline',
        'XI Forever Offline',
        'Games\XI Forever Offline',
        'Games\XIForeverOffline\XI Forever Offline'
    )
    foreach ($rel in $rels) {
        $p = Join-Path $DriveRoot $rel
        if (Test-ForeverRoot $p) { return (Resolve-Path -LiteralPath $p).Path }
    }
    return $null
}

function Find-ForeverByWalk {
    param([string]$Root, [int]$MaxDepth = 4)
    $skip = @{
        'windows' = $true
        'program files' = $true
        'program files (x86)' = $true
        '$recycle.bin' = $true
        'system volume information' = $true
        'programdata' = $true
        'recovery' = $true
        'perflogs' = $true
        'node_modules' = $true
    }
    $queue = New-Object System.Collections.Queue
    $queue.Enqueue(@($Root, 0))
    while ($queue.Count -gt 0) {
        $item = $queue.Dequeue()
        $dir = [string]$item[0]
        $depth = [int]$item[1]
        $name = [System.IO.Path]::GetFileName($dir)
        if ($name -eq 'XI Forever Offline' -and (Test-ForeverRoot $dir)) {
            return (Resolve-Path -LiteralPath $dir).Path
        }
        if ($depth -ge $MaxDepth) { continue }
        try {
            foreach ($child in [System.IO.Directory]::EnumerateDirectories($dir)) {
                $cn = [System.IO.Path]::GetFileName($child)
                if ($skip.ContainsKey($cn.ToLowerInvariant())) { continue }
                $queue.Enqueue(@($child, ($depth + 1)))
            }
        } catch {
            continue
        }
    }
    return $null
}

function Find-ForeverRoot {
    param([string]$Hint)
    if (Test-ForeverRoot $Hint) { return (Resolve-Path -LiteralPath $Hint).Path }
    $defaults = @(
        'C:\XIForeverOffline\XI Forever Offline',
        'D:\XIForeverOffline\XI Forever Offline'
    )
    foreach ($d in $defaults) {
        if (Test-ForeverRoot $d) { return (Resolve-Path -LiteralPath $d).Path }
    }
    $drives = @(Get-PSDrive -PSProvider FileSystem | Where-Object { $_.Root -and (Test-Path -LiteralPath $_.Root) })
    foreach ($d in $drives) {
        $known = Find-KnownForeverPath $d.Root
        if ($known) { return $known }
    }
    foreach ($d in $drives) {
        Write-Step ("Searching {0} for XI Forever Offline (this can take a minute)..." -f $d.Root)
        $found = Find-ForeverByWalk $d.Root 4
        if ($found) { return $found }
    }
    return $null
}

function Select-ForeverFolder {
    Add-Type -AssemblyName System.Windows.Forms
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = 'Select your XI Forever Offline folder (the one that contains Ashita).'
    $dlg.ShowNewFolderButton = $false
    $result = $dlg.ShowDialog()
    if ($result -ne [System.Windows.Forms.DialogResult]::OK) { return $null }
    return $dlg.SelectedPath
}

function Get-Blockers {
    $bad = New-Object System.Collections.Generic.List[string]
    $names = @('pol', 'xiloader', 'ashita', 'ffxi', 'ffximain', 'xi forever offline', 'xi_forever_offline')
    foreach ($p in @(Get-Process -ErrorAction SilentlyContinue)) {
        $pn = $p.ProcessName.ToLowerInvariant()
        if ($names -contains $pn) {
            $bad.Add(("{0}.exe (pid {1})" -f $p.ProcessName, $p.Id))
        }
        $title = [string]$p.MainWindowTitle
        if ($title -like 'SquadChatter bridge*') {
            $bad.Add(("bridge window '{0}' (pid {1})" -f $title, $p.Id))
        }
    }
    $cims = @()
    try {
        $cims = @(Get-CimInstance -ClassName Win32_Process -ErrorAction Stop)
    } catch {
        try { $cims = @(Get-WmiObject -Class Win32_Process -ErrorAction Stop) } catch { $cims = @() }
    }
    foreach ($c in $cims) {
        $n = [string]$c.Name
        $cmd = [string]$c.CommandLine
        if ($n -match '^(python|pythonw|py)(\.exe)?$' -and $cmd -match 'squadchatter_bridge\.py') {
            $bad.Add(("{0} pid {1} is running squadchatter_bridge.py" -f $n, $c.ProcessId))
        }
        # The kit launcher is launcher.ps1 or "XI Forever Offline.exe" (process name checked above).
        # Do not match the install path: it often contains "XI Forever Offline".
        if ($cmd -match '(^|[\\/])launcher\.ps1(\s|''|"|$)') {
            $bad.Add(("{0} pid {1} is running the XI Forever launcher" -f $n, $c.ProcessId))
        }
    }
    return @($bad | Select-Object -Unique)
}

function Assert-GameClosed {
    $hits = @(Get-Blockers)
    if ($hits.Count -eq 0) { return }
    Write-Bad 'Close these, then run the installer again:'
    foreach ($h in $hits) { Write-Bad ("  - {0}" -f $h) }
    Write-Bad 'Squad Chatter will not copy files while the game, Ashita, xiloader, or the bridge is running.'
    exit 1
}

function Get-Stamp { return (Get-Date -Format 'yyyyMMdd-HHmmss') }

function Backup-File([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return $null }
    $dest = '{0}.bak-{1}' -f $Path, (Get-Stamp)
    Copy-Item -LiteralPath $Path -Destination $dest -Force
    return $dest
}

function ConvertTo-Plain {
    param($Obj)
    if ($null -eq $Obj) { return $null }
    if ($Obj -is [string] -or $Obj -is [bool] -or $Obj -is [int] -or $Obj -is [long] -or $Obj -is [double] -or $Obj -is [decimal]) {
        return $Obj
    }
    if ($Obj -is [System.Collections.IDictionary]) {
        $h = @{}
        foreach ($k in @($Obj.Keys)) { $h[$k] = ConvertTo-Plain $Obj[$k] }
        return $h
    }
    if ($Obj -is [System.Management.Automation.PSCustomObject]) {
        $h = @{}
        foreach ($p in $Obj.PSObject.Properties) { $h[$p.Name] = ConvertTo-Plain $p.Value }
        return $h
    }
    if ($Obj -is [System.Collections.IEnumerable]) {
        $list = New-Object System.Collections.ArrayList
        foreach ($item in $Obj) { [void]$list.Add((ConvertTo-Plain $item)) }
        return ,$list.ToArray()
    }
    return $Obj
}

function Merge-Missing {
    param($Base, $Extra)
    foreach ($k in @($Extra.Keys)) {
        if (-not $Base.ContainsKey($k)) {
            $Base[$k] = $Extra[$k]
        } elseif (($Base[$k] -is [System.Collections.IDictionary]) -and ($Extra[$k] -is [System.Collections.IDictionary])) {
            Merge-Missing $Base[$k] $Extra[$k]
        }
    }
}

function Read-JsonFile([string]$Path) {
    $raw = [System.IO.File]::ReadAllText($Path)
    return ConvertTo-Plain (ConvertFrom-Json $raw)
}

function Write-JsonFile {
    param([string]$Path, $Obj)
    $json = ConvertTo-Json -InputObject $Obj -Depth 30
    $utf8 = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText($Path, ($json + "`n"), $utf8)
}

function Test-Yes {
    param([string]$Prompt, [bool]$AssumeYes)
    if ($AssumeYes) {
        Write-Host ("{0} [Y/n] Y" -f $Prompt)
        return $true
    }
    $a = Read-Host ("{0} [Y/n]" -f $Prompt)
    return ($a -eq '' -or $a -match '^[Yy]')
}

function Refresh-Path {
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = '{0};{1}' -f $machine, $user
}
