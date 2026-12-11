# Squad Chatter uninstaller.
# Moves the addon folder aside, removes the Ashita startup line, and deletes the desktop shortcut.
# Your sheets and story are in the moved folder. They are not deleted.
[CmdletBinding()]
param(
    [string]$InstallRoot = '',
    [string]$AddonsPath = '',
    [switch]$Yes
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $PSCommandPath
. (Join-Path $here 'Common.ps1')

Write-Host ''
Write-Host 'Squad Chatter uninstaller' -ForegroundColor Cyan
Write-Host ''

Write-StepMessage 'Find XI Forever' 'Step'
$addons = $null
if (-not [string]::IsNullOrWhiteSpace($AddonsPath)) {
    $addons = $AddonsPath
} else {
    $root = Resolve-ForeverRoot -RequestedRoot $InstallRoot
    if ([string]::IsNullOrWhiteSpace($root)) { exit 1 }
    $addons = Find-AddonsDirectory -Root $root
}
if ([string]::IsNullOrWhiteSpace($addons) -or -not (Test-Path -LiteralPath $addons)) {
    Write-StepMessage 'Could not find Ashita\addons.' 'Bad'
    exit 1
}
$ashitaDir = Split-Path -Parent $addons
$scriptsDir = Join-Path $ashitaDir 'scripts'
$dest = Join-Path $addons 'squadchatter'
Write-StepMessage "Addons folder: $addons" 'Good'

Write-StepMessage 'Make sure the game and the bridge are closed' 'Step'
$blocking = @(Get-BlockingProcess)
if ($blocking.Count -gt 0) {
    Write-StepMessage 'Close the game and the bridge before uninstalling.' 'Bad'
    Write-StepMessage ('Still running: ' + ($blocking -join ', ')) 'Bad'
    Write-Host ''
    Write-Host '   Quit XI Forever (pol, xiloader, Ashita, FFXI) and close the Squad Chatter bridge window.' -ForegroundColor Yellow
    Write-Host '   Then run Uninstall-SquadChatter.bat again.' -ForegroundColor Yellow
    Write-Host ''
    exit 1
}
Write-StepMessage 'Nothing from the game or the bridge is running.' 'Good'

$installed = Test-Path -LiteralPath $dest
if (-not $installed) {
    Write-StepMessage 'There is no squadchatter folder in addons. I will still clear the startup line and the shortcut.' 'Warn'
} else {
    Write-Host ''
    Write-Host ' This will MOVE (not delete):' -ForegroundColor Yellow
    Write-Host "   $dest" -ForegroundColor Yellow
    Write-Host ' to a squadchatter-uninstalled-<date> folder next to it.' -ForegroundColor Yellow
    Write-Host ' Your config, sheets, and story move with it.' -ForegroundColor Yellow
    Write-Host ' The /addon load line and the desktop shortcut will be removed.' -ForegroundColor Yellow
    Write-Host ''
    if (-not $Yes) {
        $answer = Read-Host 'Continue? [y/N]'
        if ($answer -notmatch '^(y|yes)$') {
            Write-StepMessage 'Uninstall cancelled. Nothing was changed.' 'Warn'
            exit 0
        }
    }
    $parent = Split-Path -Parent $dest
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $moved = Join-Path $parent ("squadchatter-uninstalled-" + $stamp)
    $n = 0
    while (Test-Path -LiteralPath $moved) {
        $n++
        $moved = Join-Path $parent ("squadchatter-uninstalled-" + $stamp + "-" + $n)
    }
    Move-Item -LiteralPath $dest -Destination $moved
    Write-StepMessage "Moved the addon to: $moved" 'Good'
}

$startup = Remove-AshitaStartupLine -ScriptsDir $scriptsDir
switch ($startup) {
    'removed' { Write-StepMessage 'Removed /addon load squadchatter from xiforever.txt. A backup of the script is beside it.' 'Good' }
    'absent'  { Write-StepMessage 'xiforever.txt did not load squadchatter. Left it alone.' 'Good' }
    'missing' { Write-StepMessage 'No xiforever.txt to edit.' 'Warn' }
}

if (Remove-BridgeShortcut) {
    Write-StepMessage 'Removed the SquadChatter Bridge shortcut from the desktop.' 'Good'
} else {
    Write-StepMessage 'No SquadChatter Bridge shortcut on the desktop.' 'Good'
}

Write-Host ''
Write-Host ' Squad Chatter is uninstalled from the live addon folder.' -ForegroundColor Green
if ($installed) {
    Write-Host ' Your files were moved, not deleted. Copy that folder back if you change your mind.' -ForegroundColor White
}
Write-Host ''
exit 0
