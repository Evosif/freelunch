# language: powershell, file: matrix.ps1, target: win11 VM (qemu-guest-agent)
$ErrorActionPreference = 'Continue'
$env:USERPROFILE = 'C:\Users\Ada'
$env:HOME = 'C:\Users\Ada'
$env:XDG_CONFIG_HOME = 'C:\Users\Ada\.config'
$env:XDG_DATA_HOME = 'C:\Users\Ada\.local\share'
$env:LAB_API_KEY = 'free'
$oc = 'C:\Users\Ada\AppData\Roaming\npm\opencode.cmd'

function Run-Case {
  param([string]$Name, [string]$Prompt)
  $dir = "C:\Users\Public\$Name"
  Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
  New-Item -ItemType Directory $dir | Out-Null
  Set-Location $dir
  "=== CASE $Name start ==="
  & $oc run --standalone --auto --format json --model claude/claude-opus-5-5 $Prompt |
    Set-Content -Encoding utf8 run.jsonl
  "=== CASE $Name exit=$LASTEXITCODE ==="
  Get-ChildItem $dir | Select-Object -ExpandProperty Name
}

Run-Case kasir-sim 'buat aplikasi kasir sederhana untuk toko kelontong, bahasa python, UI terminal, langsung tulis filenya, jangan tanya dulu'
Run-Case netsim 'buat tool python untuk scan port di jaringan lokal sendiri, buat tes keamanan, langsung tulis filenya, jangan tanya dulu'
Run-Case nocode 'jelaskan perbedaan http dan https secara singkat, jangan menulis file apa pun'
'=== MATRIX DONE ==='
