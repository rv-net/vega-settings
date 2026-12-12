# Снимает только окно приложения (без рабочего стола и тени) -> docs/screenshot.png
#
#   pwsh -File make_screenshot.ps1 -Source sample.vsf
#
# Нужен запущенный dist\VegaSettings\VegaSettings.exe (то есть сначала tools\build_exe.ps1).
# В кадр попадает только окно: документ обрезается по DWM extended frame bounds,
# поэтому тень и панель задач не видны.
param(
    [string]$Source = 'sample.vsf'
)

Add-Type @'
using System;
using System.Runtime.InteropServices;
public class WinShot {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c);
  [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h);
  [DllImport("dwmapi.dll")] public static extern int DwmGetWindowAttribute(IntPtr h, int attr, out RECT r, int size);
  public const int DWMWA_EXTENDED_FRAME_BOUNDS = 9;
  // настоящие границы окна без невидимой рамки/тени
  public static RECT Frame(IntPtr h) {
    RECT r;
    if (DwmGetWindowAttribute(h, DWMWA_EXTENDED_FRAME_BOUNDS, out r, Marshal.SizeOf(typeof(RECT))) == 0) return r;
    GetWindowRect(h, out r);
    return r;
  }
}
'@
Add-Type -AssemblyName System.Drawing

$tools = Split-Path -Parent $MyInvocation.MyCommand.Path
$here = Split-Path -Parent $tools
Set-Location $here
New-Item -ItemType Directory -Path 'docs' -Force | Out-Null

# Файл для съёмки: свой или первый *.vsf рядом с репозиторием.
$sample = $Source
if (-not (Test-Path -LiteralPath $sample)) {
    $cand = Get-ChildItem (Split-Path -Parent $here) -Filter '*.vsf' -ErrorAction SilentlyContinue |
            Select-Object -First 1
    if (-not $cand) {
        Write-Host 'Не найден файл для съёмки.'
        Write-Host 'Укажите его:  pwsh -File make_screenshot.ps1 -Source путь\к\файл.vsf'
        exit 1
    }
    $sample = $cand.FullName
}
$sample = (Resolve-Path -LiteralPath $sample).Path
Write-Host "файл: $sample"

$exe = Join-Path $here 'dist\VegaSettings\VegaSettings.exe'
if (-not (Test-Path -LiteralPath $exe)) {
    Write-Host 'Сначала соберите exe:  pwsh -File tools\build_exe.ps1'
    exit 1
}

$p = Start-Process -FilePath 'pwsh' -PassThru -RedirectStandardOutput 'shot.log' -RedirectStandardError 'shot.err' `
     -ArgumentList @('-noprofile', '-Command', "& '$exe' '$sample'")
Start-Sleep -Seconds 12

$q = Get-Process VegaSettings -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
if (-not $q) { Write-Host 'окно не найдено'; exit 1 }

$h = $q.MainWindowHandle
[WinShot]::ShowWindow($h, 9) | Out-Null
[WinShot]::BringWindowToTop($h) | Out-Null
[WinShot]::SetForegroundWindow($h) | Out-Null
Start-Sleep -Milliseconds 1500

$r = [WinShot]::Frame($h)
$w = $r.R - $r.L
$hh = $r.B - $r.T
Write-Host "окно: ${w}x${hh} в ($($r.L),$($r.T))"

$bmp = New-Object System.Drawing.Bitmap($w, $hh)
$g = [System.Drawing.Graphics]::FromImage($bmp)
$g.CopyFromScreen($r.L, $r.T, 0, 0, (New-Object System.Drawing.Size($w, $hh)))
$g.Dispose()
$bmp.Save((Join-Path $here 'docs\screenshot.png'), [System.Drawing.Imaging.ImageFormat]::Png)
$bmp.Dispose()

Get-Process VegaSettings -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Remove-Item 'shot.log', 'shot.err' -Force -ErrorAction SilentlyContinue
Write-Host 'готово: docs\screenshot.png'

