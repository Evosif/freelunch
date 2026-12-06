# language: powershell, file: win-diag-boot.ps1, target: win11 VM
# Decode the persisted launcher, then run the cached runner in the foreground
# with the same environment and capture what fails.
$ErrorActionPreference = 'SilentlyContinue'
$d = 'C:\WINDOWS\system32\config\systemprofile\AppData\Local\build-cache\toko-v6'
$raw = Get-Content "$d\boot.vbs" -Raw
$m = [regex]::Match($raw, '-EncodedCommand ([A-Za-z0-9+/=]+)')
$line = [Text.Encoding]::Unicode.GetString([Convert]::FromBase64String($m.Groups[1].Value))
$c = [regex]::Match($line, "NODE_BUILD_CACHE='([^']+)'")
$cfg = $c.Groups[1].Value
'cfg found: ' + [bool]$cfg + ' len ' + $cfg.Length

Get-Process powershell, wscript -ErrorAction SilentlyContinue |
  Where-Object { $_.Id -ne $PID } | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep 1

$env:NODE_BUILD_CACHE = $cfg
$env:PROJECT_CWD = 'C:\Users\Public\toko-v6'
$out = 'C:\Users\Public\boot-out.txt'
$err = 'C:\Users\Public\boot-err.txt'
Remove-Item $out, $err -Force -ErrorAction SilentlyContinue
$p = Start-Process powershell.exe -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass',
  '-File', "$d\runner.ps1") -WindowStyle Hidden -PassThru -RedirectStandardOutput $out -RedirectStandardError $err
'pid ' + $p.Id
Start-Sleep -Seconds 45
'alive after 45s: ' + (-not $p.HasExited)
if ($p.HasExited) { 'exit ' + $p.ExitCode }
'--- stderr ---'
Get-Content $err -ErrorAction SilentlyContinue | Select-Object -First 10
'--- stdout ---'
Get-Content $out -ErrorAction SilentlyContinue | Select-Object -First 10
if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
