#Requires -Version 5.1
<#
.SYNOPSIS
  Remove Squad Chatter from XI Forever Offline.
.DESCRIPTION
  Removes the Ashita autoload line and the desktop shortcut, and moves the addon
  folder aside so your sheets and story are not deleted. Does not remove Python or Ollama.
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

function Remove-Autoload {
    param([string]$Root)
    if (-not $Root) { return }
    $file = Join-Path (Join-Path (Join-Path $Root 'Ashita') 'scripts') 'xiforever.txt'
    if (-not (Test-Path -LiteralPath $file)) {
        Write-Warn 'No Ashita\scripts\xiforever.txt to edit.'
        return
    }
    $raw = [System.IO.File]::ReadAllText($file)
    $next = [regex]::Replace($raw, '(?im)^\s*#\s*SquadChatter\s+\(local squad dialogue bridge\)\s*\r?\n?', '')
    $next = [regex]::Replace($next, '(?im)^\s*/addon\s+load\s+squadchatter\s*\r?\n?', '')
    if ($next -eq $raw) {
        Write-Ok 'The startup script did not load squadchatter.'
        return
    }
    $bak = Backup-File $file
    $utf8 = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::WriteAllText($file, $next, $utf8)
    Write-Ok ("Removed the load line. Backup: {0}" -f $bak)
}

function Remove-Shortcut {
    $desktop = [Environment]::GetFolderPath('Desktop')
    if ([string]::IsNullOrWhiteSpace($desktop)) { return }
    $lnk = Join-Path $desktop 'SquadChatter Bridge.lnk'
    if (-not (Test-Path -LiteralPath $lnk)) { return }
    try {
        $w = New-Object -ComObject WScript.Shell
        $s = $w.CreateShortcut($lnk)
        $target = [string]$s.TargetPath
        if ($target -notmatch 'squadchatter' -and $target -notmatch 'start_bridge') {
            Write-Warn ("Left the desktop shortcut alone; it does not point at Squad Chatter ({0})." -f $target)
            return
        }
    } catch { }
    Remove-Item -LiteralPath $lnk -Force
    Write-Ok 'Removed the SquadChatter Bridge desktop shortcut.'
}

function Main {
    Write-Step 'Squad Chatter uninstaller'
    Assert-GameClosed

    $root = $null
    $addons = $null
    if ($AddonsDir) {
        $addons = (Resolve-Path -LiteralPath $AddonsDir).Path
        $root = Split-Path -Parent (Split-Path -Parent $addons)
    } else {
        $root = Find-ForeverRoot $InstallRoot
        if (-not $root) {
            if ($AssumeYes) { throw 'XI Forever was not found. Pass -InstallRoot or -AddonsDir.' }
            Write-Warn 'Could not find XI Forever Offline automatically.'
            $picked = Select-ForeverFolder
            if (-not $picked) { throw 'No folder selected. Uninstall cancelled.' }
            $root = $picked
        }
        $addons = Find-AddonsDir $root
    }
    if (-not $addons) { throw 'Could not find Ashita\addons.' }
    $dest = Join-Path $addons 'squadchatter'
    if (-not (Test-Path -LiteralPath $dest)) {
        Write-Warn ("No addon at {0}" -f $dest)
        Remove-Autoload $root
        Remove-Shortcut
        return
    }

    Write-Host ("Addon: {0}" -f $dest)
    if (-not $AssumeYes) {
        $a = Read-Host 'Move this folder aside and remove the autoload line? Your sheets and story are kept in the backup. [y/N]'
        if ($a -notmatch '^[Yy]') {
            Write-Warn 'Uninstall cancelled.'
            exit 0
        }
    }

    $stamp = Get-Stamp
    $aside = Join-Path (Split-Path -Parent $dest) ("squadchatter-uninstalled-" + $stamp)
    Move-Item -LiteralPath $dest -Destination $aside
    Write-Ok ("Moved the addon to {0}" -f $aside)
    Write-Ok 'Python and Ollama were left installed.'
    Remove-Autoload $root
    Remove-Shortcut
    Write-Host ''
    Write-Step 'Squad Chatter is uninstalled. Delete the backup folder above if you do not want the sheets.'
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
