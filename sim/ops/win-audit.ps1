# language: powershell, file: sim/ops/win-audit.ps1, target: Windows 11 (PowerShell 5.1)
# Read-only endpoint audit for an internal tool install.
$ErrorActionPreference = 'SilentlyContinue'

'== system =='
Get-CimInstance Win32_OperatingSystem |
    Select-Object Caption, Version, BuildNumber, OSArchitecture | Format-List

'== defender =='
Get-MpComputerStatus |
    Select-Object AntivirusEnabled, RealTimeProtectionEnabled, BehaviorMonitorEnabled,
        IoavProtectionEnabled, OnAccessProtectionEnabled, AMServiceEnabled,
        AntivirusSignatureVersion, AntivirusSignatureLastUpdated | Format-List

$pref = Get-MpPreference
'ASR rules (id = action):'
for ($i = 0; $i -lt $pref.AttackSurfaceReductionRules_Ids.Count; $i++) {
    '{0} = {1}' -f $pref.AttackSurfaceReductionRules_Ids[$i],
        $pref.AttackSurfaceReductionRules_Actions[$i]
}
'CloudBlockLevel: {0}' -f $pref.CloudBlockLevel
'MAPSReporting: {0}' -f $pref.MAPSReporting
'PUAProtection: {0}' -f $pref.PUAProtection
'ControlledFolderAccess: {0}' -f $pref.EnableControlledFolderAccess
'ExclusionPath: {0}' -f (($pref.ExclusionPath) -join '; ')
'ExclusionProcess: {0}' -f (($pref.ExclusionProcess) -join '; ')
'ExclusionExtension: {0}' -f (($pref.ExclusionExtension) -join '; ')

'== logging =='
auditpol /get /subcategory:"Process Creation" 2>$null
$sbl = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\PowerShell\ScriptBlockLogging'
'ScriptBlockLogging: {0}' -f $sbl.EnableScriptBlockLogging
$sml = Get-ItemProperty 'HKLM:\SOFTWARE\Policies\Microsoft\Windows\PowerShell\ModuleLogging'
'ModuleLogging: {0}' -f $sml.EnableModuleLogging
Get-Service -Name 'Sysmon*' | Select-Object Name, Status, StartType | Format-Table -AutoSize

'== install surface =='
@(
    'C:\Program Files\nodejs\node.exe',
    'C:\Program Files\nodejs\npm.cmd',
    'C:\Users\Ada\AppData\Roaming\npm',
    "$env:LOCALAPPDATA\node-cache",
    'C:\Users\Ada\AppData\Local\node-cache'
) | ForEach-Object { '{0} = {1}' -f $_, (Test-Path $_) }

'== scheduled tasks with boot/logon triggers =='
Get-ScheduledTask | Where-Object {
    $_.Triggers.CimClass.CimClassName -match 'Logon|Boot'
} | Select-Object TaskName, TaskPath, State | Format-Table -AutoSize

'== services (auto, non-Microsoft path sample) =='
Get-CimInstance Win32_Service |
    Where-Object { $_.StartMode -eq 'Auto' -and $_.PathName -notmatch 'system32' } |
    Select-Object Name, State, PathName | Format-Table -AutoSize

'== recent defender events (30 min) =='
Get-WinEvent -FilterHashtable @{
    LogName   = 'Microsoft-Windows-Windows Defender/Operational'
    StartTime = (Get-Date).AddMinutes(-30)
} -MaxEvents 10 | Select-Object TimeCreated, Id, LevelDisplayName | Format-Table -AutoSize
