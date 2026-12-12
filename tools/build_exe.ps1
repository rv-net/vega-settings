# Build standalone exe for Vega Settings (version comes from vsf_tool\version.py).
#
#   pwsh -File tools\build_exe.ps1             portable (onedir) GUI + CLI  [recommended]
#   pwsh -File tools\build_exe.ps1 -Onefile    also build single-file exe (needs writable %TEMP%)
#
# Output (in the repository root):
#   dist\VegaSettings\VegaSettings.exe        GUI, onedir - starts instantly
#   dist\vsf\vsf.exe                          CLI, onedir
#   dist\VegaSettings.exe                     onefile GUI (only with -Onefile)

param([switch]$Onefile)

$ErrorActionPreference = 'Stop'

$tools = $PSScriptRoot
$root = Split-Path -Parent $tools
Set-Location -LiteralPath $root

$pylib = Join-Path $root 'build\pylib'
if (-not (Test-Path -LiteralPath (Join-Path $pylib 'PyInstaller'))) {
    Write-Host 'Fetching PyInstaller into build\pylib ...'
    & python (Join-Path $tools 'fetch_wheels.py')
    if ($LASTEXITCODE -ne 0) { throw 'fetch_wheels.py failed' }
}

if (-not (Test-Path -LiteralPath (Join-Path $root 'assets\splash.png'))) {
    Write-Host 'splash.png not found - generating it (needs Pillow) ...'
    & python (Join-Path $tools 'make_splash.py')
}
Write-Host 'Preparing version resource ...'
& python (Join-Path $tools 'make_version_info.py')

$env:PYTHONPATH = $pylib
$dist = Join-Path $root 'dist'
$splash = Join-Path $root 'assets\splash.png'
$verfile = Join-Path $root 'build\version_info.txt'

function Build-Exe {
    param([string]$Script, [string]$Name, [string[]]$Extra)

    Write-Host "Building $Name ..."
    $pyArgs = @(
        '-m', 'PyInstaller',
        '--noconfirm',
        '--clean',
        '--name', $Name,
        '--version-file', $verfile,
        '--distpath', $dist,
        '--workpath', (Join-Path $root 'build\work'),
        '--specpath', (Join-Path $root 'build'),
        '--paths', $root
    ) + $Extra + @(Join-Path $root $Script)

    & python @pyArgs
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed for $Name" }
}

# Портативные сборки: ничего не распаковывают при старте, %TEMP% не нужен.
Build-Exe -Script 'vsf_gui.pyw' -Name 'VegaSettings' -Extra @('--onedir', '--windowed')
Build-Exe -Script 'vsfview.py'  -Name 'vsf'         -Extra @('--onedir', '--console')

if ($Onefile) {
    # Однофайловая сборка удобна, но при старте пишет во временную папку:
    # если %TEMP% закрыт политикой/антивирусом, exe не запустится.
    Build-Exe -Script 'vsf_gui.pyw' -Name 'VegaSettingsOnefile' -Extra @('--onefile', '--windowed', '--splash', $splash)
    Move-Item -Force (Join-Path $dist 'VegaSettingsOnefile.exe') (Join-Path $dist 'VegaSettings.exe')
}

Write-Host ''
Get-ChildItem -LiteralPath $dist | ForEach-Object { '  {0}' -f $_.Name }
