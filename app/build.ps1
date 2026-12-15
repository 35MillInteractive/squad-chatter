# Builds SquadChatter.exe (the app that hosts the bridge) into squadchatter\ next to the bridge.
# Needs Windows with the .NET Framework 4.8 reference assemblies and a .NET SDK (for the Roslyn compiler).
param([string]$Out)
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$repo = Split-Path $here -Parent
if (!$Out) { $Out = Join-Path $repo 'squadchatter\SquadChatter.exe' }
$ico = Join-Path $repo 'squadchatter\squadchatter.ico'
$png = Join-Path $repo 'squadchatter\squadchatter.png'
$fx = "${env:ProgramFiles(x86)}\Reference Assemblies\Microsoft\Framework\.NETFramework\v4.8"
if (!(Test-Path -LiteralPath "$fx\mscorlib.dll")) { throw "The .NET Framework 4.8 reference assemblies were not found in $fx (install the .NET Framework 4.8 Developer Pack)." }
$csc = (Get-ChildItem "$env:ProgramFiles\dotnet\sdk\*\Roslyn\bincore\csc.dll" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName
if (!$csc) { throw 'No .NET SDK found (needed for its C# compiler). Install one from https://dotnet.microsoft.com/download' }
$refs = @('mscorlib','System','System.Core','System.Xml','System.Xaml','System.Web.Extensions','System.Drawing','System.Windows.Forms','WindowsBase','PresentationCore','PresentationFramework') | ForEach-Object { "/reference:$fx\$_.dll" }
$files = @((Get-ChildItem "$here\*.cs").FullName)
& dotnet $csc /nologo /noconfig /nostdlib+ /target:winexe /platform:x64 /optimize+ /deterministic+ /utf8output `
  "/win32icon:$ico" "/win32manifest:$here\app.manifest" "/resource:$here\Skin.xaml,Skin.xaml" "/resource:$png,squadchatter.png" `
  "/out:$Out" @refs @files
if ($LASTEXITCODE) { throw 'SquadChatter.exe did not compile' }
Write-Host "Built $Out"
