# Build standalone exe for Vega Settings (version is taken from vsf_tool\version.py).
#
#   pwsh -File build_exe.ps1
#
# Result:
#   dist\VegaSettings.exe                  onefile GUI (with splash)
#   dist\VegaSettingsPortable\...exe       onedir GUI (instant start)
#   dist\vsf.exe                           console CLI

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

$pylib = Join-Path $PSScriptRoot 'build\pylib'
if (-not (Test-Path -LiteralPath (Join-Path $pylib 'PyInstaller'))) {
    Write-Host 'Fetching PyInstaller into build\pylib ...'
    & python (Join-Path $PSScriptRoot 'fetch_wheels.py')
    if ($LASTEXITCODE -ne 0) { throw 'fetch_wheels.py failed' }
}

if (-not (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'assets\splash.png'))) {
    Write-Host 'splash.png not found - generating it (needs Pillow) ...'
    & python (Join-Path $PSScriptRoot 'make_splash.py')
}
Write-Host 'Preparing version resource ...'
# splash is a committed asset: assets\splash.png (regenerate with make_splash.py if needed)
& python (Join-Path $PSScriptRoot 'make_version_info.py')

$env:PYTHONPATH = $pylib
$dist = Join-Path $PSScriptRoot 'dist'
$splash = Join-Path $PSScriptRoot 'assets\splash.png'
$verfile = Join-Path $PSScriptRoot 'build\version_info.txt'

function Build-Exe {
    param([string]$Script, [string]$Name, [string[]]$Extra)

    Write-Host "Building $Name.exe from $Script ..."
    $pyArgs = @(
        '-m', 'PyInstaller',
        '--noconfirm',
        '--clean',
        '--name', $Name,
        '--version-file', $verfile,
        '--distpath', $dist,
        '--workpath', (Join-Path $PSScriptRoot 'build\work'),
        '--specpath', (Join-Path $PSScriptRoot 'build'),
        '--paths', $PSScriptRoot
    ) + $Extra + @($Script)

    & python @pyArgs
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed for $Name" }
}

Build-Exe -Script 'vsf_gui.pyw' -Name 'VegaSettings' -Extra @('--onefile', '--windowed', '--splash', $splash)
Build-Exe -Script 'vsf_gui.pyw' -Name 'VegaSettingsPortable' -Extra @('--onedir', '--windowed')
Build-Exe -Script 'vsfview.py' -Name 'vsf' -Extra @('--onefile', '--console')

Write-Host ''
Get-ChildItem -LiteralPath $dist | ForEach-Object {
    '{0}' -f $_.Name
}
