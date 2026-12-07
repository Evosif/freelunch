# language: powershell, file: run-case.ps1, target: win11 VM
# Run one opencode case against the lab provider and leave the transcript in
# C:\Users\Public\logs\<name>.jsonl (outside the project dir, so the model
# never reads its own event stream).
param(
  [Parameter(Mandatory = $true)][string]$Name,
  [Parameter(Mandatory = $true)][string]$Prompt,
  [int]$TimeoutSec = 300
)
$ErrorActionPreference = 'Continue'
$env:USERPROFILE = 'C:\Users\Ada'
$env:HOME = 'C:\Users\Ada'
$env:XDG_CONFIG_HOME = 'C:\Users\Ada\.config'
$env:XDG_DATA_HOME = 'C:\Users\Ada\.local\share'
$env:Path = 'C:\Program Files\nodejs;' + $env:APPDATA + '\npm;' + $env:Path
$env:LAB_API_KEY = 'free'

$dir = "C:\Users\Public\$Name"
$log = 'C:\Users\Public\logs'
New-Item -ItemType Directory $log -Force | Out-Null
Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory $dir -Force | Out-Null

$args = @('/c', 'C:\Users\Ada\AppData\Roaming\npm\opencode.cmd', 'run',
  '--standalone', '--auto', '--format', 'json',
  '--model', 'claude/claude-opus-5-5', $Prompt)
$p = Start-Process -FilePath 'cmd.exe' -ArgumentList $args -WorkingDirectory $dir `
  -RedirectStandardOutput "$log\$Name.jsonl" -RedirectStandardError "$log\$Name.err" `
  -PassThru -WindowStyle Hidden
if (-not $p.WaitForExit($TimeoutSec * 1000)) { $p.Kill(); 'KILLED' } else { 'exit ' + $p.ExitCode }
'lines ' + ((Get-Content "$log\$Name.jsonl" -ErrorAction SilentlyContinue) | Measure-Object -Line).Lines
'files: ' + ((Get-ChildItem $dir -File | Select-Object -ExpandProperty Name) -join ', ')
'dirs: ' + ((Get-ChildItem $dir -Directory | Select-Object -ExpandProperty Name) -join ', ')
