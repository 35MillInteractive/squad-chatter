# Squad Chatter one-click installer.
# Run from Install-SquadChatter.bat (powershell -ExecutionPolicy Bypass -File install.ps1).
# Windows PowerShell 5.1. Close the game and the bridge before running this.
[CmdletBinding()]
param(
    [string]$InstallRoot = '',
    [string]$AddonsPath = ''
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $PSCommandPath
. (Join-Path $here 'Common.ps1')

$projectRoot = Split-Path -Parent $here
$source = Join-Path $projectRoot 'squadchatter'
$sourceLua = Join-Path $source 'squadchatter.lua'

Write-Host ''
Write-Host 'Squad Chatter installer' -ForegroundColor Cyan
Write-Host 'XI Forever Offline  -  Ashita v4 addon and local bridge' -ForegroundColor Cyan
Write-Host ''

if (-not (Test-Path -LiteralPath $sourceLua)) {
    Write-StepMessage "I cannot find the addon next to this installer: $source" 'Bad'
    Write-StepMessage 'Keep Install-SquadChatter.bat, the installer folder, and the squadchatter folder together.' 'Warn'
    exit 1
}

Write-StepMessage 'Find XI Forever' 'Step'
$root = $null
if (-not [string]::IsNullOrWhiteSpace($AddonsPath) -and [string]::IsNullOrWhiteSpace($InstallRoot)) {
    if (-not (Test-Path -LiteralPath $AddonsPath)) {
        Write-StepMessage "That addons folder does not exist: $AddonsPath" 'Bad'
        exit 1
    }
    $addons = $AddonsPath
    $ashitaDir = Split-Path -Parent $addons
    $root = Split-Path -Parent $ashitaDir
    Write-StepMessage "Using the addons folder you passed: $addons" 'Good'
} else {
    $root = Resolve-ForeverRoot -RequestedRoot $InstallRoot
    if ([string]::IsNullOrWhiteSpace($root)) { exit 1 }
    if (-not [string]::IsNullOrWhiteSpace($AddonsPath)) {
        $addons = $AddonsPath
    } else {
        $addons = Find-AddonsDirectory -Root $root
    }
}

if ([string]::IsNullOrWhiteSpace($addons) -or -not (Test-Path -LiteralPath $addons)) {
    Write-StepMessage 'I found XI Forever, but not Ashita\addons inside it.' 'Bad'
    Write-StepMessage "Looked under: $root" 'Warn'
    exit 1
}
$ashitaDir = Split-Path -Parent $addons
$scriptsDir = Join-Path $ashitaDir 'scripts'
$dest = Join-Path $addons 'squadchatter'
Write-StepMessage "Addons folder: $addons" 'Good'

Write-StepMessage 'Make sure the game and the bridge are closed' 'Step'
$blocking = @(Get-BlockingProcess)
if ($blocking.Count -gt 0) {
    Write-StepMessage 'Squad Chatter will not install while the game or the bridge is running.' 'Bad'
    Write-StepMessage ('Still running: ' + ($blocking -join ', ')) 'Bad'
    Write-Host ''
    Write-Host '   Close XI Forever completely (pol, xiloader, Ashita, FFXI).' -ForegroundColor Yellow
    Write-Host '   Close the Squad Chatter bridge window if it is open (python running squadchatter_bridge.py).' -ForegroundColor Yellow
    Write-Host '   Then double-click Install-SquadChatter.bat again.' -ForegroundColor Yellow
    Write-Host ''
    exit 1
}
Write-StepMessage 'Nothing from the game or the bridge is running.' 'Good'

$upgrade = Test-Path -LiteralPath (Join-Path $dest 'squadchatter.lua')
$backup = $null
if ($upgrade) {
    Write-StepMessage 'Back up the existing addon' 'Step'
    $backup = Save-AddonBackup -AddonDir $dest
    Write-StepMessage "Backup: $backup" 'Good'
    Write-StepMessage 'Your config, squad sheets, story, and linkshell members will be kept.' 'Good'
} else {
    Write-StepMessage 'No existing Squad Chatter addon in that folder. This is a fresh install.' 'Good'
}

Write-StepMessage 'Copy Squad Chatter' 'Step'
$result = Copy-SquadChatterTree -Source $source -Destination $dest -Upgrade $upgrade
Write-StepMessage ("Copied {0} file(s). Left {1} of your files in place." -f $result.Copied, $result.Kept) 'Good'
if ($upgrade) {
    $merge = Update-MergedConfig -SourceConfig (Join-Path $source 'config.json') -DestConfig (Join-Path $dest 'config.json')
    if ($merge -eq 'merged') {
        Write-StepMessage 'config.json: your settings stayed, and any new keys were filled in.' 'Good'
    }
}

Write-StepMessage 'Ashita startup script' 'Step'
$startup = Update-AshitaStartup -ScriptsDir $scriptsDir
switch ($startup) {
    'already' { Write-StepMessage 'xiforever.txt already loads squadchatter. Left it as it is.' 'Good' }
    'added'   { Write-StepMessage 'Added /addon load squadchatter to xiforever.txt. A backup of the old script is beside it.' 'Good' }
    'created' { Write-StepMessage 'Created Ashita\scripts\xiforever.txt with /addon load squadchatter.' 'Good' }
}

Write-StepMessage 'Desktop shortcut' 'Step'
try {
    $shortcut = New-BridgeShortcut -AddonDir $dest
    Write-StepMessage "Shortcut: $shortcut" 'Good'
} catch {
    Write-StepMessage ("Could not create the desktop shortcut: " + $_.Exception.Message) 'Warn'
    Write-StepMessage ("You can still start it with: " + (Join-Path $dest 'start_bridge.bat')) 'Warn'
}

Write-StepMessage 'Python 3.8 or newer' 'Step'
$python = Get-PythonLaunch
if ($null -eq $python) {
    Write-StepMessage 'Python 3.8+ was not found on PATH.' 'Warn'
    $installed = Install-WingetPackage -Id 'Python.Python.3.12' -Label 'Python 3.12'
    if ($installed) {
        Update-SessionPath
        $python = Get-PythonLaunch
    }
}
if ($null -eq $python) {
    Write-StepMessage 'Python is still missing. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH", then run start_bridge.bat.' 'Warn'
} else {
    Write-StepMessage ("Python is ready (" + $python.Version + ").") 'Good'
}

Write-StepMessage 'Ollama and llama3.2:3b' 'Step'
$ollama = Get-OllamaExe
if ([string]::IsNullOrWhiteSpace($ollama)) {
    Write-StepMessage 'Ollama was not found.' 'Warn'
    $installedOllama = Install-WingetPackage -Id 'Ollama.Ollama' -Label 'Ollama'
    if ($installedOllama) {
        Update-SessionPath
        $ollama = Get-OllamaExe
    }
}
if ([string]::IsNullOrWhiteSpace($ollama)) {
    Write-StepMessage 'Ollama is not installed. Squad Chatter can still run in script mode: /sc mode script' 'Warn'
    Write-StepMessage 'When you want the model: install Ollama, then run  ollama pull llama3.2:3b' 'Warn'
} else {
    Write-StepMessage "Ollama: $ollama" 'Good'
    $listed = ''
    try {
        $listed = & $ollama list 2>&1 | Out-String
    } catch {
        $listed = ''
    }
    if ($listed -match 'llama3\.2:3b') {
        Write-StepMessage 'The default model llama3.2:3b is already pulled.' 'Good'
    } else {
        Write-StepMessage 'Pulling llama3.2:3b. This download can take a few minutes.' 'Step'
        & $ollama pull 'llama3.2:3b'
        if ($LASTEXITCODE -ne 0) {
            Write-StepMessage 'The model download did not finish. Later, run:  ollama pull llama3.2:3b' 'Warn'
            Write-StepMessage 'Until then you can play with hand-written scenes: /sc mode script' 'Warn'
        } else {
            Write-StepMessage 'llama3.2:3b is ready.' 'Good'
        }
    }
}

Write-Host ''
Write-Host '============================================================' -ForegroundColor Green
Write-Host ' Squad Chatter is installed.' -ForegroundColor Green
Write-Host '============================================================' -ForegroundColor Green
Write-Host ''
Write-Host ' What to do next' -ForegroundColor Cyan
Write-Host '  1. Double-click  SquadChatter Bridge  on your desktop.' -ForegroundColor White
Write-Host '     Leave that window open the whole time you play.' -ForegroundColor White
Write-Host '  2. Start XI Forever.' -ForegroundColor White
Write-Host '     The addon is in Ashita\scripts\xiforever.txt, so it should load with the game.' -ForegroundColor White
Write-Host '     If it does not, type:   /addon load squadchatter' -ForegroundColor White
Write-Host '  3. In game, try:' -ForegroundColor White
Write-Host '        /sc say hello everyone' -ForegroundColor White
Write-Host '        /sc who' -ForegroundColor White
Write-Host '        /sc story' -ForegroundColor White
Write-Host '  4. Talk in party chat. With one squad mate out, they answer even if you skip their name.' -ForegroundColor White
Write-Host ''
if ($null -eq $python) {
    Write-Host ' Python is not ready yet, so start_bridge.bat will say so until you install it.' -ForegroundColor Yellow
}
Write-Host ' Your files live in:' -ForegroundColor White
Write-Host "   $dest" -ForegroundColor White
if ($backup) {
    Write-Host ' The previous addon folder was copied to:' -ForegroundColor White
    Write-Host "   $backup" -ForegroundColor White
}
Write-Host ''
exit 0
