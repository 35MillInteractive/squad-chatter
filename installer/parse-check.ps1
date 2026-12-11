# Parse every installer script. Run Script Analyzer when the module is installed.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSCommandPath
$files = @('Common.ps1', 'install.ps1', 'uninstall.ps1')
$bad = $false
foreach ($name in $files) {
    $path = Join-Path $root $name
    $tokens = $null
    $errs = $null
    $null = [System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$errs)
    if ($errs -and $errs.Count -gt 0) {
        $bad = $true
        Write-Host "PARSE FAIL $name"
        foreach ($e in $errs) { Write-Host $e.ToString() }
    } else {
        Write-Host "PARSE OK $name"
    }
}
if (Get-Module -ListAvailable -Name PSScriptAnalyzer) {
    Import-Module PSScriptAnalyzer
    $settings = Join-Path $root 'PSScriptAnalyzerSettings.psd1'
    $results = Invoke-ScriptAnalyzer -Path $root -Recurse -Settings $settings -Severity Warning, Error
    if ($results) {
        $results | Format-Table -AutoSize | Out-String | Write-Host
        $bad = $true
    } else {
        Write-Host 'ANALYZER OK'
    }
} else {
    Write-Host 'PSScriptAnalyzer not installed; parse check only.'
}
if ($bad) { exit 1 }

# Behavior checks that do not need Windows, the game, or a desktop.
. (Join-Path $root 'Common.ps1')

function Assert-True {
    param([string]$Name, [bool]$Cond)
    if (-not $Cond) {
        Write-Host "CHECK FAIL $Name"
        $script:bad = $true
    } else {
        Write-Host "CHECK OK $Name"
    }
}

Assert-True 'keep config' (Test-KeepUserFile 'config.json')
Assert-True 'keep squad sheet' (Test-KeepUserFile 'squad\kade.json')
Assert-True 'keep guest sheet' (Test-KeepUserFile 'squad/guests/townsfolk.json')
Assert-True 'keep story' (Test-KeepUserFile 'story/world.md')
Assert-True 'keep linkshell member' (Test-KeepUserFile 'linkshell/members/Examplemate.json')
Assert-True 'replace lua' (-not (Test-KeepUserFile 'squadchatter.lua'))
Assert-True 'replace data json' (-not (Test-KeepUserFile 'data/zone_flavor.json'))
Assert-True 'replace pack.json' (-not (Test-KeepUserFile 'packs/altonis/pack.json'))
Assert-True 'keep pack scene' (Test-KeepUserFile 'packs/altonis/port_altonis_scene.txt')
Assert-True 'replace bridge readme' (-not (Test-KeepUserFile 'bridge/README.txt'))
Assert-True 'keep inbox' (Test-KeepUserFile 'bridge/inbox.txt')

$baseObj = '{"player_name":"","chance":35,"nested":{"x":1,"y":2},"arr":[1,2]}' | ConvertFrom-Json
$overObj = '{"player_name":"Hero","nested":{"y":9},"extra":true}' | ConvertFrom-Json
$mergedObj = Join-JsonOverlay -Base $baseObj -Overlay $overObj
Assert-True 'merge keeps user scalar' ($mergedObj.player_name -eq 'Hero')
Assert-True 'merge fills missing scalar' ([int]$mergedObj.chance -eq 35)
Assert-True 'merge fills missing nested key' ([int]$mergedObj.nested.x -eq 1)
Assert-True 'merge keeps user nested key' ([int]$mergedObj.nested.y -eq 9)
Assert-True 'merge keeps user-only key' ($mergedObj.extra -eq $true)
Assert-True 'merge keeps base array when user omits it' ((@($mergedObj.arr) -join ',') -eq '1,2')

$work = Join-Path ([System.IO.Path]::GetTempPath()) ('sc-install-check-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work -Force | Out-Null
try {
    $scripts = Join-Path $work 'scripts'
    $first = Update-AshitaStartup -ScriptsDir $scripts
    $second = Update-AshitaStartup -ScriptsDir $scripts
    $startupText = [System.IO.File]::ReadAllText((Join-Path $scripts 'xiforever.txt'))
    $count = ([regex]::Matches($startupText, '(?m)^\s*/addon\s+load\s+squadchatter\s*$')).Count
    Assert-True 'startup created' ($first -eq 'created')
    Assert-True 'startup idempotent' ($second -eq 'already')
    Assert-True 'startup line once' ($count -eq 1)
    $removed = Remove-AshitaStartupLine -ScriptsDir $scripts
    $after = [System.IO.File]::ReadAllText((Join-Path $scripts 'xiforever.txt'))
    Assert-True 'startup line removed' ($removed -eq 'removed' -and $after -notmatch 'squadchatter')

    $src = Join-Path $work 'src'
    $dst = Join-Path $work 'dst'
    New-Item -ItemType Directory -Path (Join-Path $src 'squad') -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $src 'story') -Force | Out-Null
    $srcSquad = Join-Path $src 'squad'
    $srcStory = Join-Path $src 'story'
    [System.IO.File]::WriteAllText((Join-Path $src 'squadchatter.lua'), "new lua`n")
    [System.IO.File]::WriteAllText((Join-Path $src 'config.json'), "{`"chance`": 35, `"player_name`": `"`"}`n")
    [System.IO.File]::WriteAllText((Join-Path $srcSquad 'kade.json'), "{`"name`": `"Kade`"}`n")
    [System.IO.File]::WriteAllText((Join-Path $srcStory 'notes.md'), "# notes`n")
    New-Item -ItemType Directory -Path $dst -Force | Out-Null
    $dstSquad = Join-Path $dst 'squad'
    $dstStory = Join-Path $dst 'story'
    New-Item -ItemType Directory -Path $dstSquad -Force | Out-Null
    New-Item -ItemType Directory -Path $dstStory -Force | Out-Null
    [System.IO.File]::WriteAllText((Join-Path $dst 'squadchatter.lua'), "old lua`n")
    [System.IO.File]::WriteAllText((Join-Path $dst 'config.json'), "{`"chance`": 10, `"player_name`": `"Hero`"}`n")
    [System.IO.File]::WriteAllText((Join-Path $dstSquad 'kade.json'), "{`"name`": `"Mine`"}`n")
    [System.IO.File]::WriteAllText((Join-Path $dstStory 'notes.md'), "# mine`n")
    $copy = Copy-SquadChatterTree -Source $src -Destination $dst -Upgrade $true
    $lua = [System.IO.File]::ReadAllText((Join-Path $dst 'squadchatter.lua'))
    $sheet = [System.IO.File]::ReadAllText((Join-Path $dstSquad 'kade.json'))
    $notes = [System.IO.File]::ReadAllText((Join-Path $dstStory 'notes.md'))
    Assert-True 'upgrade replaces lua' ($lua -eq "new lua`n")
    Assert-True 'upgrade keeps squad sheet' ($sheet -match 'Mine')
    Assert-True 'upgrade keeps story' ($notes -match 'mine')
    Assert-True 'upgrade counted kept files' ([int]$copy.Kept -ge 3)
    $mergeResult = Update-MergedConfig -SourceConfig (Join-Path $src 'config.json') -DestConfig (Join-Path $dst 'config.json')
    $cfg = Read-JsonFile -Path (Join-Path $dst 'config.json')
    Assert-True 'config merge status' ($mergeResult -eq 'merged')
    Assert-True 'config merge keeps chance' ([int]$cfg.chance -eq 10)
    Assert-True 'config merge keeps name' ($cfg.player_name -eq 'Hero')
} finally {
    if (Test-Path -LiteralPath $work) {
        Remove-Item -LiteralPath $work -Recurse -Force
    }
}

if ($bad) { exit 1 }
Write-Host 'INSTALLER CHECKS OK'
exit 0
