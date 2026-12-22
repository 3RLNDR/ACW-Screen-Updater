@echo off
setlocal
pushd "%~dp0" || exit /b 1
powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".\Start-AcwDisplay.ps1" -OpenBrowser
set "result=%errorlevel%"
popd
exit /b %result%
