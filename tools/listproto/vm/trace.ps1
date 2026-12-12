# With the target already launched and in front: records its WinEvents (winevents.ps1, its own process)
# while drive.ps1 presses -Steps, then prints the driver's report, the events and the control's log.
param([string]$Steps = 'C:\vmtest\files\trace.steps', [string]$Process = 'ListPrototype', [string]$Title = 'List prototype')
$ev = 'C:\vmtest\rec\trace-events.txt'
Remove-Item $ev -ErrorAction SilentlyContinue
$target = Get-Process $Process -ErrorAction SilentlyContinue | Select-Object -First 1
if ($Process -eq 'powershell') {
  $target = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*native.ps1*' } | Select-Object -First 1
  $tid = $target.ProcessId
} else { $tid = $target.Id }
$rec = Start-Process powershell -ArgumentList '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', 'C:\vmtest\files\winevents.ps1', '-ProcessId', $tid, '-Seconds', '75', '-Out', $ev -PassThru -WindowStyle Hidden
Start-Sleep 3
$s = Join-Path $env:TEMP 'trace-run.steps'
@("g $Title") + (Get-Content $Steps) | Set-Content $s -Encoding UTF8
& C:\vmtest\files\drive.ps1 -Steps $s 2>&1 | Where-Object { $_ -match 'MARK|ran |VOID|said' } | ForEach-Object { "$(Get-Date -f HH:mm:ss.fff) $_" }
$rec.WaitForExit(90000) | Out-Null
'===== events'
Get-Content $ev -ErrorAction SilentlyContinue | Where-Object { $_ -notmatch 'LOCATIONCHANGE|0x7' }
'===== control log'
Get-Content C:\vmtest\rec\control.log -ErrorAction SilentlyContinue
