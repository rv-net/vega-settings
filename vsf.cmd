@echo off
rem Vega Settings - launcher for the *.vsf viewer / decoder / encoder.
rem Keeps the caller working directory, so relative file paths keep working.
setlocal
set "APPDIR=%~dp0"
if defined PYTHONPATH (
    set "PYTHONPATH=%APPDIR%;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%APPDIR%"
)

where python >nul 2>nul
if errorlevel 1 goto nopython

if "%~1"=="" goto noargs

python -m vsf_tool %*
if errorlevel 1 goto failed
exit /b 0

:noargs
echo.
echo   Vega Settings - viewer, decoder and encoder for Vega *.vsf files
echo.
echo   Usage:
echo     vsf.cmd blocks ^<file.vsf^>        list settings with names
echo     vsf.cmd list   ^<file.vsf^>        all records, decoded
echo     vsf.cmd dump   ^<file.vsf^> --id 3001
echo     vsf.cmd gui    [file.vsf]         graphical interface
echo     vsf.cmd --help                    all commands
echo.
echo   App folder: %APPDIR%
echo.
python -m vsf_tool --help
echo.
pause
exit /b 0

:nopython
echo.
echo   Python was not found in PATH.
echo   Install Python 3.8+ from python.org and enable "Add python.exe to PATH".
echo.
pause
exit /b 1

:failed
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
