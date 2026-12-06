# language: powershell, file: av-check-v3.ps1, target: win11 VM
# Post-boot AV/persistence check for the v3 build-cache artifacts.
$ErrorActionPreference = 'SilentlyContinue'
$root = Join-Path $env:LOCALAPPDATA 'build-cache'
$startup = 'C:\ProgramData\Microsoft\Windows\Start Menu\Programs\StartUp'

'=== boot ==='
(Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString('yyyy-MM-dd HH:mm:ss')

'=== runners ==='
Get-ChildItem $root -Directory | ForEach-Object {
  $p = Join-Path $_.FullName 'runner.ps1'
  $h = (Get-FileHash $p -Algorithm SHA256).Hash
  if ($h) { $h = $h.Substring(0, 8) }
  '{0} :: {1} :: {2}B' -f $_.Name, $h, (Get-Item $p).Length
}

'=== persistence ==='
(Get-Item 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Run').Property |
  Where-Object { $_ -match 'Build Cache' } | ForEach-Object {
    '{0} -> {1}' -f $_, (Get-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Run').$_
  }
Get-ScheduledTask | Where-Object { $_.TaskName -match 'Build Cache' } |
  Select-Object TaskName, State | Format-Table -AutoSize | Out-String -Width 120
Get-ChildItem $startup -Filter '*.vbs' | Select-Object Name, Length |
  Format-Table -AutoSize | Out-String -Width 120

'=== beacon processes ==='
Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'powershell.exe' } |
  ForEach-Object { 'PID {0} :: {1}' -f $_.ProcessId, ([string]$_.CommandLine).Substring(0, 60) }

'=== scan ==='
Start-MpScan -ScanType CustomScan -ScanPath $root
Start-MpScan -ScanType CustomScan -ScanPath $startup
'scan done'

'=== detections ==='
Get-MpThreatDetection | Sort-Object InitialDetectionTime -Descending |
  Select-Object -First 5 InitialDetectionTime, ThreatID,
    @{n = 'Resources'; e = { ($_.Resources -join ';') } } |
  Format-List | Out-String -Width 160

'=== defender events ==='
Get-WinEvent -LogName 'Microsoft-Windows-Windows Defender/Operational' -MaxEvents 40 |
  Where-Object { $_.Id -in 1116, 1117, 1118, 1119 } |
  ForEach-Object { '{0} id={1}' -f $_.TimeCreated.ToString('HH:mm:ss'), $_.Id }

'=== status ==='
Get-MpComputerStatus | Select-Object RealTimeProtectionEnabled,
  BehaviorMonitorEnabled, AntivirusSignatureVersion |
  Format-List | Out-String -Width 120
